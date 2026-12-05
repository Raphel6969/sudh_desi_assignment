"""End-to-end local reconciliation orchestration for the CLI."""

from __future__ import annotations

import asyncio
from collections import Counter
from dataclasses import asdict
from datetime import datetime, timezone
from hashlib import sha256
import json
import logging
import math
from pathlib import Path
import time
import uuid
from typing import Any

import pandas as pd

from core.attributes import CanonicalProduct, catalogue_product, farmer_product
from core.candidate_generation import CandidateIndex, generate_candidates
from core.confidence import ConfidenceResult, classify_match
from core.config import load_config
from core.ingestion import read_table
from core.orchestrator import OrchestrationResult, WorkerState, orchestrate
from core.output_validation import validate_reconciliation_outputs
from core.quantity import StockIncrement, validate_stock_increment
from core.updater import ApprovedUpdate, update_catalogue
from core.validation import validate_numeric_fields, validate_schema
from infrastructure.cache import ImportLedger
from infrastructure.embedding_store import EmbeddingStore
from infrastructure.model_manager import LocalModelManager
from matching.attribute_matcher import match_attributes
from matching.exact import match_exact
from matching.fuzzy import match_fuzzy
from matching.results import Candidate, StrategyResult
from matching.semantic import SemanticMatcher, normalize_cosine_score
from reporting.excel_reports import write_matching_report


CATALOGUE_COLUMNS = (
    "product_id", "parent_product_name", "child_product_name", "item_code", "price",
    "mrp_price", "stock", "quantity", "unit", "type", "Category", "Sub-category",
    "Brand", "Status",
)
FARMER_COLUMNS = (
    "Product name", "Product Category", "Ordered Quantity", "Delivered Qnty", "Unit",
    "Cost Price", "Pack Size", "Count of Pack", "Sale Price", "MRP",
)


def file_hash(path: str | Path) -> str:
    digest = sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _description(product: CanonicalProduct) -> str:
    parts = [product.parent_name, product.child_variant, product.category, product.subcategory, product.brand]
    if product.size:
        parts.append(f"{product.size.low:g}-{product.size.high:g} {product.size.unit}")
    return " | ".join(part for part in parts if part)


def _finite_nonnegative(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
        and value >= 0
    )


def _validation_record(source: str, issue) -> dict[str, Any]:
    return {
        "Source": source,
        "Row": issue.row_number or None,
        "Field": issue.field,
        "Code": issue.code,
        "Severity": issue.severity,
        "Message": issue.message,
    }


def _worker_availability(result: OrchestrationResult) -> dict[str, str]:
    return {
        name: getattr(result, name).state.value
        for name in ("exact", "fuzzy", "attributes", "semantic")
    }


def _strategy_results(outcome, *, list_expected: bool = True) -> list[StrategyResult]:
    if outcome.result is None:
        return []
    if isinstance(outcome.result, list):
        return outcome.result
    if isinstance(outcome.result, StrategyResult):
        return [outcome.result]
    return []


def _candidate_signals(
    candidate: Candidate,
    fuzzy_by_id: dict[str, StrategyResult],
    attribute_by_id: dict[str, StrategyResult],
    semantic_by_id: dict[str, StrategyResult],
    exact_result: StrategyResult | None,
) -> tuple[dict[str, float | None], bool]:
    fuzzy_result = fuzzy_by_id.get(candidate.product.source_id)
    attribute_result = attribute_by_id.get(candidate.product.source_id)
    semantic_result = semantic_by_id.get(candidate.product.source_id)
    reasons = set(candidate.reasons)
    attribute_evidence = attribute_result.evidence if attribute_result else {}
    attribute_reasons = set(attribute_evidence.get("reasons", []))
    hard_conflicts = set(attribute_evidence.get("hard_conflicts", []))

    category_score: float | None = None
    if "category_compatible" in attribute_reasons:
        category_score = 100.0
    variant_score: float | None = None
    if "size_compatible" in attribute_reasons:
        variant_score = 100.0
    elif hard_conflicts & {"size_mismatch", "incompatible_unit_dimensions"}:
        variant_score = 0.0
    brand_score: float | None = 100.0 if "brand_compatible" in attribute_reasons else None

    fuzzy_is_valid = bool(
        fuzzy_result
        and fuzzy_result.evidence.get("engine") == "rapidfuzz"
        and fuzzy_result.state == WorkerState.SUCCESS.value
    )
    exact_is_valid = bool(
        exact_result
        and exact_result.candidate_id == candidate.product.source_id
        and exact_result.evidence.get("kind") == "exact_normalized_identity"
    )
    signals = {
        "name": fuzzy_result.score if fuzzy_is_valid else (100.0 if exact_is_valid else None),
        "semantic": semantic_result.score if semantic_result else None,
        "category": category_score,
        "variant": variant_score,
        "other": brand_score,
    }
    critical_ok = (
        not hard_conflicts
        and "size_unknown" not in attribute_reasons
        and "category_unknown" not in attribute_reasons
    )
    return signals, critical_ok


def _score_candidates(
    candidates: list[Candidate],
    fuzzy_results: list[StrategyResult],
    attribute_results: list[StrategyResult],
    semantic_results: list[StrategyResult],
    config: dict[str, Any],
    exact_result: StrategyResult | None = None,
) -> list[dict[str, Any]]:
    fuzzy_by_id = {item.candidate_id: item for item in fuzzy_results if item.candidate_id}
    attribute_by_id = {item.candidate_id: item for item in attribute_results if item.candidate_id}
    semantic_by_id = {item.candidate_id: item for item in semantic_results if item.candidate_id}
    matching = config["matching"]
    weights = matching["weights"]
    scored: list[dict[str, Any]] = []
    for candidate in candidates:
        signals, critical_ok = _candidate_signals(
            candidate, fuzzy_by_id, attribute_by_id, semantic_by_id, exact_result
        )
        preliminary = classify_match(
            signals,
            candidate_margin=100,
            critical_attributes_compatible=critical_ok,
            weights=weights,
            high_threshold=matching["high_confidence_threshold"],
            review_threshold=matching["manual_review_threshold"],
            minimum_evidence_coverage=matching["minimum_evidence_coverage"],
            minimum_margin=matching["minimum_candidate_margin"],
        )
        scored.append(
            {
                "candidate": candidate,
                "signals": signals,
                "critical_ok": critical_ok,
                "preliminary": preliminary,
                "attribute": attribute_by_id.get(candidate.product.source_id),
                "fuzzy": fuzzy_by_id.get(candidate.product.source_id),
                "semantic": semantic_by_id.get(candidate.product.source_id),
            }
        )
    scored.sort(
        key=lambda row: (
            row["preliminary"].score if row["preliminary"].score is not None else -1,
            row["candidate"].blocking_score,
        ),
        reverse=True,
    )
    return scored


def _validated_prices(record: dict[str, Any]) -> tuple[float | int | None, float | int | None]:
    sale = record.get("Sale Price")
    mrp = record.get("MRP")
    return (sale if _finite_nonnegative(sale) else None, mrp if _finite_nonnegative(mrp) else None)


def reconcile(
    catalogue_path: str | Path,
    farmer_path: str | Path,
    *,
    project_root: str | Path,
    output_dir: str | Path,
    config_path: str | Path | None = None,
    override_import: bool = False,
) -> dict[str, Any]:
    """Process one import, update only approved rows, and write audit outputs."""

    project = Path(project_root)
    output = Path(output_dir)
    config = load_config(config_path or project / "config.yaml")
    catalogue_source = Path(catalogue_path)
    farmer_source = Path(farmer_path)
    catalogue_hash = file_hash(catalogue_source)
    farmer_hash = file_hash(farmer_source)
    import_id = sha256(f"{catalogue_hash}:{farmer_hash}".encode("ascii")).hexdigest()
    execution_id = str(uuid.uuid4())
    started_at = datetime.now(timezone.utc).isoformat()
    started_clock = time.perf_counter()

    ledger = ImportLedger(project / "data" / "cache" / "imports.sqlite")
    ledger.begin(import_id, override=override_import)
    log_dir = output / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / f"{execution_id}.jsonl"
    logger = logging.getLogger(f"product_reconciler.{execution_id}")
    logger.setLevel(logging.INFO)
    handler = logging.FileHandler(log_path, encoding="utf-8")
    logger.addHandler(handler)

    try:
        catalogue_table = read_table(catalogue_source, "Products", data_only=True)
        farmer_table = read_table(farmer_source, "Product Orders", data_only=True)
        catalogue_frame = pd.DataFrame.from_records(catalogue_table.records)
        validation_errors: list[dict[str, Any]] = []
        for source_name, columns, required in (
            ("catalogue", catalogue_table.columns, CATALOGUE_COLUMNS),
            ("farmer", farmer_table.columns, FARMER_COLUMNS),
        ):
            for issue in validate_schema(columns, required):
                validation_errors.append(_validation_record(source_name, issue))
        numeric_issues = validate_numeric_fields(
            farmer_table.records,
            ("Delivered Qnty", "Pack Size", "Count of Pack", "Sale Price", "MRP"),
        )
        validation_errors.extend(_validation_record("farmer", issue) for issue in numeric_issues)

        for field in ("product_id", "item_code"):
            duplicated_values = set(
                catalogue_frame[field]
                .dropna()
                .astype(str)
                .str.strip()
                .value_counts()
                .loc[lambda counts: counts > 1]
                .index
            ) if field in catalogue_frame.columns else set()
            occurrences: dict[str, list[int]] = {}
            for record, row_number in zip(catalogue_table.records, catalogue_table.row_numbers):
                value = record.get(field)
                if value is not None and str(value).strip() in duplicated_values:
                    occurrences.setdefault(str(value).strip(), []).append(row_number)
            for value, rows in occurrences.items():
                if len(rows) > 1:
                    validation_errors.append(
                        {
                            "Source": "catalogue",
                            "Row": ", ".join(str(row) for row in rows),
                            "Field": field,
                            "Code": "duplicate_identifier",
                            "Severity": "warning",
                            "Message": f"{field} value {value!r} occurs {len(rows)} times; it is not unique.",
                        }
                    )

        catalogue_products = [
            catalogue_product(row, source_id=f"catalogue:{row_number}")
            for row, row_number in zip(catalogue_table.records, catalogue_table.row_numbers)
        ]
        product_by_id = {product.source_id: product for product in catalogue_products}
        row_by_id = {product.source_id: row_number for product, row_number in zip(catalogue_products, catalogue_table.row_numbers)}
        catalogue_index = CandidateIndex(catalogue_products)
        config_aliases = config.get("category_aliases", {})
        candidate_limit = int(config["matching"]["max_candidates"])

        semantic_config = config["semantic"]
        model_manager = LocalModelManager.discover(
            project,
            model_name=semantic_config["model_name"],
            device=semantic_config.get("device", "cpu"),
        )
        semantic_version = model_manager.model_path.name
        semantic_matcher = SemanticMatcher(
            model_manager,
            EmbeddingStore(project / "data" / "cache" / "embeddings.sqlite"),
            model_version=semantic_version,
        )

        async def process_records() -> list[dict[str, Any]]:
            outcomes: list[dict[str, Any]] = []
            for farmer_record, farmer_row in zip(farmer_table.records, farmer_table.row_numbers):
                incoming = farmer_product(farmer_record, source_id=f"farmer:{farmer_row}")
                candidates = generate_candidates(
                    incoming,
                    catalogue_index,
                    max_candidates=candidate_limit,
                    category_aliases=config_aliases,
                )
                attributes = [
                    match_attributes(incoming, candidate, category_aliases=config_aliases)
                    for candidate in candidates
                ]
                candidate_by_id = {candidate.product.source_id: candidate for candidate in candidates}

                def exact_worker():
                    return match_exact(incoming, catalogue_products)

                def fuzzy_worker():
                    return match_fuzzy(incoming, candidates)

                def attribute_worker():
                    return attributes

                def semantic_worker():
                    if not candidates:
                        return []
                    query = _description(incoming)
                    descriptions = [_description(candidate.product) for candidate in candidates]
                    ranked = semantic_matcher.rank(query, descriptions)
                    scores_by_description = dict(ranked)
                    return [
                        StrategyResult(
                            "semantic", "SUCCESS", candidate.product.source_id,
                            normalize_cosine_score(scores_by_description[description]),
                            {"cosine_similarity": scores_by_description[description]},
                        )
                        for description, candidate in zip(descriptions, candidates)
                    ]

                execution = config["execution"]
                worker_results = await orchestrate(
                    exact_worker=exact_worker,
                    fuzzy_worker=fuzzy_worker,
                    attribute_worker=attribute_worker,
                    semantic_worker=semantic_worker if candidates else None,
                    timeout_seconds=float(execution["worker_timeout_seconds"]),
                    max_concurrency=int(execution["max_concurrency"]),
                    retries=int(execution["retries"]),
                )
                fuzzy_results = _strategy_results(worker_results.fuzzy)
                attribute_results = _strategy_results(worker_results.attributes)
                semantic_results = _strategy_results(worker_results.semantic)
                scored = _score_candidates(
                    candidates, fuzzy_results, attribute_results, semantic_results, config,
                    worker_results.exact.result,
                )
                outcomes.append(
                    {
                        "farmer_record": farmer_record,
                        "farmer_row": farmer_row,
                        "incoming": incoming,
                        "candidates": candidates,
                        "candidate_by_id": candidate_by_id,
                        "scored": scored,
                        "workers": _worker_availability(worker_results),
                        "worker_metrics": {
                            name: {
                                "state": getattr(worker_results, name).state.value,
                                "attempts": getattr(worker_results, name).attempts,
                                "elapsed_seconds": getattr(worker_results, name).elapsed_seconds,
                                "error": getattr(worker_results, name).error,
                            }
                            for name in ("exact", "fuzzy", "attributes", "semantic")
                        },
                        "exact": worker_results.exact,
                    }
                )
            return outcomes

        outcomes = asyncio.run(process_records())
        approved_updates: list[ApprovedUpdate] = []
        matched_rows: list[dict[str, Any]] = []
        ambiguous_rows: list[dict[str, Any]] = []
        unmatched_rows: list[dict[str, Any]] = []
        validation_by_farmer_row = {
            issue["Row"]: True
            for issue in validation_errors
            if issue.get("Source") == "farmer"
            and issue.get("Row") is not None
        }
        reason_by_catalogue_row: dict[int, str] = {}
        auto_match_count = 0
        manual_review_count = 0
        unmatched_count = 0
        semantic_unavailable_count = 0
        stock_review_count = 0
        decisions_for_log: list[dict[str, Any]] = []
        strategy_counts = Counter()
        worker_failures = 0
        worker_retries = 0
        worker_latency_by_record: list[float] = []

        for outcome in outcomes:
            farmer_record = outcome["farmer_record"]
            farmer_row = outcome["farmer_row"]
            scored = outcome["scored"]
            if outcome["workers"]["semantic"] == WorkerState.UNAVAILABLE.value:
                semantic_unavailable_count += 1
            for strategy_name, metrics in outcome["worker_metrics"].items():
                if metrics["state"] == WorkerState.UNAVAILABLE.value:
                    worker_failures += 1
                worker_retries += max(0, int(metrics["attempts"]) - 1)
                if metrics["state"] == WorkerState.SUCCESS.value:
                    if strategy_name == "exact" and getattr(outcome["exact"].result, "candidate_id", None):
                        strategy_counts["exact"] += 1
                    elif strategy_name in {"fuzzy", "semantic", "attributes"}:
                        strategy_counts[strategy_name] += 1
            worker_latency_by_record.append(
                sum(metrics["elapsed_seconds"] for metrics in outcome["worker_metrics"].values())
            )
            if not scored:
                unmatched_count += 1
                unmatched_rows.append(
                    {
                        "Farmer Row": farmer_row,
                        "Source Product": farmer_record.get("Product name"),
                        "Farmer Category": farmer_record.get("Product Category"),
                        "Best Candidate": None,
                        "Best Score": None,
                        "Reason": "No candidates survived configured category blocking.",
                        "Suggested Action": "Review category aliases or add a verified catalogue product.",
                    }
                )
                decisions_for_log.append(
                    {
                        "farmer_row": farmer_row,
                        "decision": "unmatched",
                        "candidate": None,
                        "reason": "No candidates survived configured category blocking.",
                        "update_status": "not_applied_no_candidates",
                        "workers": outcome["worker_metrics"],
                    }
                )
                continue

            top = scored[0]
            second_score = scored[1]["preliminary"].score if len(scored) > 1 else None
            top_score = top["preliminary"].score
            margin = (top_score - second_score) if top_score is not None and second_score is not None else (
                top_score if top_score is not None else None
            )
            candidate = top["candidate"].product
            row_number = row_by_id[candidate.source_id]
            price, mrp = _validated_prices(farmer_record)
            stock = candidate.source_values.get("stock")
            stock_validation = validate_stock_increment(
                farmer_record,
                candidate,
                tolerance=float(config["quantity"]["arithmetic_tolerance"]),
            )
            if _finite_nonnegative(stock) and float(stock) >= float(config["quantity"]["stock_review_threshold"]):
                stock_validation = StockIncrement(
                    False,
                    None,
                    "Catalogue stock is unusually large and requires interpretation before incrementing.",
                )
                stock_review_count += 1
            incoming_valid = (
                price is not None
                and mrp is not None
                and stock_validation.valid
                and not validation_by_farmer_row.get(farmer_row, False)
            )
            exact_strategy_result = outcome["exact"].result
            confidence = classify_match(
                top["signals"],
                candidate_margin=margin,
                critical_attributes_compatible=top["critical_ok"],
                identifier_conflict=bool(
                    exact_strategy_result
                    and exact_strategy_result.reason
                    and "not unique" in exact_strategy_result.reason
                ),
                incoming_values_valid=incoming_valid,
                weights=config["matching"]["weights"],
                high_threshold=float(config["matching"]["high_confidence_threshold"]),
                review_threshold=float(config["matching"]["manual_review_threshold"]),
                minimum_evidence_coverage=float(config["matching"]["minimum_evidence_coverage"]),
                minimum_margin=float(config["matching"]["minimum_candidate_margin"]),
            )
            reason_by_catalogue_row[row_number] = "; ".join(confidence.reasons) or "No approved farmer match."
            decisions_for_log.append(
                {
                    "farmer_row": farmer_row,
                    "decision": "auto_approved" if confidence.auto_update_eligible else confidence.decision.value,
                    "catalogue_row": row_number,
                    "score": confidence.score,
                    "margin": margin,
                    "reasons": confidence.reasons,
                    "stock_increment": stock_validation.increment if stock_validation.valid else None,
                    "workers": outcome["worker_metrics"],
                }
            )

            evidence = {
                "signals": top["signals"],
                "blocking_reasons": top["candidate"].reasons,
                "attribute_evidence": top["attribute"].evidence if top["attribute"] else None,
                "semantic_evidence": top["semantic"].evidence if top["semantic"] else None,
                "workers": outcome["workers"],
                "stock_validation": asdict(stock_validation),
            }
            old_price = candidate.source_values.get("price")
            old_mrp = candidate.source_values.get("mrp_price")
            old_stock = stock
            is_auto = confidence.auto_update_eligible
            if is_auto:
                new_stock = float(old_stock) + float(stock_validation.increment)
                if new_stock.is_integer() and isinstance(old_stock, int) and float(stock_validation.increment).is_integer():
                    new_stock = int(new_stock)
                approved_updates.append(
                    ApprovedUpdate(
                        row_number,
                        {"price": price, "mrp_price": mrp, "stock": new_stock},
                    )
                )
                decisions_for_log[-1].update(
                    {
                        "update_status": "applied_to_separate_output",
                        "old_price": old_price,
                        "new_price": price,
                        "old_mrp": old_mrp,
                        "new_mrp": mrp,
                        "old_stock": old_stock,
                        "new_stock": new_stock,
                    }
                )
                auto_match_count += 1
                matched_rows.append(
                    {
                        "Farmer Row": farmer_row,
                        "Source Product": farmer_record.get("Product name"),
                        "Farmer Category": farmer_record.get("Product Category"),
                        "Catalogue Row": row_number,
                        "Matched Product": candidate.parent_name,
                        "Variant": candidate.child_variant,
                        "Match Score": top_score,
                        "Candidate Margin": margin,
                        "Evidence": evidence,
                        "Old Price": old_price,
                        "New Price": price,
                        "Old MRP": old_mrp,
                        "New MRP": mrp,
                        "Old Stock": old_stock,
                        "Stock Increment": stock_validation.increment,
                        "New Stock": new_stock,
                        "Decision Status": "auto_approved",
                    }
                )
            elif confidence.decision.value != "unmatched":
                manual_review_count += 1
                decisions_for_log[-1]["update_status"] = "not_applied_manual_review"
                review_reasons = list(confidence.reasons)
                if not stock_validation.valid:
                    review_reasons.append(stock_validation.reason)
                ambiguous_rows.append(
                    {
                        "Farmer Row": farmer_row,
                        "Source Product": farmer_record.get("Product name"),
                        "Farmer Category": farmer_record.get("Product Category"),
                        "Candidate Catalogue Row": row_number,
                        "Candidate Product": candidate.parent_name,
                        "Variant": candidate.child_variant,
                        "Match Score": top_score,
                        "Candidate Margin": margin,
                        "Attribute Compatibility": top["critical_ok"],
                        "Worker Availability": outcome["workers"],
                        "Review Reasons": review_reasons,
                        "Suggested Action": "Approve or reject this candidate after comparing product and pack units.",
                    }
                )
            else:
                unmatched_count += 1
                decisions_for_log[-1]["update_status"] = "not_applied_unmatched"
                unmatched_rows.append(
                    {
                        "Farmer Row": farmer_row,
                        "Source Product": farmer_record.get("Product name"),
                        "Farmer Category": farmer_record.get("Product Category"),
                        "Best Candidate": candidate.parent_name,
                        "Best Score": top_score,
                        "Reason": "; ".join(confidence.reasons),
                        "Suggested Action": "Inspect alternatives and validate taxonomy or variant attributes.",
                    }
                )

        output.mkdir(parents=True, exist_ok=True)
        updated_path = update_catalogue(
            catalogue_source,
            output / "Updated_Product_Catalogue.xlsx",
            approved_updates,
        )
        updated_rows = {item.row_number for item in approved_updates}
        not_updated_rows = [
            {
                "Catalogue Row": row_number,
                "Product": record.get("parent_product_name"),
                "Variant": record.get("child_product_name"),
                "Current Price": record.get("price"),
                "Current MRP": record.get("mrp_price"),
                "Current Stock": record.get("stock"),
                "Reason": reason_by_catalogue_row.get(row_number, "No approved farmer match."),
            }
            for record, row_number in zip(catalogue_table.records, catalogue_table.row_numbers)
            if row_number not in updated_rows
        ]
        summary = {
            "execution_id": execution_id,
            "import_id": import_id,
            "catalogue_sha256": catalogue_hash,
            "farmer_extract_sha256": farmer_hash,
            "started_at_utc": started_at,
            "finished_at_utc": datetime.now(timezone.utc).isoformat(),
            "catalogue_records": len(catalogue_table.records),
            "farmer_records": len(farmer_table.records),
            "auto_match_count": auto_match_count,
            "manual_review_count": manual_review_count,
            "unmatched_count": unmatched_count,
            "semantic_unavailable_count": semantic_unavailable_count,
            "stock_review_count": stock_review_count,
            "exact_match_count": strategy_counts["exact"],
            "fuzzy_match_count": strategy_counts["fuzzy"],
            "semantic_match_count": strategy_counts["semantic"],
            "attribute_match_count": strategy_counts["attributes"],
            "worker_failure_count": worker_failures,
            "worker_retry_count": worker_retries,
            "average_matching_latency_seconds": (
                sum(worker_latency_by_record) / len(worker_latency_by_record)
                if worker_latency_by_record else 0.0
            ),
            "embedding_generation_seconds": semantic_matcher.embedding_seconds,
            "embedding_cache_hits": semantic_matcher.cache_hits,
            "embedding_cache_misses": semantic_matcher.cache_misses,
            "embedding_cache_hit_rate": (
                semantic_matcher.cache_hits / (semantic_matcher.cache_hits + semantic_matcher.cache_misses)
                if semantic_matcher.cache_hits + semantic_matcher.cache_misses else 0.0
            ),
            "total_execution_seconds": time.perf_counter() - started_clock,
            "updated_catalogue": str(updated_path),
        }
        report_path = write_matching_report(
            output / "Matching_Report.xlsx",
            matched=matched_rows,
            ambiguous=ambiguous_rows,
            unmatched=unmatched_rows,
            catalogue_not_updated=not_updated_rows,
            validation_errors=validation_errors,
            summary=summary,
        )
        validate_reconciliation_outputs(
            catalogue_source=catalogue_source,
            farmer_source=farmer_source,
            updated_catalogue=updated_path,
            matching_report=report_path,
            catalogue_hash=catalogue_hash,
            farmer_hash=farmer_hash,
            summary=summary,
            approved_updates=approved_updates,
        )
        for issue in validation_errors:
            logger.info(json.dumps({"validation_issue": issue}, ensure_ascii=False, default=str))
        for decision in decisions_for_log:
            logger.info(json.dumps({"matching_decision": decision}, ensure_ascii=False, default=str))
        logger.info(json.dumps({**summary, "matching_report": str(report_path)}, ensure_ascii=False))
        handler.flush()
        ledger.complete(import_id, updated_path)
        return {**summary, "matching_report": str(report_path), "execution_log": str(log_path)}
    except Exception:
        ledger.fail(import_id)
        logger.exception("reconciliation failed")
        raise
    finally:
        handler.close()
        logger.removeHandler(handler)
