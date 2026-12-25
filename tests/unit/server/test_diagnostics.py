import unittest
from unittest.mock import AsyncMock, patch

from fastapi import Request
from psycopg import OperationalError
from server import main
from server.core import middleware


class TraceTests(unittest.IsolatedAsyncioTestCase):
    async def test_database_failure_does_not_mask_original_or_leak_details(self):
        request = Request({"type": "http", "path": "/api/health", "headers": []})
        with (
            patch.object(middleware, "event") as record,
            patch.object(
                middleware,
                "log_failure",
                side_effect=OperationalError("private database"),
            ),
        ):
            response = await middleware.trace(
                request, AsyncMock(side_effect=OperationalError("private reason"))
            )
        self.assertEqual(response.status_code, 500)
        self.assertNotIn(b"private", response.body)
        self.assertEqual(
            [call.args[0] for call in record.call_args_list],
            ["DB_UNAVAILABLE", "REQUEST_FAILED", "AUDIT_FAILED"],
        )
        for call in record.call_args_list:
            self.assertEqual(
                call.kwargs["request_id"], response.headers["X-Request-ID"]
            )
        self.assertIsNone(middleware.request_id.get())

    async def test_failure_after_pool_open_is_logged_and_pool_closed(self):
        with (
            patch.object(main, "start"),
            patch.object(main, "pool") as pool,
            patch.object(main, "event") as record,
            patch.object(main.skill_files, "rebuild", side_effect=OSError("private")),
            patch.object(main, "audit"),
        ):
            with self.assertRaises(OSError):
                async with main.lifespan(main.app):
                    self.fail("Startup should have failed")
            pool.close.assert_called_once()
            self.assertEqual(record.call_args.args, ("STARTUP_FAILED", "FATAL"))
            self.assertEqual(record.call_args.kwargs["phase"], "start")
