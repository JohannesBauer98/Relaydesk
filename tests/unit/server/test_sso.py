"""Offline issuer fixtures. No credentials, real tenants or network access."""

import base64
import hashlib
import os
import time
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI
from fastapi.testclient import TestClient

from server.integrations import sso

TENANT = "12345678-9abc-4def-8123-456789abcdef"
ISSUER = "https://login.microsoftonline.com/" + TENANT + "/v2.0"
CONFIG = {
    "SSO_ISSUER": ISSUER,
    "SSO_CLIENT_ID": "client",
    "SSO_CLIENT_SECRET": "example-only",
    "SSO_REDIRECT_URI": "http://localhost:8787/api/sso/callback",
}
METADATA = {
    "issuer": ISSUER,
    "authorization_endpoint": "https://idp.example/authorize",
    "token_endpoint": "https://idp.example/token",
    "token_endpoint_auth_methods_supported": ["client_secret_post"],
    "jwks_uri": "https://idp.example/keys",
}


def response(data):
    return httpx.Response(
        200, json=data, request=httpx.Request("GET", "https://idp.example")
    )


class TestSSO(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        cls.jwk = jwt.algorithms.RSAAlgorithm.to_jwk(cls.key.public_key(), as_dict=True)
        cls.jwk.update(
            {
                "kid": "kid1",
                "issuer": "https://login.microsoftonline.com/{tenantid}/v2.0",
            }
        )

    def setUp(self):
        env = patch.dict(os.environ, CONFIG, clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.cfg = sso.settings()
        provider = patch.object(sso, "current_provider", return_value=(self.cfg, 0, "Test"))
        provider.start()
        self.addCleanup(provider.stop)
        now = int(time.time())
        self.claims = {
            "iss": ISSUER,
            "aud": "client",
            "sub": "session-subject",
            "tid": TENANT,
            "exp": now + 120,
            "iat": now,
            "nonce": "idp-nonce",
            "roles": ["Relaydesk.User"],
        }

    def signed(self, **overrides):
        return jwt.encode(
            {**self.claims, **overrides},
            self.key,
            algorithm="RS256",
            headers={"kid": "kid1"},
        )

    def test_configuration(self):
        self.assertTrue(sso.enabled())
        self.assertNotIn(CONFIG["SSO_CLIENT_SECRET"], str(sso.config()))
        for name, value in [
            ("SSO_ISSUER", ""),
            ("SSO_ISSUER", ISSUER.replace(TENANT, "common")),
            ("SSO_ISSUER", "http://issuer.example"),
            ("SSO_CLIENT_SECRET", ""),
            ("SSO_REDIRECT_URI", "http://example.org/api/sso/callback"),
            ("SSO_REDIRECT_URI", "http://localhost:8787/wrong"),
        ]:
            with (
                self.subTest(name=name, value=value),
                patch.dict(os.environ, {name: value}),
            ):
                self.assertFalse(sso.enabled())

    def test_verified_claims(self):
        self.assertEqual(
            sso._validate(self.cfg, self.signed(), [self.jwk], "idp-nonce"), self.claims
        )
        for change in (
            {"aud": "other"},
            {"iss": "https://other.example"},
            {"exp": 0},
            {"azp": "other"},
            {"tid": "another-tenant"},
            {"sub": ""},
            {"nonce": "other"},
            {"roles": []},
            {"roles": "Relaydesk.User2"},
            {"roles": ["Admin"]},
        ):
            with (
                self.subTest(change=change),
                self.assertRaises((jwt.PyJWTError, ValueError)),
            ):
                sso._validate(self.cfg, self.signed(**change), [self.jwk], "idp-nonce")
        for key in (
            {"kid": "kid2"},
            {"issuer": "https://other.example"},
            {"use": "enc"},
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                sso._validate(
                    self.cfg, self.signed(), [{**self.jwk, **key}], "idp-nonce"
                )

    def test_custom_issuer_with_required_group(self):
        with patch.dict(
            os.environ,
            {
                "SSO_ISSUER": "https://idp.example",
                "SSO_REQUIRED_CLAIM": "groups",
                "SSO_REQUIRED_VALUE": "WorkflowUsers",
            },
        ):
            cfg = sso.settings()
            self.assertIsNone(cfg.tenant)
            valid = self.signed(iss=cfg.issuer, groups=["WorkflowUsers"])
            self.assertEqual(
                sso._validate(cfg, valid, [self.jwk], "idp-nonce")["sub"],
                self.claims["sub"],
            )

    @patch.object(sso.httpx, "get")
    def test_discovery_checks_issuer_and_transport(self, get):
        for change in (
            {"issuer": "wrong"},
            {"token_endpoint": "http://idp.example/token"},
        ):
            get.return_value = response({**METADATA, **change})
            with self.assertRaises(ValueError):
                sso._discover(self.cfg)

    @patch.object(sso, "pool")
    @patch.object(sso.httpx, "post")
    @patch.object(sso.httpx, "get")
    def test_oidc_flow(self, get, post, pool):
        app = FastAPI()
        app.include_router(sso.router, prefix="/api")
        client = TestClient(
            app, base_url="https://localhost:8787", follow_redirects=False
        )
        db = pool.connection.return_value.__enter__.return_value
        get.side_effect = [
            response(METADATA),
            response(METADATA),
            response({"keys": [self.jwk]}),
        ]
        db.execute.return_value.fetchone.return_value = {"revision": 0}
        start = client.get("/api/sso/start")
        self.assertEqual(start.status_code, 303)
        params = parse_qs(urlsplit(start.headers["location"]).query)
        state_digest, browser_digest, issuer, nonce, verifier = (
            db.execute.call_args.args[1]
        )
        self.assertEqual(issuer, ISSUER)
        self.assertEqual(sso.digest(params["state"][0]), state_digest)
        self.assertEqual(sso.digest(client.cookies[sso.FLOW_COOKIE]), browser_digest)
        self.assertEqual(params["nonce"], [nonce])
        self.assertNotIn(verifier, start.headers["location"])
        expected = (
            base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
            .decode()
            .rstrip("=")
        )
        self.assertEqual(params["code_challenge"], [expected])
        self.assertEqual(params["code_challenge_method"], ["S256"])
        post.return_value = response({"id_token": self.signed(nonce=nonce)})
        db.execute.return_value.fetchone.side_effect = [
            {"nonce": nonce, "verifier": verifier},
            {"revision": 0},
            {"id": 5},
            {"username": "oidc-user", "id": 5, "enabled": True},
        ]
        callback = client.get(
            sso.CALLBACK, params={"state": params["state"][0], "code": "test-code"}
        )
        self.assertEqual(callback.status_code, 303)
        self.assertEqual(callback.headers["location"], "/")
        self.assertEqual(post.call_args.kwargs["data"]["code_verifier"], verifier)
        self.assertNotIn(sso.FLOW_COOKIE, client.cookies)
        self.assertIn("HttpOnly", callback.headers["set-cookie"])
        self.assertNotIn(CONFIG["SSO_CLIENT_SECRET"], str(callback.headers))

    @patch.object(sso, "pool")
    @patch.object(sso, "_discover")
    def test_bad_state_never_redeems(self, discover, pool):
        app = FastAPI()
        app.include_router(sso.router, prefix="/api")
        client = TestClient(app, follow_redirects=False)
        client.cookies.set(sso.FLOW_COOKIE, "browser-secret")
        db = pool.connection.return_value.__enter__.return_value
        db.execute.return_value.fetchone.return_value = None
        resp = client.get(
            sso.CALLBACK, params={"state": "unexpected", "code": "example"}
        )
        self.assertEqual(resp.headers["location"], "/?sso_error=1")
        discover.assert_not_called()

    @patch.object(sso, "pool")
    @patch.object(sso, "issue_session")
    def test_disabled_identity_stays_disabled(self, session, pool):
        db = pool.connection.return_value.__enter__.return_value
        db.execute.return_value.fetchone.side_effect = [
            None,
            {"id": 7, "username": "blocked", "enabled": False},
        ]
        self.assertEqual(sso._sign_in(self.claims).headers["location"], "/?sso_error=1")
        session.assert_not_called()

    @patch.object(sso.httpx, "post")
    @patch.object(sso.httpx, "get")
    def test_secret_basic_and_unsupported_client_authentication(self, get, post):
        flow = dict(verifier="fixture", nonce=self.claims["nonce"])
        metadata = dict(METADATA, token_endpoint_auth_methods_supported=["private_key_jwt"])
        with self.assertRaisesRegex(ValueError, "Unsupported client authentication"):
            sso._redeem(self.cfg, metadata, "code", flow)
        post.assert_not_called()
        get.assert_not_called()
        metadata.pop("token_endpoint_auth_methods_supported")
        post.return_value = response(dict(id_token=self.signed()))
        get.return_value = response(dict(keys=[self.jwk]))
        result = sso._redeem(self.cfg, metadata, "code", flow)
        self.assertEqual(result["sub"], self.claims["sub"])
        self.assertEqual(post.call_args.kwargs["auth"], ("client", "example-only"))
        self.assertNotIn("client_secret", post.call_args.kwargs["data"])

    def test_incomplete_issuer_and_custom_provider(self):
        from fastapi import HTTPException

        self.assertIsNone(sso.parse(dict(CONFIG, SSO_ISSUER=ISSUER + "/extra")))
        invalid = sso.ProviderUpdate(
            mode="custom", revision=1, secret="fixture", label=""
        )
        with self.assertRaises(HTTPException) as error:
            sso.prepare_provider(invalid, dict(mode="environment"), {})
        self.assertEqual(error.exception.status_code, 422)
        with (
            patch.object(
                sso.jwt, "get_unverified_header", return_value=dict(alg="RS256")
            ),
            self.assertRaisesRegex(ValueError, "signing key"),
        ):
            sso._validate(self.cfg, "fixture", [], "nonce")

    def test_provider_change_requires_recovery_admin_and_unlocked_policy(self):
        from fastapi import HTTPException

        data = sso.ProviderUpdate(mode="disabled", revision=1)
        with (
            patch.object(sso.controls, "sso_only", True),
            self.assertRaises(HTTPException) as error,
        ):
            sso.save_provider(data)
        self.assertEqual(error.exception.status_code, 409)
        with (
            patch.object(sso.pool, "connection") as connection,
            patch.object(sso, "read_settings", return_value=(dict(revision=1), {})),
        ):
            c = connection.return_value.__enter__.return_value
            c.execute.return_value.fetchone.return_value = None
            with self.assertRaises(HTTPException) as error:
                sso.save_provider(data)
            self.assertEqual(error.exception.status_code, 409)
            c.execute.assert_called_once()

    @patch.object(sso, "audit")
    @patch.object(sso, "pool")
    @patch.object(sso, "_discover")
    def test_discovery_outage_and_changed_provider_fail_without_session(
        self, discover, pool, audit
    ):
        discover.side_effect = [ValueError(), METADATA]
        with (
            patch.object(sso, "one", return_value=dict(revision=1)),
            patch.object(sso, "issue_session") as issue,
        ):
            for response in [sso.start(), sso.start(), sso._sign_in(self.claims, 0)]:
                self.assertEqual(response.headers["location"], "/?sso_error=1")
            issue.assert_not_called()
            self.assertEqual(
                [c.args[3] for c in audit.call_args_list],
                ["discovery", "configuration changed"],
            )

    def test_callback_authorization_and_redemption_failures(self):
        from types import SimpleNamespace

        request = SimpleNamespace(
            query_params={"state": "fixture"}, cookies={sso.FLOW_COOKIE: "browser"}
        )
        with (
            patch.object(sso, "pool") as pool,
            patch.object(sso, "_discover", return_value=METADATA),
            patch.object(sso, "_redeem", side_effect=ValueError()) as redeem,
            patch.object(sso, "audit") as audit,
        ):
            pool.connection.return_value.__enter__.return_value.execute.return_value.fetchone.return_value = {
                "nonce": "n"
            }
            for reason in ("authorization", "identity or assignment"):
                self.assertEqual(
                    sso.callback(request).headers["location"], "/?sso_error=1"
                )
                self.assertEqual(audit.call_args.args[3], reason)
                request.query_params["code"] = "sample"
            redeem.assert_called_once()

    def test_invalid_group_ids_are_ignored(self):
        with (
            patch.object(sso, "pool") as pool,
            patch.object(
                sso, "one", return_value=dict(id=7, username="sample", enabled=True)
            ),
            patch.object(sso, "audit"),
            patch.object(sso, "issue_session") as session,
            patch("server.workspaces.service.reconcile"),
        ):
            c = pool.connection.return_value.__enter__.return_value
            c.execute.return_value.fetchone.return_value = None
            sso._sign_in(dict(self.claims, groups=["bad", TENANT]))
            inserted = [
                call
                for call in c.execute.call_args_list
                if "INSERT INTO identity_group_memberships" in call.args[0]
            ]
            self.assertEqual(len(inserted), 1)
            self.assertEqual(str(inserted[0].args[1][3]), TENANT)
            session.assert_called_once()
