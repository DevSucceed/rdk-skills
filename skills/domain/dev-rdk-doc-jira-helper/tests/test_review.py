"""Exercise local HTML generation with hostile input, grouped rows and a fake Jira."""

import base64
import hashlib
import io
import json
import os
from pathlib import Path
import re
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from unittest.mock import Mock, patch

from rdk_api import Context, JiraError
from rdk_batch import approval, plan
from rdk_input import read_records
from rdk_intake import convert
from rdk_jira import main
from rdk_review import render_html
from test_rules import finding


def data_of(page):
    match = re.search(r'id="data">(.*?)</script>', page, re.S)
    return json.loads(match[1])


class ReviewTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="复查 batch ")
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(tmp.name)
        self.root = Path.cwd()
        self.folder = self.root / "work" / "demo"
        self.folder.mkdir(parents=True)
        self.source = self.folder / "findings.json"
        self.output = self.folder / "report.html"
        self.notes = self.folder / "notes.json"
        self.ctx = Context("tester", {"RDK X3/X5": "401"}, {"DOC-RDKX5-V3.5.0": "501"},
                           "customfield_303", {"Normal": "603", "Major": "602"}, 4096,
                           "https://jira.example.invalid", "101", "202")
        self.client = Mock()
        self.client.get.return_value = {"total": 0, "startAt": 0, "issues": []}
        self.records = [finding(), finding(problem="漏字"), finding(severity="Major")]
        self.source.write_text(json.dumps(self.records), encoding="utf-8")
        self.log = io.StringIO()

    def run_cli(self, *args):
        with redirect_stdout(self.log), redirect_stderr(self.log):
            return main(list(map(str, args)))

    def test_offline_cli_creates_non_overwriting_review_and_preserves_source_numbers(self):
        with patch("rdk_jira.load_server", side_effect=AssertionError), \
                patch("rdk_jira.get_token", side_effect=AssertionError):
            self.assertEqual(self.run_cli("preview", self.source), 0)
            first = self.folder / "preview-01.html"
            rows = data_of(first.read_text(encoding="utf-8"))["items"]
            self.assertEqual([(i["id"], i["sources"]) for i in rows], [(1, [1, 2]), (2, [3])])
            self.assertEqual(self.run_cli("preview", self.source, "--only", 2), 0)
            second = self.folder / "preview-02.html"
            self.assertEqual(data_of(second.read_text(encoding="utf-8"))["items"], [rows[1]])
            old = first.read_bytes()
            self.assertEqual(self.run_cli("preview", self.source, "--out", first), 1)
            self.assertEqual(first.read_bytes(), old)

    def test_report_text_cannot_inject_script_and_only_fixed_script_can_execute(self):
        probe = '</script><script>bad()</script><img src="https://example.invalid/pixel">&'
        items = plan([finding(observed=probe.replace("https://", ""))], self.folder)
        page = render_html(items, None, self.folder, self.output, {"excluded": [probe]})
        self.assertNotIn(probe, page)
        self.assertEqual(data_of(page)["excluded"], [probe])
        self.assertEqual(page.count("</script>"), 2)
        js, = re.findall(r"<script>(.*?)</script>", page, re.S)
        digest = base64.b64encode(hashlib.sha256(js.encode()).digest()).decode()
        self.assertIn("script-src 'sha256-" + digest + "'", page)
        self.assertIn("connect-src 'none'", page)
        self.assertNotRegex(js, r"\.innerHTML\b|\beval\(|\bfetch\(|XMLHttpRequest")

    def test_review_annotations_are_local_only_and_do_not_alter_jira_payload(self):
        info = {"source": "报告第 1、2 条", "evidence": "属于同一页",
                "links": {"可用地址": "https://docs.example.org/en/start"},
                "related": {"MANUAL-7": "已核实为另一版本的问题"}}
        self.notes.write_text(json.dumps({"drafts": {"1": info}, "excluded": ["第 4 条缺少页名"]}))
        items = plan(self.records, self.folder, self.client, self.ctx, only=[1], ledger=self.root)
        code = approval(self.ctx, items)
        page = render_html(items, self.ctx, self.folder, self.output, self.notes)
        data = data_of(page)
        self.assertEqual(data["items"][0]["related"][0]["url"], self.ctx.base + "/browse/MANUAL-7")
        self.assertEqual(data["items"][0]["evidence"], info["evidence"])
        self.assertEqual(data["excluded"], ["第 4 条缺少页名"])
        self.assertNotIn("payload", data["items"][0])
        self.assertNotIn(code, page)
        self.assertNotIn(info["evidence"], str(items[0]["payload"]))
        self.assertEqual(approval(self.ctx, items), code)

    def test_reject_untrusted_links_and_misaligned_annotations(self):
        items = plan(self.records, self.folder)
        for info in ({"links": {"test": "javascript:alert(1)"}},
                     {"links": {"test": "https://foo@example.org/x"}},
                     {"links": {"test": "file:///other.txt"}},
                     {"links": {"test": "https://host\\x"}},
                     {"related": {"OTHER-4": "unrelated"}},
                     {"unrecognized": "value"}):
            with self.subTest(info=info), self.assertRaises((ValueError, JiraError)):
                render_html(items, self.ctx, self.folder, self.output, {"drafts": {"1": info}})
        with self.assertRaises(ValueError):
            render_html(items, None, self.folder, self.output, {"drafts": {"9": {}}})

    def test_screenshot_links_are_relative_and_never_autoload(self):
        name = "证据 #1.png"
        (self.folder / name).write_bytes(b"\x89PNG\r\n\x1a\nnot-a-real-screenshot")
        items = plan([finding(screenshots=[name])], self.folder)
        local = render_html(items, None, self.folder, self.output)
        elsewhere = render_html(items, None, self.folder, self.root / "other.html")
        self.assertIn("%20%231.png", data_of(local)["items"][0]["files"][0]["href"])
        self.assertIsNone(data_of(elsewhere)["items"][0]["files"][0]["href"])
        self.assertNotIn("not-a-real-screenshot", local)
        self.assertNotIn("<img ", local)

    def test_ready_and_excluded_feishu_rows_visible_in_one_review(self):
        good = {"record_id": "recA", "分流": "文档候选", "产品": "X5", "语言": "英文",
                "页面标题": "Boot", "页面链接或来源": "https://docs.example.invalid/en/boot",
                "版本": "3.5.0", "遇到的问题": "标题缺字", "预期结果": "补齐标题", "影响": "文字"}
        rows = [good, dict(good, record_id="recB", 遇到的问题="译名错误"),
                dict(good, record_id="recC", 分流="转平台")]
        src = self.root / "reports.ndjson"
        src.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
        out = self.root / "new"
        convert(src, out)
        data = data_of((out / "preview.html").read_text(encoding="utf-8"))
        self.assertEqual(data["items"][0]["source"], "飞书记录 recA、recB")
        self.assertIn("recC", data["excluded"][0])
        self.assertNotIn("recC", str(data["items"]))

    def test_no_actionable_findings_can_still_be_reviewed_offline(self):
        self.source.write_text("[]")
        self.notes.write_text(json.dumps({"excluded": ["问题 1 缺少页面"]}))
        self.assertEqual(self.run_cli("preview", self.source, "--out", self.output, "--notes", self.notes), 0)
        data = data_of(self.output.read_text(encoding="utf-8"))
        self.assertEqual(data["items"], [])
        self.assertEqual(data["excluded"], ["问题 1 缺少页面"])
        with self.assertRaises(ValueError):
            read_records(self.source)
        with patch("rdk_jira.get_token", side_effect=AssertionError):
            self.assertEqual(self.run_cli("check", self.source, "--no-prompt"), 1)
