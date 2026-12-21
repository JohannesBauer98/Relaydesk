"""Local privilege boundary for all worker entry points."""

import os
import sys


def standard_user():
    if sys.platform == "win32":
        from agent.platforms.windows import standard_user as check_token

        return check_token()
    return os.geteuid() != 0
