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

    async def test_body_limit_is_cumulative_and_preserves_exact_bytes(self):
        from fastapi import Response

        for size, status in [(65536, 200), (65537, 413)]:
            receive = AsyncMock(side_effect=[
                dict(type="http.request", body=b"a"*65535, more_body=True),
                dict(type="http.request", body=b"b"*(size-65535)),
            ])
            request = Request({
                "type": "http", "path": "/api/workflows", "method": "POST",
                "headers": [(b"x-relaydesk", b"1"), (b"content-type", b"application/json")],
            }, receive)
            handler = AsyncMock(return_value=Response())
            response = await middleware.safety(request, handler)
            self.assertEqual(response.status_code, status)
            if status == 413:
                handler.assert_not_awaited()
            else:
                handler.assert_awaited_once_with(request)
                self.assertEqual(await request.body(), b"a"*65535 + b"b")
                self.assertEqual(request.state.raw, await request.body())
                self.assertEqual(response.headers["Cache-Control"], "no-store")

    async def test_unavailable_database_and_incomplete_sso_stop_startup(self):
        with (
            patch.object(main, "start"),
            patch.object(main, "event") as record,
            patch.object(main, "pool") as pool,
            patch.object(main.controls, "sso_only", True),
            patch.object(main.auth, "SECURE", False),
        ):
            pool.open.side_effect = OperationalError("private")
            with self.assertRaisesRegex(RuntimeError, "^Database unavailable$"):
                async with main.lifespan(main.app):
                    self.fail("Startup should have failed")
            self.assertEqual(record.call_args.args, ("DB_UNAVAILABLE", "FATAL"))
            pool.connection.assert_not_called()
            pool.open.side_effect = None
            with self.assertRaisesRegex(RuntimeError, "SSO-only"):
                async with main.lifespan(main.app):
                    self.fail("Startup should have failed")
            pool.close.assert_called_once()

    async def test_periodic_task_retries_and_marks_only_success(self):
        import asyncio

        def cleanup():
            pass

        with (
            patch.object(main.asyncio, "to_thread", side_effect=[OSError(), None]),
            patch.object(main.asyncio, "sleep", side_effect=[None, asyncio.CancelledError()]),
            patch.object(main, "event") as record,
            patch.object(main, "Path") as path,
            self.assertRaises(asyncio.CancelledError),
        ):
            await main.periodic(cleanup, 5)
        record.assert_called_once()
        self.assertEqual(record.call_args.args, ("BACKGROUND_FAILED", "ERROR"))
        path.assert_called_once_with("/tmp/relaydesk-cleanup")
        path.return_value.touch.assert_called_once()
