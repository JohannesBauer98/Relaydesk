"""No registry writes, input events, privilege changes or live desktop access."""

import ctypes
import sys
import unittest
from unittest.mock import Mock, patch

from agent.desktop import Locked
from agent.platforms import windows


class WindowsPermissionsTests(unittest.TestCase):
    def test_elevation_query_and_handle_cleanup(self):
        kernel, security = Mock(), Mock()
        with patch.object(
            ctypes,
            "WinDLL",
            create=True,
            side_effect=lambda name, **kwargs: {
                "kernel32": kernel,
                "advapi32": security,
            }[name],
        ):
            security.OpenProcessToken.return_value = False
            self.assertFalse(windows.standard_user())
            kernel.CloseHandle.assert_not_called()
            security.OpenProcessToken.return_value = True
            for elevated, valid, expected in [
                (1, True, False),
                (0, False, False),
                (0, True, True),
            ]:

                def query(
                    token, kind, output, size, written, elevated=elevated, valid=valid
                ):
                    self.assertEqual(kind, 20)
                    output._obj.value = elevated
                    written._obj.value = size if valid else 0
                    return True

                security.GetTokenInformation.side_effect = query
                self.assertEqual(windows.standard_user(), expected)
            security.GetTokenInformation.side_effect = OSError
            self.assertFalse(windows.standard_user())
            self.assertEqual(kernel.CloseHandle.call_count, 4)

    def test_session_and_elevation_are_independent(self):
        driver = Mock()
        with (
            patch.dict(sys.modules, {"agent.platforms.windows.driver": driver}),
            patch.object(windows, "standard_user", return_value=True) as standard,
        ):
            session = driver.Windows.return_value.check_session
            self.assertTrue(all(windows.checks().values()))
            session.side_effect = Locked()
            self.assertEqual(list(windows.checks().values()), [True, False])
            self.assertFalse(all(windows.checks().values()))
            session.side_effect = None
            standard.return_value = False
            self.assertFalse(all(windows.checks().values()))
