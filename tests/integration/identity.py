"""Identity lifecycle on isolated PostgreSQL with synthetic local and OIDC accounts."""

import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import pyotp
from fastapi.testclient import TestClient

from server.core.controls import controls
from server.core.database import pool
from server.main import app
from server.operations import metrics


class Identity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not os.environ.get("TEST_PROJECT", "").startswith("relaydesk-test-"):
            raise RuntimeError("Only run against a disposable test project")
        pool.open(wait=True)
        cls.addClassCleanup(pool.close)

    def client(self):
        client = TestClient(app, headers={"X-Relaydesk": "1"})
        self.addCleanup(client.close)
        return client

    def setUp(self):
        self.admin = self.client()
        self.password = os.environ["BOOTSTRAP_PASSWORD"]
        self.admin.post(
            "/api/login", json=dict(username="admin", password=self.password)
        ).raise_for_status()
        self.url = "/api/identity/"
        self.creds = dict(username=self._testMethodName, password=self.password)
        self.uid = self.admin.post(
            "/api/users", json=dict(**self.creds, role="operator")
        ).json()["id"]
        self.user = self.client()
        self.user.post("/api/login", json=self.creds).raise_for_status()

    def test_expired_identity_challenges_are_audited_once(self):
        from server.maintenance import cleanup

        with pool.connection() as c:
            c.execute("UPDATE sessions SET enroll_until=now() WHERE user_id=%s", (self.uid,))
            c.execute("UPDATE users SET reset_until=now() WHERE id=%s", (self.uid,))
        cleanup()
        cleanup()
        with pool.connection() as c:
            rows = c.execute(
                """SELECT action,details FROM audit WHERE target=%s
                   AND action IN ('mfa.enrollment_expired','password.reset_expired') ORDER BY action""",
                (str(self.uid),),
            ).fetchall()
        self.assertEqual(rows, [
            {"action": "mfa.enrollment_expired", "details": {}},
            {"action": "password.reset_expired", "details": {}},
        ])

    def test_authenticator(self):
        mfa = self.url + "mfa"
        self.assertEqual(
            self.user.post(
                mfa, json=dict(action="begin", password="invalid")
            ).status_code,
            403,
        )
        other = self.client()
        other.post("/api/login", json=self.creds).raise_for_status()
        key = self.user.post(
            mfa, json=dict(action="begin", password=self.password)
        ).json()["seed"]
        otp = pyotp.TOTP(key).now()
        self.assertEqual(
            other.post(mfa, json=dict(action="confirm", code=otp)).status_code, 409
        )
        self.assertEqual(
            self.user.post(
                mfa, json=dict(action="confirm", code="invalid")
            ).status_code,
            403,
        )
        codes = self.user.post(mfa, json=dict(action="confirm", code=otp)).json()[
            "codes"
        ]
        self.assertEqual(len(codes), 8)
        self.assertEqual(other.get("/api/me").status_code, 401)
        denied = other.post("/api/login", json=dict(self.creds, password="wrong"))
        self.assertEqual(denied.status_code, 401)
        self.assertNotIn("X-Relaydesk-MFA", denied.headers)
        challenge = other.post("/api/login", json=self.creds)
        self.assertEqual(challenge.status_code, 401)
        self.assertEqual(challenge.headers["X-Relaydesk-MFA"], "required")
        self.assertNotIn("set-cookie", challenge.headers)
        self.assertEqual(other.get("/api/me").status_code, 401)
        for code in ("invalid", otp):
            self.assertEqual(
                other.post(
                    "/api/login", json=dict(**self.creds, code=code)
                ).status_code,
                401,
            )
        clients = [self.client(), self.client()]

        def use_code(client):
            return client.post(
                "/api/login", json=dict(**self.creds, code=codes[0])
            ).status_code

        with ThreadPoolExecutor(2) as executor:
            self.assertEqual(sorted(executor.map(use_code, clients)), [200, 401])
        self.assertEqual(self.user.get(mfa).json(), {"enabled": True, "remaining": 7, "available": True})
        with pool.connection() as c:
            stored = c.execute(
                "SELECT totp,recovery_codes FROM users WHERE id=%s", (self.uid,)
            ).fetchone()
            self.assertNotIn(key.encode(), stored["totp"])
            self.assertNotIn(codes[1], stored["recovery_codes"])
        reset = self.admin.post(self.url + "reset/" + str(self.uid), json={}).json()[
            "token"
        ]
        changed = dict(self.creds, password="changed-test-only-password")
        self.user.post(
            self.url + "reset", json=dict(token=reset, password=changed["password"])
        ).raise_for_status()
        self.assertEqual(self.user.post("/api/login", json=changed).status_code, 401)
        self.user.post(
            "/api/login", json=dict(**changed, code=codes[1])
        ).raise_for_status()
        self.user.post(
            mfa,
            json=dict(action="disable", password=changed["password"], code=codes[2]),
        ).raise_for_status()
        self.assertFalse(self.user.get(mfa).json()["enabled"])

    def test_organization_mfa_pause_and_resume(self):
        mfa = self.url + "mfa"
        settings = mfa + "/settings"
        state = "/api/workspaces/1/state"
        policy = self.user.get(state).json()["mfa_policy"]
        self.assertTrue(policy["enabled"])
        pause = dict(enabled=False, revision=policy["revision"], password=self.password)
        self.assertEqual(self.user.put(settings, json=pause).status_code, 403)
        self.assertEqual(self.admin.put(settings, json=dict(pause, enabled="false")).status_code, 422)

        # A local administrator with a factor must verify it before pausing.
        self.admin.patch(f"/api/users/{self.uid}", json=dict(role="admin", enabled=True)).raise_for_status()
        self.user.post("/api/login", json=self.creds).raise_for_status()
        begin = dict(action="begin", password=self.password)
        key = self.user.post(mfa, json=begin).json()["seed"]
        codes = self.user.post(mfa, json=dict(action="confirm", code=pyotp.TOTP(key).now())).json()["codes"]
        self.assertEqual(self.user.put(settings, json=pause).status_code, 403)
        self.assertEqual(self.admin.put(settings, json=dict(pause, password="invalid")).status_code, 403)
        self.admin.post(mfa, json=begin).raise_for_status()
        verified = dict(pause, code=codes[0])
        # Even a consumed recovery code and a cancelled setup roll back if audit fails.
        with patch("server.identity.audit", side_effect=RuntimeError("test-only")):
            self.assertEqual(self.user.put(settings, json=verified).status_code, 500)
        self.assertEqual(self.user.get(state).json()["mfa_policy"], policy)
        paused = self.user.put(settings, json=verified)
        paused.raise_for_status()
        self.assertFalse(paused.json()["sign_in_required"])
        self.assertEqual(self.admin.put(settings, json=pause).status_code, 409)
        snapshot = self.user.get(state).json()
        self.assertTrue(snapshot["mfa_enrolled"])
        self.assertFalse(snapshot["mfa_policy"]["enabled"])
        for action in (begin, dict(action="confirm", code="123456"),
                       dict(action="disable", password=self.password, code=codes[1])):
            self.assertEqual(self.user.post(mfa, json=action).status_code, 403)
        with patch.object(controls, "emergency_admins", [self.creds["username"]]):
            with pool.connection() as c:
                self.assertEqual(metrics(c)["emergency_unavailable"], 1)

        during = self.client()
        during.post("/api/login", json=self.creds).raise_for_status()
        another = self.client()
        another.post("/api/login", json=dict(self.creds, code=codes[1])).raise_for_status()
        self.assertEqual(during.get(mfa).json(), dict(enabled=True, available=False, remaining=7))
        resume = dict(enabled=True, revision=paused.json()["revision"], password=self.password)
        resumed = during.put(settings, json=resume)
        resumed.raise_for_status()
        self.assertTrue(resumed.json()["sign_in_required"])
        for client in (during, another):
            self.assertEqual(client.get("/api/me").status_code, 401)
        self.user.get("/api/me").raise_for_status()
        self.assertEqual(self.admin.post(mfa, json=dict(action="confirm", code="123456")).status_code, 409)
        self.assertEqual(during.post("/api/login", json=self.creds).headers["X-Relaydesk-MFA"], "required")
        during.post("/api/login", json=dict(self.creds, code=codes[1])).raise_for_status()
        self.assertFalse(self.admin.get(state).json()["mfa_enrolled"])
        with pool.connection() as c:
            changes = c.execute(
                """SELECT actor,target,details FROM audit WHERE action='mfa.settings_updated'
                   AND request_id=ANY(%s) ORDER BY id""",
                ([r.headers["X-Request-ID"] for r in (paused, resumed)],),
            ).fetchall()
        self.assertEqual(changes, [
            dict(actor=self.creds["username"], target="organization", details=dict(
                enabled=False, revision=policy["revision"] + 1, setups_cancelled=1, sessions_revoked=0)),
            dict(actor=self.creds["username"], target="organization", details=dict(
                enabled=True, revision=policy["revision"] + 2, setups_cancelled=0, sessions_revoked=2)),
        ])

    def test_session_and_reset(self):
        sessions = self.url + "sessions"
        self.assertEqual(self.user.get(sessions + "?all_users=true").status_code, 403)
        rows = self.admin.get(sessions + "?all_users=true").json()["sessions"]
        admin = next(r for r in rows if r["current"])
        self.assertNotIn("digest", admin)
        self.assertEqual(
            self.user.request(
                "DELETE", sessions + "/" + str(admin["id"]), json={}
            ).status_code,
            404,
        )
        own = self.user.get(sessions).json()["sessions"][0]
        self.admin.request(
            "DELETE", sessions + "/" + str(own["id"]), json={}
        ).raise_for_status()
        self.assertEqual(self.user.get("/api/me").status_code, 401)
        self.user.post("/api/login", json=self.creds).raise_for_status()
        self.user.post(self.url + "activity", json={}).raise_for_status()
        with pool.connection() as c:
            c.execute(
                "UPDATE sessions SET last_active=now()-interval '31 minutes' WHERE user_id=%s",
                (self.uid,),
            )
        self.assertEqual(self.user.get("/api/state").status_code, 401)
        self.assertEqual(
            self.user.post(self.url + "activity", json={}).status_code, 401
        )
        self.user.post("/api/login", json=self.creds).raise_for_status()
        url = self.url + "reset/" + str(self.uid)
        self.assertEqual(self.user.post(url, json={}).status_code, 403)
        first = self.admin.post(url, json={}).json()["token"]
        self.assertEqual(self.user.get("/api/me").status_code, 401)
        with pool.connection() as c:
            c.execute(
                "UPDATE users SET reset_until=now()-interval '1 minute' WHERE id=%s",
                (self.uid,),
            )
        self.assertEqual(self.user.post("/api/login", json=self.creds).status_code, 401)
        self.assertEqual(
            self.user.post(
                self.url + "reset", json=dict(token=first, password=self.password)
            ).status_code,
            400,
        )
        second = self.admin.post(url, json={}).json()["token"]
        password = "a-different-sample-password"
        for code, status in [(first, 400), (second, 200), (second, 400)]:
            self.assertEqual(
                self.user.post(
                    self.url + "reset", json=dict(token=code, password=password)
                ).status_code,
                status,
            )
        self.assertEqual(self.user.post("/api/login", json=self.creds).status_code, 401)
        self.user.post(
            "/api/login", json=dict(self.creds, password=password)
        ).raise_for_status()

    def test_directory(self):
        url = self.url + "directory"
        issuer = "https://issuer.example"
        key = "sample-directory-token-for-tests-only"
        data = dict(issuer=issuer, subject="external-id", version=1, active=True)
        with patch.dict(
            os.environ,
            RELAYDESK_DIRECTORY_TOKEN=key,
            SSO_ISSUER=issuer,
            SSO_CLIENT_ID="client",
            SSO_CLIENT_SECRET="fixture",
            SSO_REDIRECT_URI="http://localhost:8787/api/sso/callback",
        ):
            self.assertEqual(self.admin.put(url, json=data).status_code, 401)

            def send(**change):
                return self.user.put(
                    url,
                    headers={"Authorization": "Bearer " + key},
                    json=dict(data, **change),
                )

            self.assertEqual(send(issuer="https://other.example").status_code, 403)
            self.assertEqual(send().json()["result"], "provisioned")
            self.assertEqual(send().json()["result"], "duplicate")
            with pool.connection() as c:
                person = c.execute(
                    "SELECT id,username FROM users WHERE sso_issuer=%s AND sso_subject=%s",
                    (issuer, data["subject"]),
                ).fetchone()
                uid = person["id"]
                c.execute(
                    "INSERT INTO sessions(digest,user_id,expires) SELECT 'fixture-'||i,%s,now()+interval '1 hour' FROM generate_series(1,2) i",
                    (uid,),
                )
                c.execute(
                    "INSERT INTO workspace_memberships(workspace_id,user_id,role) VALUES(1,%s,'admin')",
                    (uid,),
                )
                wid = c.execute(
                    "INSERT INTO workspaces(name) VALUES('Directory test') RETURNING id"
                ).fetchone()["id"]
                c.execute(
                    "INSERT INTO workspace_memberships(workspace_id,user_id,role) VALUES(%s,%s,'admin')",
                    (wid, uid),
                )
                c.execute(
                    "INSERT INTO identity_group_memberships VALUES(%s,%s,'tenant',gen_random_uuid(),now()+interval '10 minutes')",
                    (uid, issuer),
                )
                c.execute(
                    """INSERT INTO service_accounts(workspace_id,name,workflow_id,owner_id,digest,expires_at)
                       SELECT 1,'Directory test',min(id),%s,'directory-service-test',now()+interval '1 hour'
                       FROM workflows WHERE workspace_id=1""",
                    (uid,),
                )
                for status in ("queued", "awaiting_approval", "running"):
                    c.execute(
                        """INSERT INTO runs(workflow_id,source,input,actor,status)
                      SELECT min(id),'manual','test',%s,%s FROM workflows WHERE workspace_id=1""",
                        (person["username"], status),
                    )
            # The sole permanent administrator cannot leave until another takes over.
            self.assertEqual(send(version=2, active=False).status_code, 409)
            with pool.connection() as c:
                self.assertEqual(
                    c.execute(
                        "SELECT count(*) AS n FROM sessions WHERE user_id=%s", (uid,)
                    ).fetchone()["n"],
                    2,
                )
                c.execute(
                    """INSERT INTO workspace_memberships(workspace_id,user_id,role)
                            SELECT %s,id,'admin' FROM users WHERE username='admin'""",
                    (wid,),
                )
            self.assertEqual(
                send(version=2, active=False).json()["result"], "offboarded"
            )
            self.assertEqual(send().status_code, 409)
            self.assertEqual(
                send(version=2, active=False).json()["result"], "duplicate"
            )
            with pool.connection() as c:
                self.assertIsNone(
                    c.execute(
                        "SELECT FROM sessions WHERE user_id=%s", (uid,)
                    ).fetchone()
                )
                self.assertIsNone(
                    c.execute(
                        "SELECT FROM identity_group_memberships WHERE user_id=%s",
                        (uid,),
                    ).fetchone()
                )
                self.assertIsNone(
                    c.execute(
                        "SELECT FROM workspace_access WHERE user_id=%s", (uid,)
                    ).fetchone()
                )
                self.assertIsNone(
                    c.execute(
                        "SELECT digest FROM service_accounts WHERE owner_id=%s", (uid,)
                    ).fetchone()["digest"]
                )
                self.assertCountEqual(
                    [
                        r["status"]
                        for r in c.execute(
                            "SELECT status FROM runs WHERE actor=%s",
                            (person["username"],),
                        )
                    ],
                    ["cancelled", "cancelled", "uncertain"],
                )
            self.assertEqual(
                self.admin.patch(
                    "/api/users/" + str(uid), json=dict(enabled=True, role="viewer")
                ).status_code,
                409,
            )
            self.assertEqual(send(version=3).status_code, 200)
            self.admin.patch(
                "/api/users/" + str(uid), json=dict(enabled=True, role="viewer")
            ).raise_for_status()

    def test_reviews_and_monitoring(self):
        path = self.url + "reviews"
        self.assertEqual(self.user.get(path).status_code, 403)
        grants = self.admin.get(path).json()["grants"]
        own = next(r for r in grants if r["principal"] == "admin")
        self.assertEqual(
            self.admin.post(path + "/" + own["grant_key"], json={}).status_code, 403
        )
        grant = next(r for r in grants if r["principal"] == self.creds["username"])
        url = path + "/" + grant["grant_key"]
        self.admin.post(url, json={}).raise_for_status()
        self.assertFalse(
            next(
                r
                for r in self.admin.get(path).json()["grants"]
                if r["grant_key"] == grant["grant_key"]
            )["due"]
        )
        self.admin.patch(
            "/api/users/" + str(self.uid), json=dict(role="viewer", enabled=True)
        ).raise_for_status()
        self.assertEqual(self.admin.post(url, json={}).status_code, 409)
        with patch.object(controls, "emergency_admins", ["admin"]):
            self.client().post(
                "/api/login", json=dict(username="admin", password=self.password)
            ).raise_for_status()
            with pool.connection() as c:
                values = metrics(c)
                self.assertGreater(values["emergency_login_15m"], 0)
                self.assertEqual(values["emergency_unavailable"], 1)
