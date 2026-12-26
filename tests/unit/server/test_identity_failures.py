"""Access checks at request, session and identity boundaries."""

import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from fastapi import HTTPException, Request, Response

from server import auth, identity
from server.core import audit, factors, middleware, scope
from server.core.controls import controls


class RequestTests(unittest.IsolatedAsyncioTestCase):
    async def test_invalid_workspace_and_content_type(self):
        with self.assertRaises(HTTPException) as error:
            await auth.workspace_path(0)
        self.assertEqual(error.exception.status_code, 404)
        for raw in ["bad", "1234567890"]:
            with self.assertRaises(HTTPException) as error:
                member = auth.member(SimpleNamespace(path_params={"workspace_id": raw}))
                await member.__anext__()
            self.assertEqual(error.exception.status_code, 404)
        request = Request(
            dict(
                type="http",
                method="POST",
                path="/api/login",
                headers=[(b"x-relaydesk", b"1")],
            )
        )
        handler = AsyncMock()
        self.assertEqual((await middleware.safety(request, handler)).status_code, 415)
        handler.assert_not_awaited()

    async def test_unmatched_and_static_paths(self):
        request = Request(
            dict(
                type="http",
                path="/static/sample",
                headers=[],
                route=object(),
                app=SimpleNamespace(routes=[]),
            )
        )
        self.assertEqual(middleware.audit_target(request), "unknown")
        handler = AsyncMock(return_value=Response())
        self.assertIs(await middleware.trace(request, handler), handler.return_value)
        self.assertNotIn("X-Request-ID", handler.return_value.headers)


class IdentityFailures(unittest.TestCase):
    def setUp(self):
        self.user = dict(id=5, username="backup", sso=False)
        self.admin = dict(id=1, username="admin")
        db = patch.object(auth.pool, "connection")
        self.c = db.start().return_value.__enter__.return_value
        self.addCleanup(db.stop)
        emergency = patch.object(controls, "emergency_admins", ["backup"])
        emergency.start()
        self.addCleanup(emergency.stop)
        marker = scope.current.set(scope.Scope("fixture", None))
        self.addCleanup(scope.current.reset, marker)

    def test_scope_refuses_changed_permissions_between_transactions(self):
        session = scope.Scope("fixture", 3)
        self.c.execute.return_value.fetchone.side_effect = [
            dict(self.user, org_admin=False),
            dict(permissions=["run", "content"]),
            dict(self.user, org_admin=False),
            dict(permissions=[]),
        ]
        session.apply(self.c)
        with self.assertRaises(HTTPException) as error:
            session.apply(self.c)
        self.assertEqual(error.exception.status_code, 403)
        self.assertEqual(session.user["role"], "operator")

    def test_audit_failure_does_not_duplicate_request_diagnostic(self):
        self.c.execute.side_effect = OSError()
        with patch.object(audit, "event") as event:
            with self.assertRaises(OSError):
                audit.audit(self.c, "anonymous", "request.denied", "sample")
            event.assert_not_called()

    def test_sso_only_and_self_reset_rejections_precede_any_write(self):
        with self.assertRaises(HTTPException):
            identity.factor(identity.Factor(action="begin"), dict(self.user, sso=True))
        with self.assertRaises(HTTPException):
            identity.issue_reset(5, self.user)
        with patch.object(controls, "sso_only", True), self.assertRaises(HTTPException):
            identity.redeem(Mock())
        self.c.execute.assert_not_called()

    def test_throttled_login_and_failed_emergency_login(self):
        data = auth.Login(username="backup", password="sample")
        with (
            patch.object(
                auth, "one", side_effect=[dict(attempts=11), dict(attempts=1)]
            ),
            patch.object(auth, "check", return_value=False) as check,
            patch.object(auth, "audit") as log,
        ):
            self.c.execute.return_value.fetchone.return_value = None
            for status in (429, 401):
                with self.assertRaises(HTTPException) as error:
                    auth.login(data, Response())
                self.assertEqual(error.exception.status_code, status)
            check.assert_called_once()
            log.assert_any_call(self.c, "anonymous", "emergency.failed", "backup")

    def test_emergency_account_changes_are_audited(self):
        request = SimpleNamespace(cookies={auth.COOKIE: "fixture"})
        data = auth.Change(current="old", password="example-only-password")
        with (
            patch.object(auth, "one", return_value=dict(password_hash="hashed")),
            patch.object(auth, "check", side_effect=[False, True]),
            patch.object(auth, "audit") as log,
        ):
            with self.assertRaises(HTTPException) as error:
                auth.change(data, request, self.user)
            self.assertEqual(error.exception.status_code, 403)
            self.c.execute.assert_not_called()
            auth.change(data, request, self.user)
            log.assert_any_call(self.c, "backup", "emergency.changed", 5)
        with (
            patch.object(identity, "one", side_effect=[dict(id=5), self.user]),
            patch.object(identity, "audit") as log,
        ):
            identity.issue_reset(5, self.admin)
            log.assert_any_call(self.c, "admin", "emergency.changed", 5)

    def test_no_implicit_membership_and_admin_edit(self):
        new = auth.NewUser(
            username="backup",
            password="example-only-password",
            role="admin",
            default_access=False,
        )
        with (
            patch.object(
                auth,
                "one",
                side_effect=[
                    self.user,
                    dict(role="admin", directory_blocked=False),
                    self.user,
                ],
            ),
            patch.object(auth, "audit") as log,
            patch("server.workspaces.service.protect_admins") as protect,
            patch("server.workspaces.service.reconcile"),
        ):
            auth.create(new, self.admin)
            self.c.execute.assert_not_called()
            auth.edit(5, auth.EditUser(role="admin", enabled=False), self.admin)
            protect.assert_called_once_with(self.c)
            log.assert_any_call(self.c, "admin", "emergency.changed", "backup")

    def test_sso_admin_manages_policy_without_local_credentials(self):
        admin = dict(self.admin, sso=True, org_admin=True)
        change = identity.FactorSettings(enabled=False, revision=2)
        with (
            patch.object(identity, "factor_user") as account,
            patch.object(identity, "one", return_value=dict(enabled=False, revision=3)),
            patch.object(identity, "audit") as log,
        ):
            with self.assertRaises(HTTPException) as error:
                auth.organization(dict(admin, org_admin=False))
            self.assertEqual(error.exception.status_code, 403)
            self.c.execute.return_value.rowcount = 0
            result = identity.update_factor_settings(change, auth.organization(admin))
            account.assert_not_called()
            self.assertEqual(result, dict(enabled=False, revision=3, sign_in_required=False))
            log.assert_called_once_with(
                self.c, "admin", "mfa.settings_updated", "organization",
                enabled=False, revision=3, sessions_revoked=0, setups_cancelled=0,
            )

    def test_factor_rate_limit_failed_code_and_successful_disable(self):
        row = dict(password_hash="hash", totp=b"fixture", available=True)
        data = identity.Factor(action="disable")
        with (
            patch.object(
                identity,
                "one",
                side_effect=[
                    dict(attempts=11),
                    dict(attempts=1),
                    row,
                    dict(attempts=2),
                    row,
                ],
            ),
            patch.object(identity, "check", return_value=True),
            patch.object(identity, "consume", side_effect=[False, True]),
            patch.object(identity, "audit") as log,
        ):
            for status in (429, 403):
                with self.assertRaises(HTTPException) as error:
                    identity.factor(data, self.user)
                self.assertEqual(error.exception.status_code, status)
            self.assertEqual(identity.factor(data, self.user), {})
            log.assert_any_call(self.c, "backup", "emergency.changed", 5)

    def test_rejected_totp_is_not_a_counter(self):
        with (
            patch.object(factors, "cipher") as cipher,
            patch.object(factors.pyotp, "TOTP") as otp,
        ):
            cipher.return_value.decrypt.return_value = b"fixture"
            otp.return_value.verify_and_get_timecode.side_effect = (
                factors.pyotp.exceptions.OTPVerificationError("invalid")
            )
            self.assertIsNone(factors.counter(b"fixture", "123456"))
