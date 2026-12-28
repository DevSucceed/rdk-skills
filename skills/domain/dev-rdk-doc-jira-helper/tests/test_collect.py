import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import rdk_collect


URL = "https://demo.feishu.cn/base/Abcd?table=tblA"
VIEW = URL + "&view=vewB"
INFO = dict(base_token="Abcd", table_id="tblA", block_type="table", view_id="vewB")
ROW = {"产品": ["X5"], "页面标题": "Boot", "页面链接或来源": "https://example.invalid/en/boot",
       "版本": "3.5.0", "语言": ["英文"], "遇到的问题": "标题缺字", "预期结果": "补齐标题",
       "影响": ["文字"], "分流": ["文档候选"]}


def manifest(count, view=True, **options):
    scope = "view_filtered_records" if view else "all_records"
    return dict(base_token="Abcd", table_id="tblA", records_count=count,
                query_context={"record_scope": scope}, rev=8, has_more=False,
                columns=dict.fromkeys(rdk_collect.EXPORT_FIELDS)) | options


class CollectTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(tmp.name)
        self.dest = Path("work/batch")
        self.pages = []
        self.calls = []
        self.info = INFO.copy()
        self.schema = [{"name": n, "type": "text"} for n in rdk_collect.EXPORT_FIELDS]
        self.which = patch("rdk_collect.shutil.which",
                           side_effect=lambda name: None if name.endswith(".cmd") else "fake-lark-cli")
        self.which.start()
        self.addCleanup(self.which.stop)
        self.mock = patch("rdk_collect.subprocess.run", side_effect=self.fake)
        self.mock.start()
        self.addCleanup(self.mock.stop)

    def fake(self, cmd, cwd, **kwargs):
        self.calls.append(cmd)
        self.assertEqual(cmd[3:5], ["--as", "user"])
        self.assertIn(cmd[2], {"+url-resolve", "+field-list", "+record-list"})
        if cmd[2] == "+url-resolve":
            payload = dict(ok=True, identity="user", data=self.info)
        elif cmd[2] == "+field-list":
            self.assertEqual(cmd[cmd.index("--table-id") + 1], "tblA")
            payload = dict(ok=True, identity="user", data={"fields": self.schema})
        else:
            payload, rows = self.pages.pop(0)
            output = cmd[cmd.index("--output") + 1]
            self.assertTrue(output.startswith("./"))
            (cwd / output).write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf8")
        return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps(payload), stderr="")

    def test_paging_user_scope_and_offline_review(self):
        self.pages = [(manifest(1, has_more=True, next_offset=7), [dict(ROW, record_id="rec1")]),
                      (manifest(1), [dict(ROW, record_id="rec2", 分流=["待整理"])])]
        with patch("rdk_jira.get_token", side_effect=AssertionError("Jira is out of scope")):
            result = rdk_collect.collect(VIEW, self.dest)
        self.assertIn("指定视图内共 2 条记录，纳入 1 条", result)
        self.assertEqual(len(self.calls), 4)
        for cmd, offset in zip(self.calls[2:], ("0", "7"), strict=True):
            self.assertEqual(cmd[cmd.index("--offset") + 1], offset)
            self.assertEqual(cmd[cmd.index("--view-id") + 1], "vewB")
            self.assertEqual(cmd.count("--field-id"), 15)
            self.assertIn("新单链接", cmd)
            self.assertNotIn("对应检查项", cmd)
        self.assertEqual(len((self.dest / "source.ndjson").read_text(encoding="utf8").splitlines()), 2)
        self.assertTrue((self.dest / "preview.md").is_file())
        self.assertIn("rec2", (self.dest / "triage.md").read_text(encoding="utf8"))
        self.assertEqual(list(Path("work").iterdir()), [self.dest])

    def test_optional_linked_checklist_and_three_field_report(self):
        self.schema.extend([{"name": "对应检查项", "type": "link"}, {"name": "记录人", "type": "user"}])
        columns = {k: {"field_type": "text"} for k in rdk_collect.EXPORT_FIELDS}
        columns["对应检查项"] = {"field_type": "link", "physical_type": "array<struct<id string>>"}
        row = dict.fromkeys(columns) | {"record_id": "rec01", "遇到的问题": "下载失败", "产品": ["S600"],
                                        "页面链接或来源": "手册第一节", "对应检查项": [{"id": "recTask"}]}
        self.pages = [(manifest(1, columns=columns), [row])]
        self.assertIn("共 1 条记录，纳入 0 条", rdk_collect.collect(VIEW, self.dest))
        self.assertIn("对应检查项", self.calls[-1])
        self.assertNotIn("记录人", self.calls[-1])
        self.assertEqual(self.calls[-1].count("--field-id"), 16)
        out = (self.dest / "triage.md").read_text(encoding="utf8")
        for expected in ["待整理（1）", "recTask", "手册第一节", "下载失败"]:
            self.assertIn(expected, out)
        self.assertFalse((self.dest / "preview.md").exists())

    def test_missing_existing_issue_guard_not_silently_dropped(self):
        self.schema = [f for f in self.schema if f["name"] != "已有工单"]
        with self.assertRaisesRegex(ValueError, "已有工单"):
            rdk_collect.collect(VIEW, self.dest)
        self.assertNotIn("+record-list", [c[2] for c in self.calls])
        self.assertFalse(self.dest.exists())

    def test_empty_table(self):
        self.pages = [(manifest(0, view=False, columns={}), [])]
        self.assertIn("指定表内共 0 条", rdk_collect.collect(URL, self.dest))
        self.assertNotIn("--view-id", self.calls[-1])
        self.assertEqual((self.dest / "source.ndjson").stat().st_size, 0)

    def test_rejects_truncated_or_changing_source(self):
        a, b = [dict(ROW, record_id="rec1")], [dict(ROW, record_id="rec2")]
        for pages in [
            [(manifest(1, has_more=True), a)],
            [(manifest(1, has_more=None), a)],
            [(manifest(1, columns={}), a)],
            [(manifest(1, view=False), a)],
            [(manifest(2), a)],
            [(manifest(1, has_more=True, next_offset=1), a), (manifest(1, rev=9), b)],
            [(manifest(1, has_more=True, next_offset=1), a), (manifest(1), a)],
        ]:
            self.pages = list(pages)
            with self.assertRaises(ValueError):
                rdk_collect.collect(VIEW, self.dest)
            self.assertFalse(self.dest.exists())

    def test_rejects_wrong_scope_and_existing_batch(self):
        for url in ["http://evil.invalid/", URL + "&record=rec1", URL + "&view=", URL + "&table=tbl2"]:
            with self.assertRaises(ValueError):
                rdk_collect.collect(url, self.dest)
        self.dest.mkdir(parents=True)
        with self.assertRaises(ValueError):
            rdk_collect.collect(VIEW, self.dest)
        with self.assertRaises(ValueError):
            rdk_collect.collect(VIEW, Path("outside"))
        self.assertFalse(self.calls)
        self.info["table_id"] = "tblWrong"
        with self.assertRaises(ValueError):
            rdk_collect.collect(VIEW, Path("work/other"))
        self.assertEqual(len(self.calls), 1)
