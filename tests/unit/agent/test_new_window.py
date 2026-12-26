"""Desktop identity transitions without live input or an OS display."""

import unittest
from unittest.mock import Mock, patch

from agent.desktop import AppMissing, FullDesktop, Locked, Window
from agent.workspace import Workspace
from relaydesk_client.errors import FocusChanged, Stop


class NewWindowTests(unittest.TestCase):
    def setUp(self):
        self.lease = Mock()
        self.driver = Mock()
        self.driver.app_path.return_value = None
        self.driver.handles.return_value = {7, 8}
        self.old = Window(42, 7, 0, 0, 500, 300)
        self.new = self.old._replace(handle=10)
        self.driver.current.return_value = self.old
        self.target = Workspace({"Test": "org.example.Test"}, self.driver, self.lease)
        self.target.window = self.old
        self.target.active = "Test"

    def test_wait_for_stable_new_window_on_all_platforms(self):
        for platform, modifier in (
            ("darwin", "cmd"),
            ("win32", "ctrl"),
            ("linux", "ctrl"),
        ):
            with self.subTest(platform=platform), patch("sys.platform", platform):
                self.driver.reset_mock()
                self.target.window = self.old
                self.target.owned.clear()
                self.driver.current.side_effect = [self.old, self.new]
                self.driver.foreground.side_effect = [
                    (42, 7),
                    (42, 8),
                    (19, 34),
                    AppMissing(),
                    (None, None),
                    (42, 9),
                    (42, 10),
                    (42, 8),
                    (42, 10),
                    (42, 10),
                ]
                self.target.act({"type": "keypress", "keys": [modifier, "n"]})
                self.assertEqual(self.driver.foreground.call_count, 10)
                self.driver.shortcut.assert_called_once_with("n")
                self.assertEqual(self.target.owned, {(42, 10)})
                self.assertEqual(self.target.window, self.new)

    def test_slow_window_in_verified_second_process(self):
        self.driver.app_path.return_value = "/verified/app"
        self.driver.foreground.side_effect = [(42, 7), (53, 10), (53, 10)]
        self.driver.current.side_effect = [self.old, self.new._replace(pid=53)]
        with patch("agent.desktop.time.monotonic", side_effect=[0, 5, 6]):
            self.target.shortcut("n")
        self.assertEqual(self.target.owned, {(53, 10)})
        self.driver.shortcut.assert_called_once_with("n")

    def test_direct_new_window_requires_same_verified_application(self):
        for path in (None, "/different/app", "/verified/app"):
            with self.subTest(path=path):
                target = FullDesktop(self.driver, self.lease)
                target.focus = (42, 7)
                self.driver.app_path.side_effect = ["/verified/app", path, path]
                self.driver.foreground.side_effect = [(42, 7), (53, 10), (53, 10)]
                with patch("agent.desktop.time.monotonic", side_effect=[0, 1, 8]):
                    if path == "/verified/app":
                        target.shortcut("n")
                        self.assertEqual(target.owned, {(53, 10)})
                    else:
                        with self.assertRaisesRegex(Stop, "another application"):
                            target.shortcut("n")
                        self.assertFalse(target.owned)
                self.driver.shortcut.assert_called_once_with("n")
                self.driver.reset_mock()

    def test_revalidate_managed_window_before_ownership(self):
        self.driver.foreground.return_value = (42, 10)
        self.driver.current.side_effect = [self.old, self.old, AppMissing(), self.new]
        self.target.shortcut("n")
        self.assertEqual(self.driver.foreground.call_count, 6)
        self.assertEqual(self.target.owned, {(42, 10)})
        self.driver.shortcut.assert_called_once_with("n")

    def test_timeout_does_not_transfer_ownership_or_retry_input(self):
        for current, reason in [
            ((42, 7), "original"),
            ((42, 8), "pre-existing"),
            ((77, 9), "another application"),
            ((None, None), "no identifiable"),
            ((42, 10), "did not settle"),
        ]:
            with (
                self.subTest(current=current),
                patch("agent.desktop.time.monotonic", side_effect=[0, 8]),
            ):
                self.driver.reset_mock()
                self.driver.foreground.return_value = current
                with self.assertRaisesRegex(Stop, reason) as error:
                    self.target.shortcut("n")
                self.assertNotIsInstance(error.exception, FocusChanged)
                self.assertEqual(self.target.window, self.old)
                self.assertFalse(self.target.owned)
                with self.assertRaisesRegex(Stop, "pre-existing"):
                    self.target.shortcut("w")
                self.driver.shortcut.assert_called_once_with("n")

    def test_last_moment_window_switch_prevents_close(self):
        self.target.owned.add(self.target.focus)
        self.driver.foreground.return_value = (42, 8)
        with self.assertRaisesRegex(FocusChanged, "Close target changed"):
            self.target.shortcut("w")
        self.driver.shortcut.assert_not_called()

    def test_interruption_aborts_verification(self):
        self.driver.foreground.side_effect = [(42, 10), Locked("locked")]
        with self.assertRaisesRegex(Locked, "locked"):
            self.target.shortcut("n")
        self.assertFalse(self.target.owned)
        self.driver.shortcut.assert_called_once_with("n")

    def test_cancellation_between_observations(self):
        target = FullDesktop(self.driver, self.lease)
        target.focus = (42, 7)
        self.driver.foreground.side_effect = [(42, 7), (42, 10)]
        self.lease.halt.wait.side_effect = lambda _: setattr(
            self.lease.check, "side_effect", Stop("cancelled")
        )
        with self.assertRaisesRegex(Stop, "cancelled"):
            target.shortcut("n")
        self.assertFalse(target.owned)
        self.driver.shortcut.assert_called_once_with("n")

    def test_capture_recovers_only_the_same_window(self):
        self.driver.current.side_effect = [AppMissing(), self.new, self.old]
        self.target.settle_for_capture()
        self.assertEqual(self.target.window, self.old)
        self.driver.current.side_effect = None
        self.driver.current.return_value = self.new
        with self.assertRaises(FocusChanged):
            self.target.settle_for_capture()
        self.assertEqual(self.target.window, self.old)
        self.driver.capture.assert_not_called()
        self.driver.shortcut.assert_not_called()
