# Codebase File Guide

This guide describes the repository at commit `6b9acaa88c340de8be21f48f3a0f232c7860dd28` and the project-only Archify installation recorded by `skills-lock.json`. The application is a local Python CLI. There are no API routes, UI, network service, queue, deployment definition, or remote database in the implementation.

## Application entry points

| Relative path | What it does and why it exists | Important definitions and dependencies | Inputs, outputs, and side effects |
|---|---|---|---|
| `main.py` | Defines the command-line interface and hands one import to the reconciliation function. It owns argument defaults and the user-facing duplicate-import message. | `build_parser()` defines `--catalogue`, `--farmer`, `--config`, `--output`, and `--override-import`; `main()` calls `core.reconcile.reconcile` and handles `DuplicateImportError`. | Reads path arguments; prints JSON summary on success; prints the duplicate error to stderr and returns exit code 2. Default input paths are `data/input/*.xls`; default output is `output/`. |
| `core/__init__.py` | Marks `core` as a Python package. | No runtime API. | No side effects. |
| `matching/__init__.py` | Marks `matching` as a Python package. | No runtime API. | No side effects. |
| `infrastructure/__init__.py` | Marks `infrastructure` as a Python package. | No runtime API. | No side effects. |
| `reporting/__init__.py` | Marks `reporting` as a Python package. | No runtime API. | No side effects. |

## Core business logic and data processing

| Relative path | What it does and why it exists | Important definitions and dependencies | Inputs, outputs, and side effects |
|---|---|---|---|
| `core/reconcile.py` | Coordinates the full import, per-row matching, review classification, approved update creation, report generation, output validation, logging, and import state. It is the central application service called by the CLI. | `reconcile()` composes the modules below. Helpers include `file_hash`, `_catalogue_identifier_warnings`, `_candidate_signals`, `_score_candidates`, `_variant_not_found`, `_contributing_strategies`, `_final_matching_method`, `_embedding_cache_state`, and `_validated_prices`. Imports nearly every core, matching, infrastructure, and reporting module. | Reads the two input workbooks and YAML config; writes the output catalogue, report workbook, SQLite state, and per-run JSONL log. It only creates `ApprovedUpdate` objects for auto-approved records. Failed runs mark the ledger failed and log the exception. |
| `core/config.py` | Loads YAML settings and checks that matching weights exist and are nonnegative with positive total weight. | `load_config()` uses PyYAML. | Reads a config path and returns a dictionary; no writes. |
| `core/ingestion.py` | Reads worksheets as immutable, row-numbered dictionaries and identifies the actual workbook container rather than trusting the `.xls` extension. | `WorkbookTable`, `detect_workbook_format()`, `read_table()`, `_read_biff_table()`. Uses `openpyxl` for OOXML and conditional `xlrd` for genuine BIFF `.xls` files. | Reads workbook bytes only. The supplied `.xls` files are OOXML workbooks; formulas use cached values by default. Rejects unsupported containers, missing sheets, blank/duplicate headers. |
| `core/validation.py` | Supplies small source-schema and numeric-value checks used before matching. | `ValidationIssue`, `validate_schema()`, `validate_numeric_fields()`. | Accepts columns/record dictionaries; returns structured findings without mutating source values. |
| `core/normalization.py` | Normalizes Unicode names and supported measurement units, and performs conversions only within compatible dimensions. | `UNIT_DEFINITIONS`, `IncompatibleUnitsError`, `normalize_name()`, `token_sort_key()`, `normalize_unit()`, `convert_quantity()`, `NormalizedMeasurement`, `normalize_measurement()`. | Pure in-memory transformations. Mass, volume, piece, bundle, and punnet are separate dimensions. |
| `core/attributes.py` | Extracts sizes and constructs consistent in-memory product records from catalogue and farmer rows while preserving the original source fields. | `SizeRange`, `extract_size()`, `CanonicalProduct`, `catalogue_product()`, `farmer_product()`. Depends on normalization. | Receives raw dictionaries; returns canonical records and size ranges. It does not change workbook rows. |
| `core/taxonomy.py` | Applies explicit supplier-to-catalogue category/subcategory mapping and distinguishes compatible, unknown, and conflicting taxonomy. | `Compatibility`, `CategoryResolution`, `DEFAULT_CATEGORY_ALIASES`, `resolve_category()`. Depends on name normalization. | Receives category strings and optional aliases; returns a structured result with a reason. Parent-only mapping does not verify a populated subcategory. |
| `core/candidate_generation.py` | Builds an in-memory inverted index and returns a bounded, high-recall set of catalogue candidates. Known category conflicts are excluded; unknown details remain reviewable. | `DEFAULT_MAX_CANDIDATES`, `CandidateIndex`, `_tokens()`, `generate_candidates()`. Depends on canonical products, normalization, taxonomy, and `matching.results.Candidate`. | Receives catalogue products and one farmer product; returns candidates with blocking reasons and ranking scores. No persistence. |
| `core/quantity.py` | Checks delivered quantity, pack size, and pack count arithmetic separately from catalogue stock-unit compatibility and catalogue variant size. | `StockIncrement`, `validate_pack_arithmetic()`, `validate_stock_increment()`. Depends on canonical products and unit normalization. | Returns success or a specific failure code/reason; performs no update. A source arithmetic match alone does not establish conversion into catalogue stock units. |
| `core/confidence.py` | Combines available matching evidence and applies score, evidence-coverage, candidate-margin, attribute, input-value, and stock-conversion gates. | `DEFAULT_WEIGHTS`, `Decision`, `ConfidenceResult`, `classify_match()`. | Receives signal scores and gate results; returns a weighted similarity score, coverage, decision, eligibility flag, and reasons. Missing signals are omitted from evidence rather than treated as matches; the score is not calibrated probability. |
| `core/output_validation.py` | Refuses to complete a run if source hashes, catalogue fields, report coverage, row counts, method metrics, worker counts, stock reviews, or cache state disagree. | `OutputValidationError`, `validate_reconciliation_outputs()`, `_file_hash()`. Depends on ingestion and report sheet definitions. | Reads source, updated catalogue, and report workbooks. It verifies every input record has exactly one decision and all unapproved catalogue cells remain equal to source. |
| `core/updater.py` | Writes approved numeric cell changes into a separate OOXML catalogue copy while preserving all other package parts. | `EDITABLE_COLUMNS`, `ApprovedUpdate`, `_worksheet_part()`, `_number_text()`, `_replace_cell_value()`, `update_catalogue()`. Depends on `core.ingestion` and `openpyxl` column indexing. | Reads the source ZIP package; only permits `price`, `mrp_price`, and `stock`; writes a temporary workbook, checks ZIP integrity and schema, then atomically replaces the destination. Never opens the input for writing. |

## Matching engine and worker orchestration

| Relative path | What it does and why it exists | Important definitions and dependencies | Inputs, outputs, and side effects |
|---|---|---|---|
| `matching/results.py` | Defines the shared data contracts passed among strategies. | `StrategyResult`, `Candidate`. Uses `CanonicalProduct`. | In-memory records for strategy, state, candidate ID, score, evidence, reason, and candidate blocking metadata. |
| `matching/exact.py` | Checks unique item-code identity when an identifier is supplied, then normalized parent/variant identity; collisions are explicit. | `identifier_index()`, `match_exact()`. Uses canonical records, normalization, and `StrategyResult`. | Returns one exact result. A duplicated identifier or parent identity is not treated as a unique match. |
| `matching/fuzzy.py` | Scores normalized names using RapidFuzz; provides a clearly marked standard-library fallback if RapidFuzz is absent. It may fold in size-overlap evidence. | `_fallback_ratio()`, `score_names()`, `match_fuzzy()`. Uses `rapidfuzz` optionally, `difflib`, normalization, and matching result types. | Returns ranked per-candidate results and engine attribution. It has no external service calls. |
| `matching/attribute_matcher.py` | Evaluates category/subcategory, size dimension/overlap, and brand compatibility as explicit candidate evidence and hard conflicts. | `match_attributes()`. Uses `CanonicalProduct`, taxonomy, and result types. | Receives one farmer product and one candidate; returns compatibility evidence/reasons, not a catalogue edit. |
| `matching/semantic.py` | Generates embeddings in batches, compares cosine similarity, and maps cosine into a 0–100 ranking signal. It is called only when orchestration says semantic work is needed. | `cosine_similarity()`, `normalize_cosine_score()`, `SemanticMatcher.embed_many()`, `SemanticMatcher.rank()`. Uses the local model manager and SQLite embedding store. | Cache lookups happen before inference. Only cache misses invoke the model; new vectors are written to the cache. |
| `core/orchestrator.py` | Runs worker functions with timeouts, a concurrency semaphore, bounded retries, and explicit terminal states. Exact runs first; fuzzy and attribute tasks run together; semantic runs only if fuzzy evidence is unavailable or ambiguous. | `WorkerState`, `WorkerOutcome`, `OrchestrationResult`, `run_worker()`, `_result_state()`, `orchestrate()`, `_semantic_needed()`. Uses `asyncio.to_thread()` for blocking work. | Returns outcomes with state, attempts, elapsed time, and error. It does not create a process pool or distributed queue. |

## AI and persistence

| Relative path | What it does and why it exists | Important definitions and dependencies | Inputs, outputs, and side effects |
|---|---|---|---|
| `infrastructure/model_manager.py` | Locates and lazily loads the configured local Sentence Transformer model. | `LocalModelUnavailable`, `LocalModelManager.discover()`, `load()`, `model`. Uses environment/config paths and `sentence-transformers`. | Looks in `PRODUCT_RECONCILER_MODEL_PATH`, `data/models/`, then the existing Hugging Face cache. It does not download a model or call an AI API. Inference is on CPU by default. |
| `infrastructure/embedding_store.py` | Stores vectors in SQLite under a hash of normalized text content plus model version. | `EmbeddingStore`, `content_hash()`, `cache_key()`, `get()`, `put()`. Uses SQLite and binary float packing. | Creates `data/cache/embeddings.sqlite` and reads/writes vector rows. The model version is part of the cache identity to avoid cross-model reuse. |
| `infrastructure/cache.py` | Tracks import hashes and their running/completed/failed state to prevent accidental reprocessing. | `DuplicateImportError`, `ImportRecord`, `ImportLedger.begin()`, `complete()`, `fail()`, `get()`. | Creates and updates `data/cache/imports.sqlite`. `begin()` uses `BEGIN IMMEDIATE`; a completed hash raises unless `--override-import` is set. |

## Reporting, configuration, and tests

| Relative path | What it does and why it exists | Important definitions and dependencies | Inputs, outputs, and side effects |
|---|---|---|---|
| `reporting/excel_reports.py` | Creates the ten-sheet audit report with fixed headers, filters, frozen headings, and bounded column widths. | `SHEET_COLUMNS`, `write_matching_report()`, `_excel_value()`. Uses `openpyxl`. | Receives decision/finding rows and metrics; writes `Matching_Report.xlsx`. Structured evidence is serialized as JSON text. |
| `config.yaml` | Holds category aliases, score weights and thresholds, candidate cap, local model settings, quantity tolerances, and worker settings. | Consumed by `core.config`, `core.reconcile`, taxonomy, scoring, quantity checks, and worker orchestration. | Settings only; no credentials. The default worker configuration allows concurrency 3, a 120-second timeout, and one retry. |
| `requirements.txt` | Pins Python package versions used by the application and tests. | Includes PyYAML, NumPy, pandas, openpyxl, xlrd, RapidFuzz, sentence-transformers, and pytest. | Dependency install input. Current application modules do not directly import pandas; `xlrd` is a conditional reader for genuine BIFF files. |
| `skills-lock.json` | Records the Archify and Archify PR skill source and content hashes created by the project-only installation. | Generated by `skills@latest`; not imported by application code. | Installation metadata only. It contains no app credentials. |
| `.gitignore` | Excludes virtual environments, caches, local models, supplied workbook files, and generated outputs from Git. | Used by Git only. | Prevents local data, model files, SQLite caches, and outputs from being committed by default. |
| `README.md` | Explains installation, CLI use, default file paths, model setup, safety behavior, architecture decisions, and assignment handoff. | Links to the architecture decision record, submission notes, walkthrough, file guide, and existing audit docs. | Documentation only. |
| `ARCHITECTURE.md` | Describes the implemented Python packages, execution flow, unit boundaries, and local-only deployment assumptions. | Documentation only; the source-backed interactive diagrams are in `docs/architecture/`. | No runtime effect. |
| `DATA_INSPECTION.md` | Records the supplied workbook shape and data observations used to understand the assignment inputs. | Documentation only. | No runtime effect; workbook data files themselves are ignored. |
| `MATCHING_STRATEGY.md` | Documents candidate generation, match signals, compatibility gates, confidence decisions, and score interpretation. | Documentation only; runtime rules are implemented in `core/` and `matching/`. | No runtime effect. |
| `TESTING.md` | Lists the local pytest command and the coverage areas represented by the regression suite. | Documentation only. | No runtime effect. |
| `VALIDATION_RESULTS.md` | Records the latest supplied-file execution, decisions, metric definitions, tests, and catalogue-cell diff. | Evidence summary from the completed audit run. | Documentation only; generated workbooks remain in ignored `output/`. |

## Documentation added for the Archify stage

| Relative path | What it contains |
|---|---|
| `docs/CODEBASE_FILE_GUIDE.md` | This file-by-file inventory, dependency map, runtime-data notes, and project-scope boundaries. |
| `docs/SYSTEM_WALKTHROUGH.md` | End-to-end explanation from CLI input through validation, candidate matching, decisions, workbook updates, audit reports, and import-ledger completion. |
| `docs/ARCHITECTURE_DECISIONS.md` | Records the current local CLI, safe-write, explicit-compatibility, conditional-semantic, and output-validation choices with their trade-offs. |
| `docs/SUBMISSION_NOTES.md` | Recommends which result workbooks to upload, gives the solution repository link, and includes a submission note/checklist. |
| `docs/architecture/README.md` | Index of the source-backed interactive diagrams and their automated verification status. |
| `docs/architecture/product-reconciler-overview.architecture.json` | Editable Archify specification for the system overview. |
| `docs/architecture/product-reconciler-overview.html` | Standalone system overview. Core validation/delivery/check passed; browser cleanup failed on a Windows temporary-profile permission error. |
| `docs/architecture/matching-pipeline.workflow.json` | Editable specification for the per-record matching and decision workflow. |
| `docs/architecture/matching-pipeline.html` | Standalone, fully browser-checked workflow diagram. |
| `docs/architecture/excel-dataflow.dataflow.json` | Editable specification for the workbook-to-workbook dataflow and validation boundary. |
| `docs/architecture/excel-dataflow.html` | Standalone, browser-checked Excel dataflow diagram. Its route-readability recommendation is advisory and was not visually reviewed. |
| `docs/architecture/product-reconciler-overview.finalize.json` | Detailed Archify gate receipt: validation, delivery, and strict artifact check passed; browser profile cleanup failed. |
| `docs/architecture/product-reconciler-overview.finalize-summary.json` | Compact architecture finalization status used by the diagram index. |
| `docs/architecture/product-reconciler-overview.delivery.json` | Provenance receipt for the delivered architecture HTML. |
| `docs/architecture/product-reconciler-overview.browser-check.json` | Browser-check evidence showing the Windows temporary-profile cleanup failure. |
| `docs/architecture/matching-pipeline.finalize.json` | Detailed workflow validation, delivery, artifact, source-reference, and browser-check results. |
| `docs/architecture/matching-pipeline.finalize-summary.json` | Compact workflow finalization status. |
| `docs/architecture/matching-pipeline.delivery.json` | Provenance receipt for the delivered workflow HTML. |
| `docs/architecture/matching-pipeline.browser-check.json` | Browser-check evidence for the workflow HTML. |
| `docs/architecture/excel-dataflow.finalize.json` | Detailed dataflow validation, delivery, artifact, source-reference, and browser-check results, including route-review advisories. |
| `docs/architecture/excel-dataflow.finalize-summary.json` | Compact dataflow finalization status. |
| `docs/architecture/excel-dataflow.delivery.json` | Provenance receipt for the delivered dataflow HTML. |
| `docs/architecture/excel-dataflow.browser-check.json` | Browser-check evidence for the dataflow HTML. |
| `docs/architecture/palak-record.finalize.json` | Failed sequence finalization diagnostics retained for troubleshooting. |
| `docs/architecture/palak-record.finalize-summary.json` | Compact sequence failure status. |
| `docs/architecture/palak-record.delivery.json` | Delivery receipt from an earlier sequence draft; not evidence of a current published sequence. |
| `docs/architecture/palak-record.delivery-pending.json` | Pending/failing delivery evidence from the rejected sequence candidate. |
| `docs/architecture/product-reconciler-overview.review-2/product-reconciler-overview.finalize.json` | Second architecture finalization attempt after cleanup recovery; retained browser cleanup failure details. |
| `docs/architecture/product-reconciler-overview.review-2/product-reconciler-overview.finalize-summary.json` | Compact status for the second architecture finalization attempt. |
| `docs/architecture/product-reconciler-overview.review-2/product-reconciler-overview.browser-check.json` | Browser-check receipt from the second architecture attempt. |
| `docs/architecture/palak-record.sequence.json` and `palak-record.*.json` | Retained sequence-draft specification and receipts; the renderer rejected canvas constraints, so no sequence HTML is published. |

### Test files

| Relative path | Behavior covered |
|---|---|
| `tests/test_cache.py` | Embedding cache persistence and model-version separation, cache-miss batch encoding, cosine scores, and vector dimensions. |
| `tests/test_import_ledger.py` | Completed-import rejection and explicit override behavior in the SQLite ledger. |
| `tests/test_ingestion.py` | Workbook container detection, supplied sheet names/headers/record counts, and invalid worksheet/container handling. |
| `tests/test_main.py` | CLI duplicate-import message, exit behavior, and the override hint. |
| `tests/test_matching.py` | Identifier collisions, parent/variant exact identity, candidate-index recall, incompatible attributes, and fuzzy name behavior. |
| `tests/test_orchestrator.py` | Missing-signal handling, confidence gates, stock-unit blocks, worker retries/unavailability, exact short-circuit, and conditional semantic execution. |
| `tests/test_output_validation.py` | Accepts complete report/catalogue outputs and rejects incomplete farmer-row coverage; exercises method, worker, stock, and cache-state summary reconciliation. |
| `tests/test_preprocessing.py` | Unicode and spelling normalization, unit conversion, size compatibility, explicit taxonomy mapping, and source schema/numeric validation. |
| `tests/test_quantity.py` | Pack arithmetic, catalogue stock-unit compatibility, Papaya kg-to-piece rejection, Rose Apple missing-variant behavior, and score mapping. |
| `tests/test_reporting.py` | Report separation of source-data errors from catalogue identifier warnings. |
| `tests/test_supplier_regressions.py` | Historical approved/unmatched decisions; Yellow Capsicum taxonomy; Papaya stock unit; Rose Apple variant; Beetroot incompatible candidate; duplicate IDs/import; missing prices; worker/cache metrics; only approved catalogue updates. Uses a deterministic semantic test encoder. |
| `tests/test_updater.py` | Allowed-cell-only writes, source preservation, protected-column rejection, duplicate update-row rejection, and source hash stability. |

## Dependency map

- `main.py` → `core.reconcile` → `core.config`, `core.ingestion`, `core.validation`, `core.attributes`, `core.candidate_generation`, `core.orchestrator`, `core.confidence`, `core.quantity`, `core.updater`, `core.output_validation`, `infrastructure.*`, `matching.*`, `reporting.excel_reports`.
- `core.attributes` → `core.normalization`.
- `core.taxonomy` → `core.normalization`; `core.candidate_generation` → `core.attributes`, `core.normalization`, `core.taxonomy`, `matching.results`.
- `matching.exact`, `matching.fuzzy`, and `matching.attribute_matcher` → canonical product and result types; the attribute matcher also → taxonomy.
- `matching.semantic` → `infrastructure.embedding_store` and `infrastructure.model_manager`.
- `core.orchestrator` → Python `asyncio`; it accepts strategy callables and returns `WorkerOutcome`/`OrchestrationResult` values.
- `core.quantity` → canonical product and unit normalization; `core.confidence` is a pure decision helper.
- `core.updater` → `core.ingestion` and `openpyxl`; `core.output_validation` → ingestion and report sheet contract.
- `reporting.excel_reports` → `openpyxl`; `infrastructure.cache` and `infrastructure.embedding_store` → Python `sqlite3`.
- Tests depend on the specific modules they exercise and use pytest temporary paths; integration regressions read the supplied local workbooks and replace inference with a deterministic test encoder.

## Data files and exclusions

The CLI defaults to `data/input/Product Details XL.xls` and `data/input/Farmer Extract XL.xls`. Matching local copies are `input/Product Details XL.xls` and `input/Farmer Extract XL.xls`; `main.py` does not select those copies by default, but they can be passed with CLI arguments. All four `.xls` files contain OOXML workbooks and are ignored local inputs. `data/models/.gitkeep` reserves the local model directory.

Generated `output/*.xlsx` reports, `output/logs/*.jsonl`, `data/cache/*.sqlite`, actual model files, `.venv/`, Python bytecode, and pytest cache are local runtime artifacts and excluded from the main code explanation. The project-only install lives under `.agents/skills/`; its 452 installed third-party skill files are not application source and are deliberately not expanded in this guide. The lock manifest is covered above.
