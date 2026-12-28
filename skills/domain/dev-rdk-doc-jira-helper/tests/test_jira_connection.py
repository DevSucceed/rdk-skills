"""Exercise PAT setup and the MANUAL role validator with fake credentials and transport."""

import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch
from urllib.error import HTTPError

from rdk_api import Context, Jira, JiraError
from rdk_jira import main


class ConnectionTests(unittest.TestCase):
    def setUp(self):
        for name in ("rdk_jira.load_server", "rdk_jira.login_server"):
            p = patch(name, return_value="https://jira.example.invalid")
            p.start()
            self.addCleanup(p.stop)
        def mock(target, **kwargs):
            p = patch(target, **kwargs)
            self.addCleanup(p.stop)
            return p.start()

        self.env = mock("rdk_auth.os.environ", new={})
        self.saved = mock("rdk_auth._saved_token", return_value=None)
        self.prompt = mock("rdk_auth.getpass.getpass", side_effect=AssertionError("Unexpected prompt"))
        self.save = mock("rdk_jira.save_token")
        self.request = mock("rdk_api.build_opener").return_value.open
        self.output = io.StringIO()

    def run_cli(self, *args):
        with redirect_stdout(self.output), redirect_stderr(self.output):
            return main(args)

    def test_noninteractive_without_credentials_never_prompts_or_connects(self):
        with patch("rdk_jira.read_records", return_value=[]):
            for args in [("doctor",), ("check", "demo.json"), ("submit", "demo.json", "--confirm", "test")]:
                with self.subTest(command=args[0]):
                    self.assertEqual(self.run_cli(*args, "--no-prompt"), 1)
        self.assertIn("connect-jira.cmd", self.output.getvalue())
        self.prompt.assert_not_called()
        self.request.assert_not_called()
        self.save.assert_not_called()

    def test_doctor_and_login_distinguish_role_check_from_authentication(self):
        self.saved.return_value = "test-token"
        ctx = Context("dev-user", {}, {}, "customfield_303", {}, 0, "https://jira.example.invalid", "101", "202")
        with patch("rdk_jira.discover", return_value=ctx), patch("rdk_jira.prompt_token", return_value="test-token"):
            self.assertEqual(self.run_cli("doctor", "--no-prompt"), 0)
            self.save.assert_not_called()
            self.assertEqual(self.run_cli("login"), 0)
        self.save.assert_called_once_with("https://jira.example.invalid", "test-token")
        self.assertEqual(self.output.getvalue().count("无法确认 Bug 角色权限"), 2)
        self.assertNotIn("test-token", self.output.getvalue())
        self.request.assert_not_called()

    def test_expired_pat_explains_renewal(self):
        self.env["JIRA_PAT"] = "test-token"
        self.request.side_effect = HTTPError("url", 401, "Denied", {}, io.BytesIO(b"test-token"))
        self.assertEqual(self.run_cli("doctor", "--no-prompt"), 1)
        self.request.assert_called_once()
        self.saved.assert_not_called()
        self.assertIn("JIRA_PAT", self.output.getvalue())
        self.assertIn("connect-jira.cmd", self.output.getvalue())
        self.assertNotIn("test-token", self.output.getvalue())

    def test_rejected_bug_is_not_retried_or_reclassified(self):
        msg = 'You have no permissoin to create bug'
        for message in [msg, msg.replace("permissoin", "permission"), "Invalid field"]:
            self.request.reset_mock()
            body = json.dumps({"errorMessages": [message], "errors": {"field": "test-token"}}).encode()
            self.request.side_effect = HTTPError("url", 400, "Rejected", {}, io.BytesIO(body))
            with self.assertRaises(JiraError) as caught:
                Jira("test-token", "https://jira.example.invalid").create({"fields": {"issuetype": {"id": "202"}}})
            self.assertEqual(caught.exception.status, 400)
            self.assertEqual("角色权限" in str(caught.exception), message != "Invalid field")
            self.assertNotIn("test-token", str(caught.exception))
            self.request.assert_called_once()


if __name__ == "__main__":
    unittest.main()
