"""Run under Xvfb with /usr/bin/python3. No real credentials or jobs."""
import os
import runpy
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

frontend = runpy.run_path(str(Path(__file__).with_name("relaydesk-agent")), run_name="gtk_agent")
Window = frontend["Window"]
GLib = frontend["GLib"]
Gtk = frontend["Gtk"]


def wait_until(done):
    deadline = time.monotonic() + 5
    while not done():
        if time.monotonic() > deadline:
            raise TimeoutError("GTK operation stalled")
        GLib.MainContext.default().iteration(False)
        time.sleep(0.005)


class GtkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = Gtk.Application()
        cls.app.register()

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        env = patch.dict(os.environ, HOME=folder.name, XDG_CONFIG_HOME=folder.name)
        env.start()
        self.addCleanup(env.stop)

    def window(self):
        app = self.app
        with patch.object(Window, "launch") as launch:
            window = Window(app)
            launch.assert_called_once_with("checks")
        self.addCleanup(window.destroy)
        window.initial_checks = False
        return window

    def test_packaged_branding_home_fallback_and_empty_search(self):
        packaged = Path(__file__).resolve().parents[1]
        with patch.dict(Window.__init__.__globals__, HERE=packaged), patch.dict(os.environ, XDG_CONFIG_HOME="relative"):
            window = self.window()
        self.assertEqual(window.icon_path, self.folder / ".config/relaydesk/icons.json")
        window.hide()
        window.indicator.emit("activate")
        self.assertTrue(window.get_visible())
        window.search.set_text("unavailable")
        window.render_apps()
        self.assertEqual(window.app_list.get_children()[0].get_text(), "No matching apps")
        with patch.object(window, "access") as refresh:
            window.reload.clicked()
            refresh.assert_called_once_with()

    def test_inventory_remains_searchable_at_grant_limit(self):
        window = self.window()
        window.entries = [
            dict(name=f"Reader {i}", path=f"/usr/bin/reader{i}", allowed=i <= 64)
            for i in range(1, 66)
        ]
        for number, editable in [(64, True), (65, False)]:
            window.search.set_text(f"Reader {number}")
            window.render_apps()
            _, row = window.app_list.get_children()
            switch = next(item for item in row.get_children() if isinstance(item, Gtk.Switch))
            self.assertEqual(switch.get_sensitive(), editable)

    def test_search_and_switch_keep_the_package_executable_path(self):
        window = self.window()
        path = "/usr/lib/firefox-esr/firefox-esr"
        window.received_apps(window.revision, True, {"apps": [
            dict(name="Firefox ESR", path=path, allowed=False),
            dict(name="Web", path="/usr/bin/epiphany", allowed=False),
        ]})
        window.search.set_text("firefox")
        window.render_apps()
        header, row = window.app_list.get_children()
        self.assertEqual(header.get_text(), "Other apps")
        icon, label, switch = row.get_children()
        self.assertIsInstance(icon, Gtk.Image)
        self.assertEqual(label.get_text(), "Firefox ESR")
        self.assertEqual(label.get_tooltip_text(), path)
        with patch.object(window, "access") as access:
            switch.emit("state-set", True)
            access.assert_called_once_with(path=path, allow=True)
        window.received_apps(window.revision, True, {"allowed": [path]})
        header, row = window.app_list.get_children()
        self.assertEqual(header.get_text(), "Allowed apps")
        self.assertTrue(row.get_children()[-1].get_active())

    def test_search_all_apps_keeps_unavailable_entries_read_only(self):
        window = self.window()
        window.populate(dict(url="https://example.test", mode="managed"))
        path = "/usr/bin/epiphany"
        result = {
            "apps": [dict(name="Web", path=path, allowed=False, icon="folder")],
            "unavailable": [
                dict(name="Notes", desktop_id="com.example.Writer.desktop",
                     icon="missing-icon-fixture", reason="Flatpak launcher"),
                dict(name="Console", reason="Can run commands"),
            ],
        }
        window.received_apps(window.revision, True, result)
        self.assertEqual(window.search.get_placeholder_text(), "Search all apps")
        self.assertIn("3 apps · 1 eligible · 0 of 64", window.access_status.get_text())
        _, row, header, first, second = window.app_list.get_children()
        self.assertEqual(row.get_children()[0].get_icon_name()[0], "folder")
        self.assertEqual(header.get_text(), "Unavailable in Selected apps")
        self.assertEqual(first.get_children()[1].get_text(), "Console")
        self.assertEqual(first.get_children()[2].get_text(), "Can run commands")
        self.assertEqual(second.get_children()[0].get_icon_name()[0], "application-x-executable")
        for query in ("  NOTES ", "writer"):
            window.search.set_text(query)
            window.render_apps()
            _, row = window.app_list.get_children()
            icon, name, reason = row.get_children()
            self.assertEqual(name.get_text(), "Notes")
            self.assertEqual(reason.get_text(), "Flatpak launcher")
            self.assertFalse(any(isinstance(w, Gtk.Switch) for w in row.get_children()))
        window.received_apps(window.revision, True, {"allowed": [path]})
        self.assertIn("3 apps · 1 eligible · 1 of 64", window.access_status.get_text())
        self.assertEqual(len(window.app_list.get_children()), 2)
        window.search.set_text("EPIPHANY")
        window.render_apps()
        header, row = window.app_list.get_children()
        self.assertEqual(header.get_text(), "Allowed apps")
        self.assertTrue(row.get_children()[-1].get_active())
        window.search.set_text("")
        window.received_apps(window.revision, True, {"apps": [], "unavailable": [result["unavailable"][0]]})
        self.assertIn("1 app · 0 eligible · 0 of 64", window.access_status.get_text())
        window.received_apps(window.revision, False, {"status": "Denied"})
        self.assertEqual(window.app_list.get_children(), [])
        self.assertEqual(window.unavailable, [])

    def test_icon_and_login_failures_restore_previous_values(self):
        icon_path = self.folder / "relaydesk/icons.json"
        icon_path.parent.mkdir()
        icon_path.write_text('{"taskbar":false,"tray":true}')
        window = self.window()
        self.assertTrue(window.indicator.get_visible())
        self.assertTrue(window.get_skip_taskbar_hint())
        with patch.object(GLib, "file_set_contents", side_effect=PermissionError):
            window.tray.clicked()
        self.assertTrue(window.tray.get_active())
        self.assertIn("Cannot save", window.status.get_text())
        with patch.object(frontend["login"], "set_autostart", side_effect=RuntimeError("Cannot update")):
            window.login.clicked()
        self.assertFalse(window.login.get_active())
        self.assertEqual(window.status.get_text(), "Cannot update")
        icon_path.write_text("[]")
        with patch.object(frontend["login"], "autostart_enabled", side_effect=RuntimeError):
            other = self.window()
        self.assertFalse(other.login.get_sensitive())
        self.assertFalse(other.tray.get_active())

    def test_interrupt_before_child_starts_and_ignore_stale_access(self):
        window = self.window()
        window.action = "start"
        window.populate(dict(url="https://example.test",mode="managed"))
        window.revision = "new"
        window.received_apps("old", True, {"apps": [{"allowed": True}]})
        self.assertEqual(window.entries, [])
        window.received_apps("new", False, {"status": "Denied"})
        self.assertEqual(window.access_status.get_text(), "Denied")
        window.launch("verify")
        self.assertEqual(window.action, "start")
        window.quit_app()
        child = Mock()
        window.started(child)
        child.stdin.close.assert_called_once()
        window.progress("Online")
        self.assertIn("Stopping", window.status.get_text())
        window.received_apps("new", True, {"apps": [{"allowed": True}]})
        self.assertEqual(window.entries, [])
        window.finished(False, {})
        self.assertFalse(window.get_visible())

    def test_saved_login_and_permission_refresh(self):
        window = self.window()
        window.run_at_login = True
        window.login.set_active(True)
        profile = dict(url="https://example.test", mode="managed")
        window.action = "load"
        with patch.object(window, "launch") as launch:
            window.finished(True, dict(profile=profile, revision="fixture"))
            launch.assert_called_once_with("start")
        with patch.object(window, "access") as refresh:
            window.tabs.set_current_page(1)
            refresh.reset_mock()
            window.action = "verify"
            window.finished(True, dict(profile=profile, revision="updated"))
            refresh.assert_called_once_with()
        window.action = "checks"
        window.quit_app()
        self.assertTrue(window.closing)
        window.finished(False, {})

    def test_missing_and_failed_helpers_leave_only_numeric_markers(self):
        window = self.window()
        marker = self.folder / ".relaydesk-helper-failure"
        with patch("subprocess.Popen", side_effect=FileNotFoundError), patch.object(GLib, "idle_add") as queued:
            window.worker("checks", None, None, "")
            queued.assert_called_once_with(window.finished, False, {})
        self.assertEqual(marker.read_text(), "255")
        with patch("subprocess.Popen") as popen, patch.object(GLib, "idle_add") as queued:
            child = popen.return_value.__enter__.return_value
            child.stdout = []
            child.returncode = child.wait.return_value = -9
            window.worker("start", None, "managed", "fixture")
            queued.assert_called_with(window.finished, False, {})
        self.assertEqual(marker.read_text(), "9")
        with patch("tempfile.NamedTemporaryFile", side_effect=PermissionError):
            Window.record_failure(1)
        self.assertEqual(marker.read_text(), "9")
        window.close_request()
        self.assertFalse(window.get_visible())

    def test_startup_needs_user_session_and_returns_application_status(self):
        with patch("sys.argv", ["relaydesk-agent"]), patch.object(Gtk, "Application") as factory:
            app = factory.return_value
            with patch("os.geteuid", return_value=0), self.assertRaisesRegex(SystemExit, "standard user"):
                frontend["main"]()
            with patch("os.geteuid", return_value=1000), patch.dict(os.environ, DBUS_SESSION_BUS_ADDRESS="fixture"):
                app.get_dbus_connection.return_value = None
                with self.assertRaisesRegex(SystemExit, "D-Bus desktop"):
                    frontend["main"]()
                app.run.assert_not_called()
                app.get_dbus_connection.return_value = Mock()
                app.run.return_value = 7
                self.assertEqual(frontend["main"](), 7)

    def test_preview_renders_sample_data_without_worker(self):
        image = self.folder / "sample.png"
        self.app.captured = False
        with patch("subprocess.Popen") as worker:
            frontend["activate"](self.app, str(image))
            wait_until(lambda: not self.app.get_windows())
            self.assertTrue(self.app.captured)
            worker.assert_not_called()
        with patch("sys.argv", ["relaydesk-agent", "--screenshot", str(image)]), patch.object(Gtk.Application, "run",return_value=0):
            with self.assertRaises(SystemExit) as result:
                runpy.run_path(str(Path(__file__).with_name("relaydesk-agent")), run_name="__main__")
            self.assertEqual(result.exception.code, 1)
        self.assertTrue(image.read_bytes().startswith(b"\x89PNG"))

    def test_setup_run_and_stop(self):
        with tempfile.TemporaryDirectory() as folder:
            worker = Path(folder) / "worker"
            worker.write_text("""#!/usr/bin/python3
import sys, json
command = sys.argv[1]
if command == "verify":
    profile = json.load(sys.stdin)
    assert profile.pop("token") == "fixture"
    assert profile == {"url": "https://example.com", "mode": "desktop"}
    print(json.dumps(dict(profile=profile, status="Saved", revision="fixture")))
elif command == "apps":
    request = json.load(sys.stdin)
    assert request["revision"] == "fixture"
    apps = [dict(name="Viewer", path="/usr/bin/viewer", allowed=request.get("allow", False))]
    if request.get("allow"):
        print(json.dumps(dict(status="Saved", allowed=["/usr/bin/viewer"])))
    else:
        print(json.dumps(dict(status="Access", apps=apps)))
elif command == "checks":
    print(json.dumps(dict(status="Ready", checks={"X11": True}, guidance={"X11": "Use X11"})))
elif command == "start":
    assert sys.argv[2:] == ["desktop", "fixture"]
    print(json.dumps(dict(status="Online")), flush=True)
    print(json.dumps(dict(status="Paused · Waiting for approval")), flush=True)
    sys.stdin.read()
    print(json.dumps(dict(status="Stopped")))
else:
    print(json.dumps(dict(status=command)))
""")
            worker.chmod(0o700)
            app = self.app
            with patch.dict(os.environ, XDG_CONFIG_HOME=folder), patch.dict(
                Window.worker.__globals__, WORKER=worker
            ):
                window = Window(app)
                self.assertIsNotNone(window.get_icon())
                wait_until(lambda: not window.action)
                self.assertFalse(window.go.get_sensitive())
                self.assertTrue(window.panel.get_visible())
                self.assertEqual(len(window.results.get_children()), 3)
                window.results.get_child_at(2, 0).clicked()
                dialog = next(w for w in Gtk.Window.list_toplevels() if isinstance(w, Gtk.MessageDialog))
                self.assertEqual(dialog.props.secondary_text, "Use X11")
                dialog.response(Gtk.ResponseType.CLOSE)
                window.diagnostics({"Unknown": False}, {})
                self.assertIsNone(window.results.get_child_at(2, 0))
                window.check.clicked()
                wait_until(lambda: not window.action)
                self.assertEqual(window.status.get_text(), "Ready")
                window.login.clicked()
                self.assertTrue(frontend["login"].autostart_enabled())
                window.login.clicked()
                window.url.set_text("https://example.com")
                window.token.set_text("fixture")
                self.assertEqual(window.mode.get_active_id(), "managed")
                window.revision = "fixture"
                window.populate(dict(url="https://example.com", mode="managed"))
                window.tabs.set_current_page(1)
                wait_until(lambda: bool(window.entries))
                self.assertFalse(window.entries[0]["allowed"])
                self.assertEqual(window.app_list.get_children()[0].get_text(), "Other apps")
                window.set_access(None, True, "/usr/bin/viewer")
                wait_until(lambda: window.entries[0]["allowed"])
                window.entries.insert(0, dict(name="Editor", path="/usr/bin/editor", allowed=False))
                window.render_apps()
                rows = window.app_list.get_children()
                self.assertEqual([rows[0].get_text(), rows[2].get_text()], ["Allowed apps", "Other apps"])
                window.search.set_text("EDIT")
                window.render_apps()
                self.assertEqual(window.app_list.get_children()[0].get_text(), "Other apps")
                window.search.set_text("")
                window.tabs.set_current_page(0)
                window.token.set_text("fixture")
                window.mode.set_active_id("desktop")
                self.assertIn("full-screen", window.note.get_text())
                self.assertFalse(window.managed_panel.get_visible())
                self.assertIn("full-screen", window.mode_note.get_text())
                self.assertIn("full desktop directly", window.note.get_text())
                window.verify.clicked()
                wait_until(lambda: not window.action)
                self.assertEqual(window.token.get_text(), "")
                window.mode.set_active_id("managed")
                self.assertTrue(window.managed_panel.get_visible())
                self.assertFalse(window.go.get_sensitive())
                window.mode.set_active_id("desktop")
                self.assertTrue(window.go.get_sensitive())
                window.go.clicked()
                wait_until(lambda: window.status.get_text() == "Paused · Waiting for approval")
                child = window.child
                self.assertTrue(window.taskbar.get_active())
                self.assertFalse(window.tray.get_active())
                window.taskbar.clicked()
                window.tray.clicked()
                self.assertTrue(window.get_skip_taskbar_hint())
                self.assertTrue(window.indicator.get_visible())
                window.tray.clicked()
                window.close()
                wait_until(lambda: not window.get_visible())
                self.assertIsNone(child.poll())
                frontend["activate"](app)
                self.assertEqual(app.get_windows(), [window])
                self.assertTrue(window.get_visible())
                self.assertIs(window.child, child)
                window.go.clicked()
                wait_until(lambda: not window.action)
                self.assertEqual(window.status.get_text(), "Stopped")
                message = "Incompatible agent version. Install the agent from this console."
                for action in ("verify", "start"):
                    window.action = action
                    window.finished(False, {"status": message})
                    self.assertEqual(window.status.get_text(), message)
                    self.assertTrue(window.go.get_sensitive())
                window.forget.clicked()
                wait_until(lambda: not window.action)
                self.assertFalse(window.go.get_sensitive())
                window.destroy()
                window = Window(app)
                wait_until(lambda: not window.action)
                self.assertFalse(window.taskbar.get_active())
                self.assertFalse(window.tray.get_active())
                with patch.object(GLib, "file_set_contents", side_effect=OSError):
                    window.taskbar.clicked()
                self.assertFalse(window.taskbar.get_active())
                window.mode.set_active_id("desktop")
                window.revision = "fixture"
                window.launch("start")
                wait_until(lambda: window.status.get_text() == "Paused · Waiting for approval")
                window.progress("Checking window for cleanup")
                self.assertEqual(window.status.get_text(), "Checking window for cleanup")
                window.quit_button.clicked()
                wait_until(lambda: not app.get_windows())


if __name__ == "__main__":
    unittest.main()
