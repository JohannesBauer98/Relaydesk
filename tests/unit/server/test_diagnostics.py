import unittest
from unittest.mock import AsyncMock, patch

from fastapi import Request
from psycopg import OperationalError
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
