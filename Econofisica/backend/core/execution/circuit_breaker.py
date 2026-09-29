"""
Circuit Breaker Pattern implementation for external API calls.
Prevents cascading failures and allows the system to recover gracefully.

CRIT-05 fix (2026-04-16):
  - All state mutations are now protected by an asyncio.Lock to prevent races
    when multiple coroutines call .call() concurrently.
  - HALF_OPEN allows exactly ONE probe at a time. While the probe is in flight,
    other concurrent requests are rejected (CircuitBreakerOpenException). This
    matches the canonical Hystrix/resilience4j semantics.
"""
import time
import asyncio
from typing import Callable, Any
import logging

logger = logging.getLogger(__name__)

class CircuitBreakerOpenException(Exception):
    """Raised when the circuit is open and requests are blocked."""
    pass

class CircuitBreaker:
    def __init__(self, failure_threshold: int = 5, recovery_timeout: int = 60, name: str = "Service"):
        """
        Args:
            failure_threshold: Number of consecutive failures before opening the circuit.
            recovery_timeout: Seconds to wait before attempting recovery (HALF_OPEN).
            name: Name of the service being protected (for logging).
        """
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout
        self.name = name
        self.failure_count = 0
        self.last_failure_time = 0
        self.state = "CLOSED"  # CLOSED, OPEN, HALF_OPEN
        # CRIT-05: lock for state mutations + flag to limit HALF_OPEN to a single probe.
        self._lock = asyncio.Lock()
        self._half_open_probe_in_flight = False

    async def _try_acquire_call_slot(self) -> str:
        """Atomically decide whether this coroutine may proceed.

        Returns:
            "ok"            — proceed with the call
            "open"          — circuit OPEN, reject
            "open_no_probe" — HALF_OPEN but probe already in flight, reject
        """
        async with self._lock:
            now = time.time()
            if self.state == "OPEN":
                if now - self.last_failure_time > self.recovery_timeout:
                    # Transition to HALF_OPEN and claim the single probe slot.
                    self.state = "HALF_OPEN"
                    self._half_open_probe_in_flight = True
                    logger.info(f"CircuitBreaker[{self.name}]: HALF_OPEN - Attempting recovery (single probe)...")
                    return "ok"
                return "open"
            if self.state == "HALF_OPEN":
                if self._half_open_probe_in_flight:
                    return "open_no_probe"
                # Defensive: only one probe should ever be in flight, but if
                # this branch is reached, we hand the slot to this caller.
                self._half_open_probe_in_flight = True
                return "ok"
            # CLOSED
            return "ok"

    async def _record_success(self):
        async with self._lock:
            if self.state != "CLOSED":
                self.state = "CLOSED"
                self.failure_count = 0
                logger.info(f"CircuitBreaker[{self.name}]: CLOSED - Recovered successfully.")
            self._half_open_probe_in_flight = False

    async def _record_failure(self, exc: Exception):
        async with self._lock:
            self.failure_count += 1
            self.last_failure_time = time.time()
            self._half_open_probe_in_flight = False
            logger.warning(
                f"CircuitBreaker[{self.name}]: Failure {self.failure_count}/{self.failure_threshold} - {exc}"
            )
            if self.failure_count >= self.failure_threshold and self.state != "OPEN":
                self.state = "OPEN"
                logger.error(
                    f"CircuitBreaker[{self.name}]: OPEN - Too many failures. Blocking for {self.recovery_timeout}s."
                )

    async def call(self, func: Callable, *args, **kwargs) -> Any:
        """
        Executes an async function with circuit breaker protection.
        """
        slot = await self._try_acquire_call_slot()
        if slot != "ok":
            if slot == "open":
                remaining = max(0, int(self.recovery_timeout - (time.time() - self.last_failure_time)))
                raise CircuitBreakerOpenException(
                    f"CircuitBreaker[{self.name}] is OPEN. Retry in {remaining}s"
                )
            # slot == "open_no_probe"
            raise CircuitBreakerOpenException(
                f"CircuitBreaker[{self.name}] is HALF_OPEN with probe in flight. Retry shortly."
            )

        try:
            if asyncio.iscoroutinefunction(func):
                result = await func(*args, **kwargs)
            else:
                # If it's a synchronous function, run it in a thread to avoid blocking
                result = await asyncio.to_thread(func, *args, **kwargs)
        except Exception as e:
            await self._record_failure(e)
            raise

        await self._record_success()
        return result
