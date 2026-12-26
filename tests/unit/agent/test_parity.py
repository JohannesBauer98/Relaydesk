"""Contract tests for the CLI and the helper used by all three desktop UIs."""

import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from importlib import import_module
from pathlib import Path, PurePosixPath
from unittest.mock import Mock, patch

from agent import bridge
from agent.__main__ import main
from agent.release import VERSION
from agent.profile import ACCOUNT, SERVICE, Profile
from agent.runtime.options import ExecutionMode
from relaydesk_client.errors import Unauthorized


class InterfaceParity(unittest.TestCase):
    url = "https://relaydesk.example.com"
    secret = "sample-private-token"

    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.vault = Mock()
        self.vault.get_password.return_value = None
        for context in (
            patch.object(Path, "home", return_value=Path(home.name)),
            patch.dict(os.environ, {}, clear=True),
            patch("os.geteuid", return_value=501, create=True),
            patch("agent.platforms.windows.standard_user", return_value=True),
            patch("agent.profile.vault", return_value=self.vault),
        ):
            context.start()
            self.addCleanup(context.stop)
        api = patch("relaydesk_client.api.Api.post")
        self.post = api.start()
        self.addCleanup(api.stop)

    def cli(self, *args, expected=0):
        output = io.StringIO()
        with (
            patch.object(sys, "argv", ["agent", *args]),
            redirect_stdout(output),
            redirect_stderr(output),
        ):
            try:
                code = main()
            except SystemExit as error:
                code = error.code
        self.assertNotIn(self.secret, output.getvalue())
        self.assertEqual(code, expected, output.getvalue())
        return output.getvalue()

    def helper(self, command, **data):
        events = []
        source = io.BytesIO(json.dumps(data).encode() + b"\n")
        code = bridge.main(
            [command], source, lambda status, **fields: events.append((status, fields))
        )
        self.assertEqual(code, 0)
        self.assertNotIn(self.secret, repr(events))
        return events[-1]

    @unittest.skipIf(os.name == "nt", "POSIX desktop entry fixture")
    @patch("sys.platform", "linux")
    def test_linux_package_grant_matches_preview_and_expires_on_removal(self):
        from agent.access import AccessGuard, allowed

        self.vault.get_password.return_value = json.dumps(
            dict(url=self.url, token=self.secret, mode="managed", revision="fixture")
        )
        self.addCleanup(os.umask, os.umask(0o077))
        root = Path.home().resolve()
        binary = root / "usr/lib/reader/reader"
        binary.parent.mkdir(parents=True)
        binary.write_bytes(b"\x7fELF")
        binary.chmod(0o755)
        entry = root / "usr/share/applications/reader.desktop"
        entry.parent.mkdir(parents=True)
        entry.write_text(
            "[Desktop Entry]\nType=Application\nName=Reader\nCategories=Viewer;\n"
            f'Exec="{binary}" %U\n'
        )
        path = str(binary)
        with patch.multiple(
            "agent.discovery", _LINUX_ROOT=root, _LINUX_UID=root.stat().st_uid
        ):
            preview = self.cli("--managed-apps", "--list-desktop-apps")
            self.assertIn(f"Reader = {path}", preview)
            self.assertEqual(
                self.helper("apps", revision="fixture")[1]["apps"],
                [dict(name="Reader", path=path, allowed=False, desktop_id="reader.desktop")],
            )
            self.cli("profile", "apps", "--allow", str(binary.parent), expected=1)
            self.cli("profile", "apps", "--allow", path)
            self.assertEqual(
                self.helper("apps", revision="fixture")[1]["apps"],
                [dict(name="Reader", path=path, allowed=True, desktop_id="reader.desktop")],
            )
            guard = AccessGuard(root / "stop", "fixture", [path])
            self.assertFalse(guard.exists())
            entry.write_text(entry.read_text().replace("Viewer;", "Utility;"))
            response = self.helper("apps", revision="fixture")[1]
            self.assertEqual(response["apps"], [])
            self.assertEqual(response["unavailable"], [
                dict(name="Reader", desktop_id="reader.desktop", reason="Unsupported app category")
            ])
            for args in [("profile", "apps"), ("--managed-apps", "--list-desktop-apps")]:
                result = self.cli(*args, expected=0 if args[0] == "profile" else 2)
                self.assertIn("[unavailable] Reader", result)
                self.assertNotIn(path, result)
            self.cli("profile", "apps", "--allow", path, expected=1)
            os.environ["RELAYDESK_AGENT_TOKEN"] = self.secret
            self.cli("--managed-apps", "--allow-app", path, "--once", expected=1)
            self.assertTrue(guard.exists())
            self.assertEqual(allowed("fixture"), set())
            entry.unlink()
            self.assertEqual(self.helper("apps", revision="fixture")[1]["apps"], [])
            self.assertTrue(guard.exists())
            self.assertEqual(allowed("fixture"), set())
            self.post.assert_not_called()

    @unittest.skipIf(os.name == "nt", "POSIX desktop entry fixture")
    @patch("sys.platform", "linux")
    def test_linux_utility_switch_is_scoped_to_one_executable(self):
        from agent.access import AccessGuard, allowed

        self.vault.get_password.return_value = json.dumps(
            dict(url=self.url, token=self.secret, mode="managed", revision="fixture")
        )
        self.addCleanup(os.umask, os.umask(0o077))
        root = Path.home().resolve()
        for program in ("xfce4-about", "galculator", "xfce4-appfinder"):
            binary = root / "usr/bin" / program
            binary.parent.mkdir(parents=True, exist_ok=True)
            binary.write_bytes(b"\x7fELF")
            binary.chmod(0o755)
            entry = root / f"usr/share/applications/{program}.desktop"
            entry.parent.mkdir(parents=True, exist_ok=True)
            entry.write_text(
                f"[Desktop Entry]\nType=Application\nName={program}\nCategories=Utility;\nExec={program}\n"
            )
        path = str(root / "usr/bin/xfce4-about")
        with patch.multiple("agent.discovery", _LINUX_ROOT=root, _LINUX_UID=root.stat().st_uid):
            preview = self.cli("--managed-apps", "--list-desktop-apps")
            self.assertIn(f"xfce4-about = {path}", preview)
            self.assertIn("Can run commands", preview)
            self.cli("profile", "apps", "--allow", str(root / "usr/bin/xfce4-appfinder"), expected=1)
            self.assertEqual(allowed("fixture"), set())
            self.helper("apps", revision="fixture", path=path, allow=True)
            self.assertEqual(allowed("fixture"), {path})
            guard = AccessGuard(root / "stop", "fixture", [path])
            self.assertFalse(guard.exists())
            (root / "usr/bin/xfce4-about").chmod(0o777)
            rows = self.helper("apps", revision="fixture")[1]["apps"]
            self.assertEqual([(row["name"], row["allowed"]) for row in rows], [("galculator", False)])
            self.assertTrue(guard.exists())
            self.assertEqual(allowed("fixture"), set())
            self.post.assert_not_called()

    def test_inventory_growth_does_not_remove_existing_grants(self):
        from agent.access import allowed, reconcile
        from agent.discovery import discover

        self.vault.get_password.return_value = json.dumps(
            dict(url=self.url, token=self.secret, mode="managed", revision="fixture")
        )
        entries = [(f"Reader{i:02}", PurePosixPath(f"/bin/reader{i}")) for i in range(64)]
        with patch("sys.platform", "linux"), patch("agent.discovery.linux_apps", return_value=entries):
            self.cli("profile", "apps", "--allow", "/bin/reader63")
            entries.insert(0, ("Book", PurePosixPath("/bin/book")))
            reconcile("fixture", discover(managed=True))
            self.assertEqual(allowed("fixture"), {"/bin/reader63"})
            listing = self.helper("apps", revision="fixture")[1]["apps"]
            self.assertEqual(len(listing), 65)
            self.assertEqual(listing[0], dict(name="Reader63", path="/bin/reader63", allowed=True))
            self.assertIn("[x] Reader63", self.cli("profile", "apps"))
            self.post.assert_not_called()

    def test_profile_explains_how_to_free_a_grant(self):
        from agent.access import allowed, database

        self.vault.get_password.return_value = json.dumps(
            dict(url=self.url, token=self.secret, mode="managed", revision="fixture")
        )
        with database() as db:
            db.executemany(
                "INSERT INTO grants VALUES (?,?)",
                [("fixture", f"/bin/app{i}") for i in range(64)],
            )
        with patch("agent.discovery.discover", return_value={"Extra": "/extra"}):
            result = self.cli("profile", "apps", "--allow", "/extra", expected=1)
            self.assertIn("64 apps allowed", result)
            self.assertNotIn("/extra", allowed("fixture"))
            self.cli("profile", "apps", "--deny", "/bin/app0")
            self.cli("profile", "apps", "--allow", "/extra")
            self.assertIn("/extra", allowed("fixture"))

    def test_standalone_grant_limit_before_polling(self):
        apps = {f"Reader{i}": f"/bin/reader{i}" for i in range(65)}
        with patch("agent.discovery.discover", return_value=apps):
            os.environ["RELAYDESK_AGENT_TOKEN"] = self.secret
            args = [arg for path in apps.values() for arg in ("--allow-app", path)]
            result = self.cli("--managed-apps", *args, expected=1)
            self.assertIn("64", result)
            self.post.assert_not_called()

    @patch("agent.discovery.discover", return_value={"Reader": "/reader", "Other": "/other"})
    def test_local_app_access(self, discover):
        from agent.access import allowed

        self.post.return_value = {"verified": True}
        self.helper("verify", url=self.url, token=self.secret)
        self.vault.get_password.return_value = self.vault.set_password.call_args.args[2]
        revision = self.helper("load")[1]["revision"]
        self.post.reset_mock()
        listing = self.cli("profile", "apps")
        self.assertLess(listing.index("[ ] Other"), listing.index("[ ] Reader"))
        self.cli("profile", "apps", "--allow", "/unknown", expected=1)
        self.assertIn("[x] /reader", self.cli("profile", "apps", "--allow", "/reader"))
        listing = self.cli("profile", "apps")
        self.assertLess(listing.index("[x] Reader"), listing.index("[ ] Other"))
        apps = self.helper("apps", revision=revision)[1]["apps"]
        self.assertEqual([app["name"] for app in apps], ["Reader", "Other"])
        self.assertEqual(allowed(revision), {"/reader"})
        self.assertEqual(allowed("another-registration"), set())
        request = dict(revision="stale", path="/other", allow=True)
        self.assertEqual(bridge.main(["apps"], io.BytesIO(json.dumps(request).encode()+b"\n"), Mock()), 1)
        self.assertEqual(allowed(revision), {"/reader"})
        self.helper("apps", revision=revision, path="/reader", allow=False)
        self.assertIn("[ ] Reader", self.cli("profile", "apps"))
        self.helper("apps", revision=revision, path="/other", allow=True)
        self.cli("profile", "apps", "--deny", "/other")
        self.assertEqual(allowed(revision), set())
        self.post.assert_not_called()
        self.cli("profile", "apps", "--allow", "/reader")
        discover.return_value = {"Other": "/other"}
        self.cli("profile", "apps")
        self.assertEqual(allowed(revision), set())
        self.cli("profile", "apps", "--allow", "/other")
        self.helper("verify", url=self.url, token="", mode="desktop")
        self.assertEqual(allowed(revision), set())
        self.vault.get_password.return_value = self.vault.set_password.call_args.args[2]
        self.cli("profile", "apps", "--allow", "/reader", expected=1)

    @patch("agent.discovery.discover", return_value={"Reader": "/reader", "Other": "/other"})
    def test_local_revocation_during_work(self, discover):
        from agent.runtime.worker import handle
        from agent.runtime.options import WorkerOptions
        from agent.profile import StopSignal

        self.post.return_value = {"verified": True}
        self.helper("verify", url=self.url, token=self.secret)
        self.vault.get_password.return_value = self.vault.set_password.call_args.args[2]
        revision = self.helper("load")[1]["revision"]
        self.cli("profile", "apps", "--allow", "/reader")
        opts = WorkerOptions(ExecutionMode.MANAGED_APPS, StopSignal(), revision=revision)
        api = Mock()
        job = dict(id=1, lease="fixture", timeout=60, kind="computer", app_paths=["/other"])
        with patch("agent.runtime.worker.execute") as execute:
            self.assertEqual(handle(api, opts, job, discover.return_value), 1)
            execute.assert_not_called()

            def revoke(options, apps, paths, lease):
                lease.check()
                self.cli("profile", "apps", "--deny", "/reader")
                lease.check()
                self.fail("continued after revocation")

            execute.side_effect = revoke
            job["app_paths"] = ["/reader"]
            self.assertEqual(handle(api, opts, job, discover.return_value), 1)
            execute.assert_called_once()
            self.assertIn("stop", api.finish.call_args.args[0]["error"])

    def test_round_trip_between_clients(self):
        self.post.return_value = {"verified": True}
        os.environ["RELAYDESK_AGENT_TOKEN"] = self.secret
        self.cli("profile", "verify", "--url", self.url)
        self.post.assert_called_once_with("verify", {"platform": bridge.PLATFORM, "agent_version": VERSION})
        store = self.vault.set_password.call_args.args
        self.assertEqual(store[:2], (SERVICE, ACCOUNT))
        self.vault.get_password.return_value = store[2]
        self.assertEqual(self.helper("load")[1]["profile"], {"url": self.url, "mode": "managed"})
        # Icon choices belong to each native UI, never the shared worker profile.
        self.helper("verify", url=self.url, token="", showDock=False, showMenuBar=False)
        self.assertEqual(store, self.vault.set_password.call_args.args)
        self.assertIn(self.url, self.cli("profile", "load"))
        self.cli("profile", "forget")
        self.vault.delete_password.assert_called_once_with(SERVICE, ACCOUNT)
        self.assertEqual(self.post.call_count, 2)

    def test_mode_round_trip_and_stale_start(self):
        self.post.return_value = {"verified": True}
        os.environ["RELAYDESK_AGENT_TOKEN"] = self.secret
        self.cli("profile", "verify", "--url", self.url, "--mode", "desktop")
        self.vault.get_password.return_value = self.vault.set_password.call_args.args[2]
        self.assertEqual(self.helper("load")[1]["profile"]["mode"], "desktop")
        self.assertIn("desktop", self.cli("profile", "load"))
        self.cli("profile", "start", "--mode", "managed", expected=2)
        with patch("agent.runtime.polling.poll_jobs", return_value=0) as poll:
            revision = self.helper("load")[1]["revision"]
            self.assertEqual(bridge.main(["start", "managed", revision], io.BytesIO(), Mock()), 1)
            poll.assert_not_called()
            self.assertEqual(bridge.main(["start", "desktop", revision], io.BytesIO(), Mock()), 0)
            self.cli("profile", "start")
            self.assertEqual(poll.call_count, 2)
            for call in poll.call_args_list:
                self.assertIs(call.args[1].mode, ExecutionMode.FULL_DESKTOP)
                self.assertFalse(call.args[1].local_apps)
        self.helper("verify", url=self.url, token="", mode="managed")
        self.vault.get_password.return_value = self.vault.set_password.call_args.args[2]
        self.assertIn("managed", self.cli("profile", "load"))

    def test_full_desktop_skips_discovery_on_cli_and_native_starts(self):
        self.vault.get_password.return_value = json.dumps(
            {"url": self.url, "token": self.secret, "mode": "desktop", "revision": "fixture"}
        )
        apps = {"New editor": "/Applications/New editor.app"}
        with (
            patch("agent.discovery.discover", return_value=apps) as discover,
            patch("agent.runtime.polling.poll_jobs", return_value=0) as poll,
            patch.dict(os.environ, RELAYDESK_AGENT_TOKEN=self.secret),
            patch("agent.bridge.threading.Thread"),
        ):
            self.cli("--desktop")
            self.cli("profile", "start")
            self.assertEqual(bridge.main(["start", "desktop", self.helper("load")[1]["revision"]], io.BytesIO(), Mock()), 0)
            discover.assert_not_called()
            self.assertEqual(poll.call_count, 3)
            for call in poll.call_args_list:
                self.assertIs(call.args[1].mode, ExecutionMode.FULL_DESKTOP)
                self.assertFalse(call.args[1].local_apps)

    def test_saved_desktop_uses_standalone_claim_and_no_managed_paths(self):
        self.vault.get_password.return_value = json.dumps(
            {"url": self.url, "token": self.secret, "mode": "desktop", "revision": "fixture"}
        )
        self.post.side_effect = Unauthorized("revoked")
        with (
            patch("agent.discovery.discover", return_value={"Test": "/test"}),
            patch("agent.runtime.polling.readiness", return_value="locked"),
            patch("pathlib.Path.exists", return_value=False),
        ):
            self.cli("profile", "start", expected=1)
        expected = {"approval_pause": True, "agent_version": VERSION, "platform": bridge.PLATFORM, "mode": "full", "readiness": "locked"}
        self.post.assert_called_once_with("claim", expected)

    def test_version_mismatch_preserves_profile_and_local_grants(self):
        self.vault.get_password.return_value = json.dumps(
            {"url": self.url, "token": self.secret, "mode": "managed", "revision": "fixture"}
        )
        self.post.return_value = {"verified": False, "compatible": False, "server_version": "999.0.0"}
        with patch("agent.access.clear") as clear:
            output = self.cli("profile", "verify", "--url", self.url, "--mode", "desktop", expected=1)
            self.assertIn("Incompatible agent version", output)
            messages = []
            request = dict(url=self.url, token="", mode="desktop")
            self.assertEqual(bridge.execute("verify", messages.append, request=request), 1)
            self.assertIn("Incompatible agent version", messages[-1])
            clear.assert_not_called()
            self.vault.set_password.assert_not_called()
        self.post.return_value = {"verified": True, "compatible": True, "server_version": VERSION}
        self.assertEqual(self.helper("verify", url=self.url, token="")[0], "Verified and saved")

    def test_incompatible_agent_stops_cli_and_native_before_work(self):
        self.vault.get_password.return_value = json.dumps(
            {"url": self.url, "token": self.secret, "mode": "desktop", "revision": "fixture"}
        )
        self.post.return_value = {"job": None, "incompatible": True}
        events = []
        with (
            patch("agent.runtime.polling.readiness", return_value="ready"),
            patch("pathlib.Path.exists", return_value=False),
            patch("agent.runtime.polling.handle") as handle,
            patch("agent.bridge.threading.Thread"),
            redirect_stderr(io.StringIO()), redirect_stdout(io.StringIO()),
        ):
            self.assertIn("Incompatible agent", self.cli("profile", "start", expected=1))
            self.assertEqual(bridge.main(["start", "desktop", "fixture"], io.BytesIO(), events.append), 1)
            self.assertIn("Incompatible agent", events[-1])
            handle.assert_not_called()

    def test_shared_idle_wait_is_staggered_once_and_interruptible(self):
        from agent.runtime.options import WorkerOptions
        from agent.runtime.polling import poll_jobs

        for platform in ("macos", "windows", "linux"):
            api, stop = Mock(), Mock()
            api.claim.return_value = {"job": None}
            stop.exists.side_effect = [False, False, True]
            opts = WorkerOptions(ExecutionMode.FULL_DESKTOP, stop)
            waits = []
            with patch("agent.runtime.polling.readiness", side_effect=["locked", "ready"]):
                self.assertEqual(poll_jobs(api, opts, platform, wait=waits.append), 0)
            self.assertTrue(1 <= waits[0] <= 3)
            self.assertEqual(waits[1:], [3])
            self.assertEqual(api.claim.call_args.args[0]["readiness"], "ready")

    def test_reject_changed_origin_and_failed_rotation(self):
        self.vault.get_password.return_value = json.dumps(
            {"url": self.url, "token": self.secret}
        )
        self.cli("profile", "verify", "--url", "https://other.example.com", expected=1)
        self.post.assert_not_called()
        self.post.side_effect = Unauthorized(self.secret)
        self.cli("profile", "verify", "--url", self.url, expected=1)
        self.vault.set_password.assert_not_called()
        self.cli("profile", "start", "--url", self.url, expected=2)
        self.assertEqual(self.post.call_count, 1)

    def test_invalid_origins_stop_all_clients_before_network_or_profile_write(self):
        for suffix in (":0", ":", ":invalid", ":65536", "?", "#", "%20", "\\", "\tbad"):
            with self.subTest(suffix=suffix):
                url = self.url + suffix
                os.environ["RELAYDESK_AGENT_TOKEN"] = self.secret
                self.cli("--desktop", "--url", url, expected=2)
                os.environ["RELAYDESK_AGENT_TOKEN"] = self.secret
                self.cli("profile", "verify", "--url", url, expected=1)
                source = io.BytesIO(json.dumps(dict(url=url, token=self.secret)).encode() + b"\n")
                self.assertEqual(bridge.main(["verify"], source, Mock()), 1)
        self.post.assert_not_called()
        self.vault.set_password.assert_not_called()

    def test_token_file_and_legacy_auth_remain_independent(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "token"
            path.write_text(self.secret, encoding="utf-8")
            args = ("profile", "verify", "--url", self.url, "--token-file", str(path))
            if os.name == "posix":
                path.chmod(0o644)
                self.cli(*args, expected=2)
                self.post.assert_not_called()
            path.chmod(0o600)
            path.write_bytes(b"\xff")
            self.assertIn("UTF-8", self.cli(*args, expected=2))
            path.write_text(self.secret, encoding="utf-8")
            self.post.return_value = {"verified": True}
            self.cli(*args)
            self.vault.reset_mock()
            self.post.reset_mock()
            with patch("agent.runtime.polling.poll_jobs", return_value=0) as poll:
                self.cli("--managed-apps", "--token-file", str(path), "--once")
                api, opts, _ = poll.call_args.args
                self.assertEqual(api.token, self.secret)
                self.assertTrue(opts.once)
                self.assertIs(opts.mode, ExecutionMode.MANAGED_APPS)
            self.assertFalse(self.vault.mock_calls)
            self.post.assert_not_called()

    def test_platform_checks_and_failures(self):
        for platform, label in (
            ("macos", "Mouse and keyboard control"),
            ("windows", "Running without elevation"),
            ("linux", "XTEST input"),
        ):
            for ready in (True, False):
                checks = {label: ready, "Unknown": True}
                with (
                    self.subTest(platform=platform, ready=ready),
                    patch.object(bridge, "PLATFORM", platform),
                    patch.object(
                        import_module(f"agent.platforms.{platform}"),
                        "checks",
                        return_value=checks,
                    ),
                ):
                    status, fields = self.helper("checks")
                    self.assertEqual(fields["checks"], checks)
                    output = self.cli("profile", "checks", expected=int(not ready))
                    self.assertIn(status, output)
                    self.assertIn(label, output)
                    self.assertEqual(list(fields["guidance"]), [label])
                    self.assertEqual(fields["guidance"][label] in output, not ready)
        self.assertFalse(self.vault.mock_calls)
        self.post.assert_not_called()

    def test_start_uses_same_managed_claim_with_closed_cli_stdin(self):
        self.vault.get_password.return_value = json.dumps(
            {"url": self.url, "token": self.secret}
        )
        self.post.side_effect = Unauthorized("revoked")
        with (
            patch("agent.discovery.discover", return_value={"Test": "/test"}),
            patch("agent.runtime.polling.readiness", return_value="locked"),
            patch("pathlib.Path.exists", return_value=False),
            patch("sys.stdin", io.StringIO("")),
        ):
            os.environ["RELAYDESK_AGENT_TOKEN"] = self.secret
            self.cli("--managed-apps", "--url", self.url, expected=1)
            legacy = self.post.call_args
            self.post.reset_mock()
            with patch("agent.bridge.threading.Thread") as thread:
                self.cli("profile", "start", expected=1)
                thread.assert_not_called()
            self.assertEqual(self.post.call_args, legacy)
            self.assertEqual(legacy.args[1]["agent_version"], VERSION)
            self.assertEqual(legacy.args[1]["mode"], "managed")
            self.assertEqual(legacy.args[1]["desktop_readiness"], "locked")

    def test_shared_worker_reports_loop_before_next_decision(self):
        from agent.runtime.execution import computer
        from agent.runtime.options import WorkerOptions
        from agent.runtime.polling import poll_jobs

        options = WorkerOptions(ExecutionMode.FULL_DESKTOP, Path("stop"), once=True)
        for platform in ("macos", "linux", "windows"):
            api = Mock()
            api.claim.return_value = {"job": dict(
                id=1, lease="fixture", kind="computer", timeout=60,
                remaining_steps=5, loop_detection=2,
            )}
            api.step.return_value = {"result": None, "actions": [{"type": "screenshot"}]}
            target = Mock(full_desktop=True)
            target.capture.return_value = (b"fixture", 20, 20)
            with (
                patch("agent.runtime.polling.readiness", return_value="ready"),
                patch("agent.desktop.full_desktop", side_effect=lambda lease: computer(target, lease)),
                patch("pathlib.Path.exists", return_value=False),
                patch("builtins.print"),
            ):
                self.assertEqual(poll_jobs(api, options, platform), 1)
            self.assertEqual(api.step.call_count, 2)
            self.assertIn("Loop detected after 2", api.finish.call_args.args[0]["error"])

    def test_profile_commands_are_explicit(self):
        self.assertEqual(set(bridge.COMMANDS), {"checks", "load", "verify", "start", "forget", "apps"})
        with patch.object(Profile, "run") as run:
            self.cli("profile", "unknown", expected=2)
            self.cli("profile", "start", expected=1)
            run.assert_not_called()

    def test_direct_start_denies_elevation(self):
        with (
            patch("os.geteuid", return_value=0, create=True),
            patch("agent.platforms.windows.standard_user", return_value=False),
            patch("agent.runtime.polling.poll_jobs", return_value=0) as poll,
            patch.dict(os.environ, RELAYDESK_AGENT_TOKEN=self.secret),
        ):
            self.cli("--desktop", expected=1)
            poll.assert_not_called()

    def test_native_requires_current_registration(self):
        self.post.return_value = {"verified": True}
        self.helper("verify", url=self.url, token=self.secret)
        self.vault.get_password.return_value = self.vault.set_password.call_args.args[2]
        shown = self.helper("load")[1]["revision"]
        for url in (self.url, "https://other.example.com"):
            self.helper("verify", url=url, token="replacement")
            self.vault.get_password.return_value = self.vault.set_password.call_args.args[2]
            with patch.object(Profile, "run", return_value=0) as run:
                for args in (["start"], ["start", "managed"], ["start", "managed", shown]):
                    self.assertEqual(bridge.main(args, io.BytesIO(), Mock()), 1)
                run.assert_not_called()

    def test_mode_choices_are_exclusive_and_local_apps_repeat(self):
        for other in (("--app", "Editor"), ("--desktop-app", "A=one"), ("--managed-apps",)):
            with self.subTest(other=other):
                self.cli("--desktop", *other, expected=2)
        apps = {"A": "/bin/one", "B": "/bin/two"}
        with (
            patch("agent.workspace.approved_apps", return_value=apps) as approve,
            patch("agent.runtime.polling.poll_jobs", return_value=0) as poll,
            patch.dict(os.environ, RELAYDESK_AGENT_TOKEN=self.secret),
        ):
            self.cli("--desktop-app", "A=one", "--desktop-app", "B=two")
            approve.assert_called_once_with(["A=one", "B=two"])
            config = poll.call_args.args[1]
            self.assertIs(config.mode, ExecutionMode.LOCAL_APPS)
            apps.clear()
            self.assertEqual(len(config.local_apps), 2)
