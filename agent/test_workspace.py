"""Offline app selection and interruption tests, without a display."""

import unittest
from unittest.mock import Mock, patch

from agent.workspace import BAR, Workspace, approved_apps
from agent.desktop import Window
from agent.worker import Stop


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.driver = Mock()
        self.lease = Mock()
        self.target = Workspace({"Test": "org.example.Test"}, self.driver, self.lease)
        self.driver.current.return_value = Window(42, 7, 100, 100, 500, 300)
        self.target.buttons = {"Test": (5, 0, 400)}
        self.click = dict(type="click", x=200, y=20, button="left")

    @patch("sys.platform", "darwin")
    def test_local_config(self):
        self.assertEqual(approved_apps(["Test=org.example.Test"]), self.target.apps)
        for args in (
            [],
            ["App=--help"],
            ["App=org.example.App --arg"],
            ["A=x.a", "A=y.b"],
        ):
            with self.assertRaises(ValueError):
                approved_apps(args)

    def test_launcher_is_not_os_input(self):
        self.target.act(self.click)
        self.driver.activate.assert_called_once_with("org.example.Test")
        self.driver.click.assert_not_called()
        self.target.size = (800, 600)
        self.target.bounds = (1600, 1200)
        self.target.act(dict(self.click, y=BAR + 100))
        self.driver.click.assert_called_once_with(400, 200, False, False)
        with self.assertRaises(Stop):
            self.target.act(dict(self.click, x=600, y=BAR + 100))
        self.driver.click.assert_called_once()

    def test_multiple_launcher_rows(self):
        apps = {str(i): f"org.example.App{i}" for i in range(7)}
        target = Workspace(apps, self.driver, self.lease)
        self.assertEqual(target.bar_height, 2 * BAR)
        target.buttons = {"0": (5, 0, 400), "6": (5, BAR, 400)}
        target.act(dict(self.click, y=BAR + 20))
        self.driver.activate.assert_called_once_with("org.example.App6")
        target.size = target.bounds = (800, 600)
        target.act(dict(self.click, y=2 * BAR + 150))
        self.driver.click.assert_called_once_with(200, 150, False, False)

    def test_interruption_and_invalid_button(self):
        with self.assertRaises(Stop):
            self.target.act(dict(self.click, x=401))
        self.lease.check.side_effect = Stop("Cancelled")
        with self.assertRaises(Stop):
            self.target.act(self.click)
        self.driver.activate.assert_not_called()

    def test_unexpected_focus(self):
        self.target.act(self.click)
        self.driver.current.return_value = Window(100, 1, 0, 0, 640, 480)
        with self.assertRaises(Stop):
            self.target.act(dict(type="type", text="sample"))
        self.driver.type_text.assert_not_called()
