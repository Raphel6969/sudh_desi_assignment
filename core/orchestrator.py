"""Progressive, bounded execution of matching strategies."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from enum import Enum
import time
from typing import Any, Callable


class WorkerState(str, Enum):
    SUCCESS = "SUCCESS"
    NO_MATCH = "NO_MATCH"
    UNAVAILABLE = "UNAVAILABLE"
    SKIPPED = "SKIPPED"


@dataclass(frozen=True)
class WorkerOutcome:
    name: str
    state: WorkerState
    result: Any = None
    attempts: int = 0
    elapsed_seconds: float = 0.0
    error: str | None = None


@dataclass(frozen=True)
class OrchestrationResult:
    exact: WorkerOutcome
    fuzzy: WorkerOutcome
    attributes: WorkerOutcome
    semantic: WorkerOutcome


async def run_worker(
    name: str,
    worker: Callable[[], Any] | None,
    *,
    semaphore: asyncio.Semaphore,
    timeout_seconds: float,
    retries: int = 1,
) -> WorkerOutcome:
    """Run a blocking strategy off-loop with one bounded retry by default."""

    if worker is None:
        return WorkerOutcome(name, WorkerState.SKIPPED)
    attempts_allowed = retries + 1
    errors: list[str] = []
    started = time.perf_counter()
    async with semaphore:
        for attempt in range(1, attempts_allowed + 1):
            try:
                result = await asyncio.wait_for(
                    asyncio.to_thread(worker), timeout=timeout_seconds
                )
                state = _result_state(result)
                return WorkerOutcome(
                    name,
                    state,
                    result,
                    attempt,
                    time.perf_counter() - started,
                )
            except Exception as error:  # Worker isolation: classify, then report.
                errors.append(f"attempt {attempt}: {type(error).__name__}: {error}")
    return WorkerOutcome(
        name,
        WorkerState.UNAVAILABLE,
        attempts=attempts_allowed,
        elapsed_seconds=time.perf_counter() - started,
        error=" | ".join(errors),
    )


def _result_state(result: Any) -> WorkerState:
    if result is None:
        return WorkerState.NO_MATCH
    if isinstance(result, (list, tuple)) and not result:
        return WorkerState.NO_MATCH
    states = [getattr(item, "state", None) for item in (result if isinstance(result, (list, tuple)) else [result])]
    if states and all(str(state) == WorkerState.NO_MATCH.value for state in states):
        return WorkerState.NO_MATCH
    if any(str(state) == WorkerState.UNAVAILABLE.value for state in states):
        return WorkerState.UNAVAILABLE
    return WorkerState.SUCCESS


async def orchestrate(
    *,
    exact_worker: Callable[[], Any],
    fuzzy_worker: Callable[[], Any],
    attribute_worker: Callable[[], Any],
    semantic_worker: Callable[[], Any] | None,
    timeout_seconds: float = 20.0,
    max_concurrency: int = 3,
    retries: int = 1,
) -> OrchestrationResult:
    """Run exact first, then fuzzy/attributes, then semantic if still uncertain."""

    if max_concurrency < 1:
        raise ValueError("max_concurrency must be positive.")
    semaphore = asyncio.Semaphore(max_concurrency)
    exact = await run_worker(
        "exact", exact_worker, semaphore=semaphore,
        timeout_seconds=timeout_seconds, retries=retries,
    )

    exact_result = exact.result
    definitive_identifier = (
        exact.state is WorkerState.SUCCESS
        and getattr(exact_result, "candidate_id", None) is not None
        and getattr(exact_result, "evidence", {}).get("kind") == "unique_item_code"
    )
    if definitive_identifier:
        fuzzy = WorkerOutcome("fuzzy", WorkerState.SKIPPED)
        attributes = await run_worker(
            "attributes", attribute_worker, semaphore=semaphore,
            timeout_seconds=timeout_seconds, retries=retries,
        )
        semantic = WorkerOutcome("semantic", WorkerState.SKIPPED)
        return OrchestrationResult(exact, fuzzy, attributes, semantic)

    fuzzy, attributes = await asyncio.gather(
        run_worker("fuzzy", fuzzy_worker, semaphore=semaphore,
                   timeout_seconds=timeout_seconds, retries=retries),
        run_worker("attributes", attribute_worker, semaphore=semaphore,
                   timeout_seconds=timeout_seconds, retries=retries),
    )
    semantic_needed = _semantic_needed(fuzzy)
    semantic = await run_worker(
        "semantic",
        semantic_worker if semantic_needed else None,
        semaphore=semaphore,
        timeout_seconds=timeout_seconds,
        retries=retries,
    )
    return OrchestrationResult(exact, fuzzy, attributes, semantic)


def _semantic_needed(fuzzy: WorkerOutcome) -> bool:
    if fuzzy.state is not WorkerState.SUCCESS:
        return True
    results = fuzzy.result if isinstance(fuzzy.result, (list, tuple)) else [fuzzy.result]
    scores = sorted(
        [float(item.score) for item in results if getattr(item, "score", None) is not None],
        reverse=True,
    )
    return not scores or scores[0] < 95 or (len(scores) > 1 and scores[0] - scores[1] < 8)
