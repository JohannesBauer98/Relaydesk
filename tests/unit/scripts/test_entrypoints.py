"""Exercise checkout, packaging and operator entry points with local fixtures."""

import io
import os
import runpy
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

from apps.agent.native.linux import login


class EntryPoints(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.temp = Path(folder.name)
        self.root = Path.cwd()
        self.addCleanup(os.chdir, self.root)

    def test_checkout_launchers_prefer_local_package(self):
        for name in ("agent", "host"):
            with (
                self.subTest(name=name),
                patch.dict(sys.modules),
                patch.object(sys, "path", sys.path.copy()),
                patch("runpy.run_module") as launch,
            ):
                sys.modules.pop(name, None)
                runpy.run_path(f"{name}.py", run_name="__main__")
                launch.assert_called_once_with(
                    name, run_name="__main__", alter_sys=True
                )
                self.assertEqual(
                    sys.path[:2],
                    [str(self.root / "apps" / name), str(self.root / "packages")],
                )
                self.assertNotIn(name, sys.modules)

    def test_checkout_imports_resolve_to_packages(self):
        for name in ("agent", "host"):
            with (
                self.subTest(name=name),
                patch.dict(sys.modules),
                patch.object(sys, "path", sys.path.copy()),
            ):
                sys.modules.pop(name, None)
                sys.path.insert(0, str(self.root))
                package = __import__(name)
                expected = self.root / "apps" / name / name
                self.assertEqual(Path(package.__file__), expected / "__init__.py")
                self.assertIs(package, sys.modules[name])

    def test_freezer_options_follow_target(self):
        for platform, identity in [
            ("linux", ""),
            ("darwin", ""),
            ("darwin", "fixture"),
            ("win32", ""),
        ]:
            freezer = Mock()
            with (
                patch.dict(
                    sys.modules,
                    {"PyInstaller": Mock(), "PyInstaller.__main__": freezer},
                ),
                patch.object(sys, "platform", platform),
                patch.dict(os.environ, CODESIGN_IDENTITY=identity),
            ):
                runpy.run_path("scripts/build/build_worker.py")
            args = freezer.run.call_args.args[0]
            self.assertEqual(args[-1], "apps/agent/agent/bridge.py")
            self.assertEqual("Xlib" in args, platform == "linux")
            self.assertEqual("--codesign-identity" in args, bool(identity))
            if identity:
                self.assertIn(identity, args)

    def test_setup_preserves_pair_and_refuses_partial_config(self):
        self.addCleanup(os.umask, os.umask(0o077))
        with (
            patch.dict(os.environ, RELAYDESK_CONFIG=str(self.temp)),
            redirect_stdout(io.StringIO()),
        ):
            runpy.run_path("scripts/init.py")
            original = {p.name: p.read_bytes() for p in self.temp.iterdir()}
            runpy.run_path("scripts/init.py")
            self.assertEqual(
                original, {p.name: p.read_bytes() for p in self.temp.iterdir()}
            )
            (self.temp / "app.env").unlink()
            with self.assertRaisesRegex(SystemExit, "Partial config"):
                runpy.run_path("scripts/init.py")

    def test_webhook_command_prompts_without_printing_secret(self):
        output = io.StringIO()
        with (
            patch.object(
                sys, "argv", ["trigger", "https://example.test/event", "demo"]
            ),
            patch.dict(os.environ, RELAYDESK_WEBHOOK_SECRET=""),
            patch("getpass.getpass", return_value="fixture-secret"),
            patch("urllib.request.build_opener") as opener,
            redirect_stdout(output),
        ):
            opener.return_value.open.return_value.__enter__.return_value = io.BytesIO(
                b'{"id":42,"status":"queued"}'
            )
            runpy.run_path("scripts/trigger.py", run_name="__main__")
        self.assertIn("Run 42 queued", output.getvalue())
        self.assertNotIn("fixture-secret", output.getvalue())

    def test_import_rules_identify_prohibited_edges(self):
        os.chdir(self.temp)
        check = str(self.root / "scripts/checks/architecture.py")
        with self.assertRaisesRegex(SystemExit, "Missing package"):
            runpy.run_path(check)
        for directory in (
            "apps/server/server",
            "apps/agent/agent",
            "apps/host/host",
            "packages/relaydesk_client",
            "packages/relaydesk_diagnostics",
        ):
            path = Path(directory)
            path.mkdir(parents=True)
            (path / "__init__.py").touch()
        feature = Path("apps/server/server/agents")
        feature.mkdir()
        (feature / "test_fake.py").write_text("import agent")
        for file, code, error in [
            ("service.py", "import agent", "cannot import"),
            ("repository.py", "from . import routes", "imports HTTP routes"),
            ("routes.py", "db.execute('select 1')", "accesses the database"),
        ]:
            target = feature / file
            target.write_text(code)
            with self.assertRaisesRegex(SystemExit, error):
                runpy.run_path(check)
            target.unlink()
        (feature / "routes.py").write_text(
            "import os\nfrom server import agents\ndef load():\n    import server"
        )
        with redirect_stdout(io.StringIO()):
            result = runpy.run_path(check)
        self.assertIn("server.agents", result["graph"]["server.agents.routes"])

    def test_xdg_login_roundtrip_and_foreign_files(self):
        with patch.dict(os.environ, XDG_CONFIG_HOME="relative", HOME=str(self.temp)):
            path = login._entry()
            self.assertEqual(path.parent, self.temp / ".config/autostart")
        with patch.dict(os.environ, XDG_CONFIG_HOME=str(self.temp)):
            path = login._entry()
            self.assertFalse(login.autostart_enabled())
            login.set_autostart(False)
            login.set_autostart(True)
            self.assertTrue(login.autostart_enabled())
            with patch.object(
                Path, "replace", side_effect=AssertionError("unexpected rewrite")
            ):
                login.set_autostart(True)
            login.set_autostart(False)
            self.assertFalse(path.exists())
            path.write_text("foreign")
            with self.assertRaisesRegex(RuntimeError, "another application"):
                login.set_autostart(False)
            self.assertEqual(path.read_text(), "foreign")
            path.unlink()
            path.mkdir()
            with self.assertRaisesRegex(RuntimeError, "Unexpected"):
                login.set_autostart(True)

    def test_xdg_login_failure_cleans_temp_and_preserves_original(self):
        with patch.dict(os.environ, XDG_CONFIG_HOME=str(self.temp)):
            path = login._entry()
            with (
                patch.object(login, "LAUNCHER", Path("/tmp/%invalid")),
                self.assertRaisesRegex(RuntimeError, "supported location"),
            ):
                login.set_autostart(True)
            with (
                patch.object(Path, "replace", side_effect=PermissionError),
                self.assertRaisesRegex(RuntimeError, "Cannot update"),
            ):
                login.set_autostart(True)
            self.assertEqual(list(path.parent.iterdir()), [])
            path.write_bytes(b"\xff")
            with self.assertRaisesRegex(RuntimeError, "Cannot read"):
                login.autostart_enabled()

    def test_insecure_remote_webhook_is_rejected_before_prompt(self):
        with (
            patch.object(sys, "argv", ["trigger", "http://example.test/event", "demo"]),
            patch("getpass.getpass") as prompt,
            patch("sys.stderr", io.StringIO()),
            self.assertRaises(SystemExit) as error,
        ):
            runpy.run_path("scripts/trigger.py", run_name="__main__")
        self.assertEqual(error.exception.code, 2)
        prompt.assert_not_called()
