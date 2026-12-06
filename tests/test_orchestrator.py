import asyncio

from core.confidence import Decision, classify_match
from core.orchestrator import WorkerState, orchestrate, run_worker
from matching.results import StrategyResult


def test_confidence_missing_signals_do_not_count_as_matches() -> None:
    result = classify_match(
        {"name": 100, "semantic": None, "category": None, "variant": None, "other": None},
        candidate_margin=20,
        critical_attributes_compatible=True,
    )
    assert result.score == 100
    assert result.evidence_coverage == 0.35
    assert result.decision is Decision.MANUAL_REVIEW
    assert result.auto_update_eligible is False


def test_confidence_blocks_ambiguous_and_invalid_updates() -> None:
    ambiguous = classify_match(
        {"name": 99, "semantic": 99, "category": 100, "variant": 100, "other": 100},
        candidate_margin=3,
        critical_attributes_compatible=True,
    )
    invalid = classify_match(
        {"name": 99, "semantic": 99, "category": 100, "variant": 100, "other": 100},
        candidate_margin=10,
        critical_attributes_compatible=True,
        incoming_values_valid=False,
    )
    assert ambiguous.auto_update_eligible is False
    assert "candidate margin is missing or below the required minimum" in ambiguous.reasons
    assert invalid.auto_update_eligible is False


def test_confidence_does_not_auto_approve_unverified_stock_conversion() -> None:
    result = classify_match(
        {"name": 100, "semantic": 100, "category": 100, "variant": 100, "other": 100},
        candidate_margin=20,
        critical_attributes_compatible=True,
        stock_conversion_valid=False,
    )

    assert result.decision is Decision.HIGH_CONFIDENCE
    assert result.auto_update_eligible is False
    assert "candidate stock conversion could not be verified" in result.reasons


def test_worker_retries_once_and_reports_unavailable_after_two_failures() -> None:
    calls = {"count": 0}

    def flaky():
        calls["count"] += 1
        if calls["count"] == 1:
            raise TimeoutError("temporary")
        return StrategyResult("test", "SUCCESS", score=90)

    async def run():
        semaphore = asyncio.Semaphore(2)
        success = await run_worker("flaky", flaky, semaphore=semaphore, timeout_seconds=2)
        failure = await run_worker(
            "broken", lambda: (_ for _ in ()).throw(RuntimeError("broken")),
            semaphore=semaphore, timeout_seconds=2,
        )
        return success, failure

    success, failure = asyncio.run(run())
    assert success.state is WorkerState.SUCCESS and success.attempts == 2
    assert failure.state is WorkerState.UNAVAILABLE and failure.attempts == 2


def test_orchestrator_skips_semantic_when_top_exact_is_clear() -> None:
    fuzzy = [
        StrategyResult("fuzzy", "SUCCESS", "a", 99),
        StrategyResult("fuzzy", "SUCCESS", "b", 90),
    ]
    calls = {"semantic": 0}

    def semantic():
        calls["semantic"] += 1
        return []

    result = asyncio.run(
        orchestrate(
            exact_worker=lambda: StrategyResult("exact", "NO_MATCH"),
            fuzzy_worker=lambda: fuzzy,
            attribute_worker=lambda: StrategyResult("attributes", "SUCCESS", "a", 100),
            semantic_worker=semantic,
        )
    )

    assert result.semantic.state is WorkerState.SKIPPED
    assert calls["semantic"] == 0


def test_orchestrator_runs_semantic_for_ambiguous_fuzzy_candidates() -> None:
    fuzzy = [
        StrategyResult("fuzzy", "SUCCESS", "a", 90),
        StrategyResult("fuzzy", "SUCCESS", "b", 89),
    ]
    result = asyncio.run(
        orchestrate(
            exact_worker=lambda: StrategyResult("exact", "NO_MATCH"),
            fuzzy_worker=lambda: fuzzy,
            attribute_worker=lambda: StrategyResult("attributes", "SUCCESS", "a", 50),
            semantic_worker=lambda: [StrategyResult("semantic", "SUCCESS", "a", 0.9)],
        )
    )
    assert result.semantic.state is WorkerState.SUCCESS
