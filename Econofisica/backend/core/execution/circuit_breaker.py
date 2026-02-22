"""
Circuit Breaker Pattern implementation for external API calls.
Prevents cascading failures and allows the system to recover gracefully.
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

    async def call(self, func: Callable, *args, **kwargs) -> Any:
        """
        Executes an async function with circuit breaker protection.
        """
        if self.state == "OPEN":
            if time.time() - self.last_failure_time > self.recovery_timeout:
                self.state = "HALF_OPEN"
                logger.info(f"CircuitBreaker[{self.name}]: HALF_OPEN - Attempting recovery...")
            else:
                remaining = int(self.recovery_timeout - (time.time() - self.last_failure_time))
                raise CircuitBreakerOpenException(f"CircuitBreaker[{self.name}] is OPEN. Retry in {remaining}s")

        try:
            # Execute the function
            if asyncio.iscoroutinefunction(func):
                result = await func(*args, **kwargs)
            else:
                # If it's a synchronous function, run it in a thread to avoid blocking
                result = await asyncio.to_thread(func, *args, **kwargs)

            # Success handling
            if self.state != "CLOSED":
                self.state = "CLOSED"
                self.failure_count = 0
                logger.info(f"CircuitBreaker[{self.name}]: CLOSED - Recovered successfully.")
            return result

        except Exception as e:
            # Failure handling
            self.failure_count += 1
            self.last_failure_time = time.time()
            logger.warning(f"CircuitBreaker[{self.name}]: Failure {self.failure_count}/{self.failure_threshold} - {str(e)}")
            
            if self.failure_count >= self.failure_threshold:
                if self.state != "OPEN":
                    self.state = "OPEN"
                    logger.error(f"CircuitBreaker[{self.name}]: OPEN - Too many failures. Blocking for {self.recovery_timeout}s.")
            
            raise e
