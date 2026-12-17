"""Realtime replay: the same requests a batch would carry, sent over the Messages API.

Results arrive in minutes instead of up to an hour or more, at standard price (about twice
the Batch API). Rate-limit, overload and connection errors are retried with backoff by the
SDK itself (`create_client(max_retries=...)`); a request that still fails is reported as
errored, exactly like an errored batch entry. Results are keyed by custom_id, so callers
treat both transports the same way.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any, Literal, Protocol

CONCURRENCY = 8
MAX_RETRIES = 6  # SDK retries with exponential backoff, honouring retry-after
REQUEST_TIMEOUT_SECONDS = 900.0  # one long answer; also lifts the SDK's streaming guard


class _Request(Protocol):
    custom_id: str
    params: dict[str, Any]


@dataclass(frozen=True)
class RealtimeResult:
    """Shaped like a batch result entry: `type` plus `message` on success."""

    type: Literal["succeeded", "errored"]
    message: Any = None
    error: str | None = None


class RealtimeError(RuntimeError):
    """Every request failed (bad key, no network): end the run like a failed batch would."""


def send_realtime(
    client: Any,
    requests: Sequence[_Request],
    *,
    concurrency: int = CONCURRENCY,
    on_submit: Callable[[str], None] | None = None,
) -> dict[str, RealtimeResult]:
    """Send every request, `concurrency` at a time; returns results keyed by custom_id."""
    if not requests:
        return {}
    if on_submit is not None:
        on_submit("realtime")

    def send(request: _Request) -> tuple[str, RealtimeResult]:
        try:
            message = client.messages.create(**request.params)
        except Exception as exc:  # SDK errors that survived its own retries
            return request.custom_id, RealtimeResult("errored", error=str(exc))
        return request.custom_id, RealtimeResult("succeeded", message=message)

    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        results = dict(pool.map(send, requests))
    if all(r.type == "errored" for r in results.values()):
        first = next(iter(results.values()))
        raise RealtimeError(f"every request failed, e.g. {first.error}")
    return results
