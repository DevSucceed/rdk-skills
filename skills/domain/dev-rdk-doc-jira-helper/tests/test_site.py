"""First-use setup, trust boundary and credential reuse without accessing a workstation."""

import io
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from rdk_api import Context
from rdk_auth import target
from rdk_jira import main
from rdk_site import configure, load_server, origin, PAT_PATH


BASE = "https://jira.example.invalid:9443"


class SiteTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "settings" / "server"
        p = patch("rdk_site.SITE_FILE", self.path)
        p.start()
        self.addCleanup(p.stop)
        self.log = io.StringIO()

    def test_origin_pinned_without_network_and_shared_windows_target(self):
        self.assertEqual(origin("HTTPS://ABC.example.invalid:443/"), "https://abc.example.invalid")
        self.assertEqual(configure(BASE + "/"), BASE)
        self.assertEqual(configure(BASE), BASE)
        self.assertEqual(load_server(), BASE)
        self.assertEqual(target(BASE), "rdk-jira:" + BASE + "/MANUAL")
        with self.assertRaises(ValueError):
            configure("https://other.example.invalid")
        self.assertEqual(load_server(), BASE)

    def test_invalid_destination_cannot_override_or_echo_input(self):
        for v in ["http://test", "https://a.example.invalid/dashboard", "https://abc@target",
                  "https://host#abc", "https://host?abc", "https://a.example.invalid:0",
                  "https://host:65536", "https://host\\@elsewhere", "https://a..b", "https://a\n.org"]:
            with self.subTest(v=v), self.assertRaises(ValueError) as e:
                configure(v)
            self.assertNotIn(v, str(e.exception))
        self.assertFalse(self.path.exists())

    def test_no_origin_stops_before_auth(self):
        with patch("rdk_jira.get_token", side_effect=AssertionError), \
                patch("rdk_jira.Jira", side_effect=AssertionError), \
                patch("builtins.input", side_effect=AssertionError), redirect_stderr(self.log):
            self.assertEqual(main(["doctor", "--no-prompt"]), 1)
        self.assertFalse(self.path.exists())

    def test_first_windows_login_writes_only_origin_and_prompts_locally(self):
        ctx = Context("reviewer", {}, {}, "customfield_303", {}, 0, BASE, "101", "202")
        with patch("rdk_jira.sys.platform", "win32"), patch("rdk_jira.sys.stdin") as stdin, \
                patch("builtins.input", return_value=BASE), patch("rdk_jira.webbrowser.open") as browser, \
                patch("rdk_auth.getpass.getpass", return_value="fake-input") as prompt, \
                patch("rdk_jira.discover", return_value=ctx), patch("rdk_jira.save_token") as save, \
                patch("rdk_jira.Jira") as client, redirect_stdout(self.log):
            stdin.isatty.return_value = True
            self.assertEqual(main(["login", "--open-browser"]), 0)
        browser.assert_called_once_with(BASE + PAT_PATH)
        prompt.assert_called_once()
        client.assert_called_once_with("fake-input", BASE)
        save.assert_called_once_with(BASE, "fake-input")
        self.assertEqual(self.path.read_text().strip(), BASE)
        self.assertNotIn("fake-input", self.log.getvalue())

    def test_noninteractive_login_never_opens_browser(self):
        with patch("rdk_jira.sys.platform", "win32"), patch("rdk_jira.sys.stdin") as stdin, \
                patch("rdk_jira.webbrowser.open", side_effect=AssertionError), redirect_stderr(self.log):
            stdin.isatty.return_value = False
            self.assertEqual(main(["login", "--open-browser"]), 1)
        self.assertFalse(self.path.exists())
