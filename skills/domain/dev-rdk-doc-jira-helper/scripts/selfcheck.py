"""Run the portable, offline skill tests, even from outside the repository."""

import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parent.parent


def main():
    if sys.version_info < (3, 10):
        print("Python 3.10+ is required.", file=sys.stderr)
        return 1
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(ROOT / "scripts"))
    # Never consult the operator's PAT, credentials or work ledger during self-test.
    os.environ.pop("JIRA_PAT", None)
    with tempfile.TemporaryDirectory(prefix="jira-offline-") as tmp:
        cwd = Path.cwd()
        os.environ.update(HOME=tmp, USERPROFILE=tmp)
        os.chdir(tmp)
        try:
            offline = AssertionError("Self-check attempted external I/O")
            with patch("socket.create_connection", side_effect=offline), \
                    patch("rdk_auth._wincred", side_effect=offline), \
                    patch("webbrowser.open", side_effect=offline):
                suite = unittest.defaultTestLoader.discover(str(ROOT / "tests"))
                if not suite.countTestCases():
                    print("No skill tests found.", file=sys.stderr)
                    return 1
                passed = unittest.TextTestRunner().run(suite).wasSuccessful()
                if passed:
                    print("PASS dev-rdk-doc-jira-helper (offline)")
                return int(not passed)
        finally:
            os.chdir(cwd)


if __name__ == "__main__":
    sys.exit(main())
