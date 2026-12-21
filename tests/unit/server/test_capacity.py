import asyncio
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import BoundedSemaphore, Event
from unittest.mock import patch

from fastapi import HTTPException

from server.core.audit import request_id
from server.workers import routes


class CapacityTests(unittest.IsolatedAsyncioTestCase):
    async def test_cancelled_request_keeps_capacity_until_worker_exits(self):
        started, release = Event(), Event()

        def blocked(data, request):
            started.set()
            release.wait(5)
            return request_id.get()

        with (
            ThreadPoolExecutor(1) as executor,
            patch.object(routes, "inference", executor),
            patch.object(routes, "slots", BoundedSemaphore(2)),
            patch.object(routes, "decide", blocked),
        ):
            request_id.set("sample")
            first = asyncio.create_task(routes.step(None, None))
            try:
                self.assertTrue(await asyncio.to_thread(started.wait, 2))
                first.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await first
                queued = asyncio.create_task(routes.step(None, None))
                await asyncio.sleep(0)
                with self.assertRaises(HTTPException) as error:
                    await routes.step(None, None)
                self.assertEqual(error.exception.status_code, 503)
                self.assertEqual(await asyncio.to_thread(str, 42), "42")
            finally:
                release.set()
            self.assertEqual(await queued, "sample")
            self.assertEqual(await routes.step(None, None), "sample")
