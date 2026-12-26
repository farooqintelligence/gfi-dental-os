'''Per-tenant, per-route in-process circuit breaker for GFI Model Gateway.'''

from __future__ import annotations

from dataclasses import dataclass
from threading import Lock
from time import monotonic
from typing import Callable


@dataclass
class _BreakerState:
    consecutive_failures: int = 0
    opened_until: float = 0.0


class CircuitBreakerRegistry:
    '''Tracks consecutive upstream failures per (clinic_id, provider, model).'''

    def __init__(
        self,
        *,
        failure_threshold: int = 3,
        cooldown_seconds: float = 30.0,
        clock: Callable[[], float] = monotonic,
    ) -> None:
        self._failure_threshold = max(1, failure_threshold)
        self._cooldown_seconds = max(1.0, cooldown_seconds)
        self._clock = clock
        self._lock = Lock()
        self._states: dict[tuple[int, str, str], _BreakerState] = {}

    def is_open(self, clinic_id: int, provider: str, model: str) -> bool:
        key = (clinic_id, provider, model)
        now = self._clock()
        with self._lock:
            state = self._states.get(key)
            if state is None:
                return False
            if state.opened_until > now:
                return True
            if state.opened_until > 0.0:
                # Half-open probe window: allow next attempt cleanly.
                state.opened_until = 0.0
                state.consecutive_failures = max(0, self._failure_threshold - 1)
            return False

    def record_success(self, clinic_id: int, provider: str, model: str) -> None:
        key = (clinic_id, provider, model)
        with self._lock:
            self._states.pop(key, None)

    def record_failure(self, clinic_id: int, provider: str, model: str) -> bool:
        '''Record failure; returns True if the circuit is now OPEN.'''
        key = (clinic_id, provider, model)
        now = self._clock()
        with self._lock:
            state = self._states.setdefault(key, _BreakerState())
            state.consecutive_failures += 1
            if state.consecutive_failures >= self._failure_threshold:
                state.opened_until = now + self._cooldown_seconds
                return True
            return False

    def reset(self) -> None:
        with self._lock:
            self._states.clear()
