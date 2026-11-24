import asyncio
import logging
import multiprocessing as mp
from threading import Lock

from app.algorithms.composition_adapter import color_model
from app.algorithms.engine_adapter import EngineInputError
from app.algorithms.reference import verify_startup

logger = logging.getLogger(__name__)


def _initialize() -> None:
    verify_startup()
    color_model()


class AlgorithmPool:
    """A bounded process lane. Terminate stalled calculations before reusing the lane."""

    def __init__(self, timeout: float = 2.0):
        self.timeout = timeout
        self._lock = Lock()
        self._pool = None
        self._closed = False

    def _start(self) -> None:
        if self._closed:
            raise RuntimeError("Algorithm pool is closed")
        if self._pool is not None:
            return
        self._pool = mp.get_context("spawn").Pool(processes=1)
        try:
            self._pool.apply_async(_initialize).get(timeout=30)
        except BaseException:
            self._stop()
            raise

    def _stop(self) -> None:
        if self._pool is not None:
            self._pool.terminate()
            self._pool.join()
            self._pool = None

    async def start(self) -> None:
        await asyncio.to_thread(self._start)

    def run(self, function, *args, **kwargs):
        if not self._lock.acquire(timeout=self.timeout):
            logger.warning("algorithm.pool_timeout")
            raise EngineInputError("engine_timeout", "The calculation worker is busy")
        try:
            for _attempt in range(2):
                self._start()
                result = self._pool.apply_async(function, args, kwargs)
                try:
                    return result.get(timeout=self.timeout)
                except mp.TimeoutError:
                    self._stop()
            logger.warning("algorithm.pool_timeout")
            raise EngineInputError(
                "engine_timeout", "The calculation did not finish in time"
            )
        finally:
            self._lock.release()

    async def run_async(self, function, *args, **kwargs):
        return await asyncio.to_thread(self.run, function, *args, **kwargs)

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self._stop()
