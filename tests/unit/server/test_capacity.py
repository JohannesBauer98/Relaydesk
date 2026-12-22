import asyncio
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch

from server.core.audit import request_id
from server.workers import routes


class CapacityTests(unittest.IsolatedAsyncioTestCase):
    async def test_cancelled_request_keeps_capacity_until_worker_exits(self):
        started, release = Event(), Event()
        calls = []

        def blocked(data, request):
            calls.append(data.id)
            started.set()
            release.wait(5)
            return request_id.get()

        def submit(rid):
            return asyncio.create_task(routes.step(SimpleNamespace(id=rid), None))

        with (
            ThreadPoolExecutor(1) as executor,
            patch.object(routes, "inference", executor),
            patch.object(routes, "slots", asyncio.BoundedSemaphore(1)),
            patch.object(routes, "decide", blocked),
        ):
            request_id.set("sample")
            first = submit(1)
            try:
                self.assertTrue(await asyncio.to_thread(started.wait, 2))
                first.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await first
                cancelled = submit(2)
                queued = submit(3)
                await asyncio.sleep(0)
                cancelled.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await cancelled
                self.assertFalse(queued.done())
                self.assertEqual(list(routes.inflight.values()), [1])
                self.assertEqual(await asyncio.to_thread(str, 42), "42")
            finally:
                release.set()
            self.assertEqual(await asyncio.wait_for(queued, 2), "sample")
            self.assertEqual(calls, [1, 3])
            self.assertFalse(routes.inflight)
