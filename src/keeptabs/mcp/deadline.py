"""Bound caller time even when an OS resolver ignores coroutine cancellation."""

import asyncio
import time
from collections.abc import Awaitable, Callable
from concurrent.futures import CancelledError, ThreadPoolExecutor
from threading import BoundedSemaphore
from typing import TypeVar

T = TypeVar("T")


def run_async_exchange[Result](exchange: Callable[[], Awaitable[Result]]) -> Result:
    # Runner's default-executor join expires after 300s on Python 3.12. Own
    # that executor too: even after Runner gives up, its resolver must finish
    # before this worker releases admission. The request thread never joins it.
    # Current HTTPX DNS uses this executor; a different resolver requires review.
    with ThreadPoolExecutor(max_workers=1, thread_name_prefix="keeptabs-dns") as resolver:

        async def run() -> Result:
            asyncio.get_running_loop().set_default_executor(resolver)
            return await exchange()

        return asyncio.run(run())


class AuthenticationBusy(Exception):
    pass


class BoundedExchange:
    def __init__(self, workers: int) -> None:
        self.slots = BoundedSemaphore(workers)
        self.executor = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="keeptabs-auth")

    def run(self, exchange: Callable[[], T], timeout: float) -> T:
        deadline = time.monotonic() + timeout
        if not self.slots.acquire(blocking=False):
            raise AuthenticationBusy
        try:
            future = self.executor.submit(exchange)
        except RuntimeError:
            self.slots.release()
            raise AuthenticationBusy from None
        # Keep the slot until the actual worker finishes, including resolver
        # cleanup. A timed-out caller cannot create an unbounded worker/queue.
        future.add_done_callback(lambda _: self.slots.release())
        try:
            return future.result(timeout=max(0, deadline - time.monotonic()))
        except (TimeoutError, CancelledError):
            future.cancel()
            # Never join a resolver on the request/DB-transaction thread. Late
            # results are discarded; a stuck AS exhausts only this fixed budget.
            raise TimeoutError from None


EXCHANGES = BoundedExchange(workers=4)
