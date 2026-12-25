"""Run under Xvfb with /usr/bin/python3. No real credentials or jobs."""
import os
import runpy
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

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
    sys.stdin.read()
    print(json.dumps(dict(status="Stopped")))
else:
    print(json.dumps(dict(status=command)))
""")
            worker.chmod(0o700)
            app = Gtk.Application()
            app.register()
            with patch.dict(os.environ, XDG_CONFIG_HOME=folder), patch.dict(
                Window.worker.__globals__, WORKER=worker
            ):
                window = Window(app)
                self.assertIsNotNone(window.get_icon())
                wait_until(lambda: not window.action)
                self.assertTrue(window.support.get_sensitive())
                window.save_diagnostics(False, {})
                self.assertIn("Cannot export", window.status.get_text())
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
                wait_until(lambda: window.status.get_text() == "Online")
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
                wait_until(lambda: window.status.get_text() == "Online")
                window.quit_button.clicked()
                wait_until(lambda: not app.get_windows())


if __name__ == "__main__":
    unittest.main()
