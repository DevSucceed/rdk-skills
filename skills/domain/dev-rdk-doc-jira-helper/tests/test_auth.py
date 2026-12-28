"""No test may use the real credential store, token environment or prompt."""

import ctypes as ct
import getpass
import unittest
from unittest.mock import patch

import rdk_auth as auth


BASE = "https://jira.example.invalid:9443"
TARGET = "rdk-jira:https://jira.example.invalid:9443/MANUAL"


class AuthTests(unittest.TestCase):
    def setUp(self):
        def mock(*args, **kwargs):
            p = patch(*args, **kwargs)
            self.addCleanup(p.stop)
            return p.start()

        self.api = mock("rdk_auth._wincred").return_value
        self.prompt = mock("rdk_auth.getpass.getpass", return_value="input-key")
        self.stdin = mock("rdk_auth.sys.stdin")
        self.stdin.isatty.return_value = True
        self.env = mock("rdk_auth.os.environ", {})
        mock("rdk_auth.sys.platform", "win32")
        self.last_error = mock("rdk_auth.ct.get_last_error", return_value=1168, create=True)

    def test_environment_takes_precedence(self):
        self.env["JIRA_PAT"] = "env-key"
        self.assertEqual(auth.get_token(BASE), "env-key")
        self.api.CredReadW.assert_not_called()
        self.prompt.assert_not_called()

    def test_single_scope_and_utf16(self):
        data = "xyz123-==".encode("utf-16-le")
        buf = ct.create_string_buffer(data)
        item = auth._Credential(CredentialBlobSize=len(data), CredentialBlob=ct.addressof(buf))

        def read(name, kind, flags, result):
            self.assertEqual((name, kind, flags), (TARGET, 1, 0))
            ct.cast(result, ct.POINTER(ct.POINTER(auth._Credential)))[0] = ct.pointer(item)
            return True

        def write(ptr, flags):
            cred = ct.cast(ptr, ct.POINTER(auth._Credential)).contents
            self.assertEqual((cred.TargetName, cred.Type, cred.Persist, flags), (TARGET, 1, 2, 0))
            self.assertEqual(ct.string_at(cred.CredentialBlob, cred.CredentialBlobSize), data)
            return True

        self.api.CredReadW.side_effect = read
        self.api.CredWriteW.side_effect = write
        self.assertEqual(auth.get_token(BASE), "xyz123-==")
        self.api.CredFree.assert_called_once()
        self.api.CredWriteW.assert_not_called()
        auth.save_token(BASE, "xyz123-==")
        self.api.CredWriteW.assert_called_once()
        self.api.CredDeleteW.assert_not_called()
        auth.forget_token(BASE)
        self.api.CredDeleteW.assert_called_once_with(TARGET, 1, 0)
        self.prompt.assert_not_called()

    def test_missing_saved_token_only_prompts(self):
        self.api.CredReadW.return_value = False
        self.assertEqual(auth.get_token(BASE), "input-key")
        self.prompt.assert_called_once()
        self.api.CredWriteW.assert_not_called()
        self.api.CredDeleteW.assert_not_called()

    def test_cannot_echo_or_use_redirected_input(self):
        self.stdin.isatty.return_value = False
        with self.assertRaisesRegex(ValueError, "JIRA_PAT"):
            auth.prompt_token(BASE)
        self.prompt.assert_not_called()
        self.stdin.isatty.return_value = True
        self.prompt.side_effect = getpass.GetPassWarning()
        with self.assertRaisesRegex(ValueError, "securely"):
            auth.prompt_token(BASE)

    def test_invalid_input_never_echoed_or_written(self):
        self.env["JIRA_PAT"] = "secret\r\nx-foo"
        with self.assertRaises(ValueError) as error:
            auth.get_token(BASE)
        self.assertNotIn("secret", str(error.exception))
        with self.assertRaises(ValueError):
            auth.save_token(BASE, "")
        self.api.CredWriteW.assert_not_called()

    def test_forget_missing_is_idempotent(self):
        self.api.CredDeleteW.return_value = False
        auth.forget_token(BASE)
        self.api.CredDeleteW.assert_called_once_with(TARGET, 1, 0)


if __name__ == "__main__":
    unittest.main()
