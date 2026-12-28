"""Exercise the staged workflow with a fake Jira and temporary local files."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

from rdk_api import Context, JiraError
from rdk_batch import _digest, approval, plan, submit, verify
from rdk_input import read_records
from rdk_jira import main, render


EXAMPLE = Path(__file__).resolve().parent / "fixtures" / "findings.md"
PNG = b"\x89PNG\r\n\x1a\nimage"


class BatchTests(unittest.TestCase):
    def setUp(self):
        for name in ("rdk_jira.load_server", "rdk_jira.login_server"):
            p = patch(name, return_value="https://jira.example.invalid")
            p.start()
            self.addCleanup(p.stop)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.ledger = self.root / "ledger"
        self.stdout = io.StringIO()
        redirect = redirect_stdout(self.stdout)
        redirect.__enter__()
        self.addCleanup(redirect.__exit__, None, None, None)
        self.context = Context("me", {"RDK X3/X5": "401", "TROS 手册": "403"},
                               {"DOC-RDKX5-V3.5.0": "501", "RDK S600": "504"},
                               "customfield_303",
                               {"Normal": "603", "Major": "602", "Minor": "604"}, 10000,
                               "https://jira.example.invalid", "101", "202")
        self.jira = Mock()
        self.jira.get.return_value = {"total": 0, "startAt": 0, "issues": []}
        self.jira.create.side_effect = ["MANUAL-11", "MANUAL-12", "MANUAL-13"]
        self.rows = read_records(EXAMPLE)
        for row in self.rows:
            row["url"] = row["url"].replace(".invalid", ".org")

    def check(self, only=None):
        return plan(self.rows, self.root, self.jira, self.context, only, self.ledger)

    def send(self, items, code=None):
        submit(self.jira, self.context, items, self.root,
               code or approval(self.context, items), self.ledger)

    def test_offline_cli_outputs_review_without_token(self):
        out = self.root / "review.md"
        with patch("rdk_jira.get_token") as token, patch("rdk_jira.Jira") as client:
            self.assertEqual(main(["preview", str(EXAMPLE), "--out", str(out)]), 0)
        client.assert_not_called()
        token.assert_not_called()
        text = out.read_text(encoding="utf-8")
        self.assertEqual(text.count("【截图】"), 3)
        self.assertIn("示例地址不能提交", text)
        self.assertIn("【建议】", text)
        self.assertNotIn("Review code", text)

    def test_login_saves_only_after_successful_discovery(self):
        with patch("rdk_jira.prompt_token", return_value="fake-pat"), \
                patch("rdk_jira.Jira"), patch("rdk_jira.discover") as query, \
                patch("rdk_jira.save_token") as save, patch("sys.stderr", self.stdout):
            query.side_effect = JiraError("no permission")
            self.assertEqual(main(["login"]), 1)
            save.assert_not_called()
            query.side_effect = None
            query.return_value = self.context
            self.assertEqual(main(["login"]), 0)
            save.assert_called_once_with("https://jira.example.invalid", "fake-pat")
        self.assertNotIn("fake-pat", self.stdout.getvalue())

    def test_check_and_submit_cli(self):
        path = self.root / "findings.json"
        path.write_text(json.dumps(self.rows), encoding="utf-8")
        real_plan = self.check([2])
        code = approval(self.context, real_plan)
        args = [str(path), "--only", "2"]
        with patch("rdk_jira.get_token", return_value="mock"), patch("rdk_jira.Jira", return_value=self.jira), \
                patch("rdk_jira.discover", return_value=self.context), \
                patch("rdk_jira.submit", side_effect=lambda *a: submit(*a, ledger=self.ledger)):
            self.assertEqual(main(["check", *args]), 0)
            self.assertIn(code, self.stdout.getvalue())
            self.jira.create.assert_not_called()
            self.assertEqual(main(["submit", *args, "--confirm", code]), 0)
        self.jira.create.assert_called_once_with(real_plan[0]["payload"])
        self.assertIn("https://jira.example.invalid/browse/MANUAL-11", self.stdout.getvalue())

    def test_no_demo_submissions(self):
        self.rows = read_records(EXAMPLE)
        items = self.check()
        self.jira.get.assert_not_called()
        with self.assertRaisesRegex(ValueError, "Example"):
            self.send(items)
        self.jira.create.assert_not_called()

    def test_batch_receipts_prevent_repeats_and_subset_numbers_are_stable(self):
        items = self.check([1, 3])
        self.assertEqual([i["index"] for i in items], [1, 3])
        self.assertFalse(self.ledger.exists())
        self.send(items)
        replay = self.check()
        self.assertEqual([i["action"] for i in replay], ["done", "create", "done"])
        self.send(replay)
        self.assertEqual(self.jira.create.call_count, 3)
        self.assertTrue(all(i["action"] == "done" for i in self.check()))
        with self.assertRaisesRegex(ValueError, "draft numbers"):
            self.check([4])

    def test_changed_data_or_account_or_match_invalidates_approval(self):
        self.rows[0]["screenshots"] = ["图.png"]
        screen = self.root / "图.png"
        screen.write_bytes(PNG)
        code = approval(self.context, self.check())
        screen.write_bytes(PNG + b"2")
        with self.assertRaisesRegex(ValueError, "mismatch"):
            self.send(self.check(), code)
        screen.write_bytes(PNG)
        self.context.user = "other"
        with self.assertRaisesRegex(ValueError, "mismatch"):
            self.send(self.check(), code)
        self.context.user = "me"
        self.rows[0]["expected"] = "新说明"
        with self.assertRaisesRegex(ValueError, "mismatch"):
            self.send(self.check(), code)
        self.jira.create.assert_not_called()

    def test_existing_jira_and_possible_matches(self):
        draft = self.check([1])[0]["draft"]
        code = approval(self.context, self.check())
        self.jira.get.return_value = {"total": 1, "startAt": 0, "issues": [
            {"key": "MANUAL-91", "fields": draft}]}
        items = self.check()
        self.assertEqual([i["action"] for i in items], ["duplicate", "create", "create"])
        self.assertIn("请核对疑似重复项", render(items, self.context))
        with self.assertRaisesRegex(ValueError, "mismatch"):
            self.send(items, code)
        self.send(items)
        self.assertEqual(self.jira.create.call_count, 2)
        self.jira.attach.assert_not_called()

    def test_unknown_create_outcome_and_rejected_create(self):
        self.jira.create.side_effect = JiraError("Invalid", 400)
        with self.assertRaisesRegex(JiraError, "Invalid"):
            self.send(self.check())
        self.jira.create.side_effect = JiraError("Timeout")
        with self.assertRaisesRegex(JiraError, "Unknown create"):
            self.send(self.check())
        with self.assertRaisesRegex(JiraError, "Unknown prior"):
            self.check()
        self.assertEqual(self.jira.create.call_count, 2)

    def test_resume_only_missing_uploads(self):
        self.rows = self.rows[:1]
        self.rows[0]["screenshots"] = ["图.png", "image.png"]
        (self.root / "图.png").write_bytes(PNG)
        (self.root / "image.png").write_bytes(PNG + b"2")
        self.jira.attach.side_effect = [None, JiraError("Upload failed"), None]
        items = self.check()
        with self.assertRaisesRegex(JiraError, "Upload failed"):
            self.send(items)
        first, second = items[0]["files"]
        self.jira.get.return_value = {"fields": {"summary": items[0]["draft"]["summary"],
            "attachment": [{"filename": first["name"], "size": first["size"]}]}}
        replay = self.check()
        self.assertEqual(replay[0]["action"], "resume")
        self.assertEqual(replay[0]["remaining"], [second])
        self.send(replay)
        self.jira.create.assert_called_once()
        self.jira.attach.assert_called_with("MANUAL-11", second["name"], PNG + b"2")
        self.assertEqual(self.jira.attach.call_count, 3)
        self.assertEqual(self.check()[0]["action"], "done")

    def test_newly_missing_uploads_are_not_silently_added_after_review(self):
        self.rows = self.rows[:1]
        self.rows[0]["screenshots"] = ["one.png", "two.png"]
        for name in self.rows[0]["screenshots"]:
            (self.root / name).write_bytes(PNG + name.encode())
        self.jira.attach.side_effect = [None, JiraError("Interrupted")]
        items = self.check()
        with self.assertRaises(JiraError):
            self.send(items)
        photo = items[0]["files"][0]
        fields = {"summary": items[0]["draft"]["summary"],
                  "attachment": [{"filename": photo["name"], "size": photo["size"]}]}
        self.jira.get.return_value = {"fields": fields}
        resume = self.check()
        fields["attachment"] = []
        with self.assertRaisesRegex(JiraError, "Attachment list changed"):
            self.send(resume)
        self.assertEqual(self.jira.attach.call_count, 2)
        self.jira.create.assert_called_once()

    def test_verify_readback_and_replay_are_read_only(self):
        item, = self.check([1])
        self.send([item])
        key = "MANUAL-11"
        before = list(self.ledger.iterdir())[0].read_bytes()
        fields = dict(item["payload"]["fields"], reporter={"name": "me"})
        fields["description"] = fields["description"].replace("\n", "\r\n")
        self.jira.get.return_value = {"key": key, "fields": fields}
        verified = verify(self.rows, self.root, self.jira, self.context, [1], self.ledger)
        self.assertEqual(verified[0]["action"], "verified")
        self.assertIn("Verified https://jira.example.invalid/browse/MANUAL-11", self.stdout.getvalue())
        self.assertEqual(self.check([1])[0]["action"], "done")
        self.assertEqual(list(self.ledger.iterdir())[0].read_bytes(), before)
        self.jira.create.assert_called_once()
        self.jira.attach.assert_not_called()

    def test_verify_detects_wrong_server_data_user_and_files(self):
        self.rows[0]["screenshots"] = ["proof.png"]
        (self.root / "proof.png").write_bytes(PNG)
        item, = self.check([1])
        self.send([item])
        photo = item["files"][0]
        fields = dict(item["payload"]["fields"], reporter={"name": "me"},
                      attachment=[{"filename": photo["name"], "size": photo["size"]}])
        self.jira.get.return_value = {"key": "MANUAL-11", "fields": fields}
        verify(self.rows, self.root, self.jira, self.context, [1], self.ledger)
        for name, change in {"reporter": {"name": "other"}, "summary": "changed",
                             "project": {"id": "9"}, "versions": [], "attachment": [],
                             "customfield_303": {"id": "9"}}.items():
            self.jira.get.return_value = {"key": "MANUAL-11", "fields": {**fields, name: change}}
            with self.subTest(name=name), self.assertRaisesRegex(JiraError, "mismatch"):
                verify(self.rows, self.root, self.jira, self.context, [1], self.ledger)
        self.jira.create.assert_called_once()
        self.jira.attach.assert_called_once()

    def test_verify_no_receipt_or_demo_never_queries_issue(self):
        for records in [self.rows, read_records(EXAMPLE)]:
            with self.assertRaises(JiraError):
                verify(records, self.root, self.jira, self.context, [1], self.ledger)
        self.jira.get.assert_not_called()
        self.jira.create.assert_not_called()

    def test_receipts_and_review_are_bound_to_site(self):
        items = self.check([1])
        code = approval(self.context, items)
        self.send(items)
        self.context.base = "https://different.example.invalid"
        other = self.check([1])
        self.assertEqual(other[0]["action"], "create")
        self.assertNotEqual(other[0]["id"], items[0]["id"])
        with self.assertRaisesRegex(ValueError, "mismatch"):
            self.send(other, code)
        self.jira.create.assert_called_once()

    def test_unscoped_receipt_requires_manual_reconciliation(self):
        item, = self.check([1])
        old = _digest([item["payload"], []])
        self.ledger.mkdir()
        receipt = self.ledger / (old + ".json")
        receipt.write_text('{"key":"MANUAL-11","done":true}')
        with self.assertRaisesRegex(JiraError, "older unscoped"):
            self.check([1])
        self.jira.create.assert_not_called()
        self.assertTrue(receipt.exists())

    def test_validate_all_before_sending(self):
        (self.root / "fake.png").write_bytes(b"secret")
        for name in ("fake.png", "../pic.png", r"C:\folder\file.png", "info.txt", "//server/pic.jpg"):
            self.rows[-1]["screenshots"] = [name]
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.send(self.check())
        (self.root / "real.png").write_bytes(PNG)
        self.rows[-1]["screenshots"] = ["real.png"]
        for limit in (0, 1):
            self.context.upload_limit = limit
            with self.assertRaises(ValueError):
                self.send(self.check())
        self.jira.create.assert_not_called()
        self.jira.attach.assert_not_called()


if __name__ == "__main__":
    unittest.main()
