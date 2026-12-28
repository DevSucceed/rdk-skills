"""Offline coverage for separate findings affecting more than one release."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from rdk_api import Context, JiraError
from rdk_batch import approval, plan
from rdk_input import read_records
from rdk_jira import render
from rdk_rules import build_drafts


FIRST = "DOC-RDKS100-V4.0.5"
OTHER = "DOC-RDKS100-V4.1.0"
ROW = dict(product="RDK S100", language="英文", page="Developer Kit", version="4.0.5",
           url="https://docs.example.org/s100/kit", problem="缺少配件说明",
           observed="未注明配件是否随附", expected="标注是否随附")


class VersionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.ctx = Context("tester", {"RDK S100/S600": "402"}, {FIRST: "502", OTHER: "503"},
                           "customfield_303", {"Normal": "603"}, 100, "https://jira.example.invalid", "101", "202")

    def rows(self, *records):
        file = self.root / "input.json"
        file.write_text(json.dumps(records), encoding="utf-8")
        return read_records(file)

    def test_separate_drafts_send_both_versions(self):
        row = dict(ROW, extra_versions=["4.1.0"], separate=True)
        records = self.rows(row, dict(row, problem="图例不全"))
        jira = Mock()
        jira.get.return_value = {"startAt": 0, "total": 0, "issues": []}
        items = plan(records, self.root, jira, self.ctx, ledger=self.root / "ledger")
        self.assertEqual(len(items), 2)
        for item in items:
            self.assertEqual(item["payload"]["fields"]["versions"], [{"id": "502"}, {"id": "503"}])
        self.assertEqual(render(items, self.ctx).count(FIRST + "、" + OTHER), 2)
        self.assertNotEqual(approval(self.ctx, items), approval(self.ctx, plan(
            [dict(r, extra_versions=[]) for r in records], self.root, jira, self.ctx, ledger=self.root / "ledger")))

    def test_group_only_matching_releases_unless_separate(self):
        row = dict(ROW, extra_versions=["4.1.0"])
        self.assertEqual(len(build_drafts([ROW, row, dict(row, problem="图例不全")])), 2)
        self.assertEqual(len(build_drafts([ROW, dict(ROW, separate=True), ROW])), 2)
        one, = build_drafts([ROW])
        self.assertNotIn("extra_versions", one)
        self.assertEqual(self.ctx.payload(one)["fields"]["versions"], [{"id": "502"}])
        self.assertEqual(build_drafts([dict(ROW, separate=False, extra_versions=[])]), [one])

    def test_related_links_are_only_in_the_page_line(self):
        link = "https://example.org/driver#usage"
        draft, = build_drafts(self.rows(dict(ROW, related_urls=[link, link])))
        lines = draft["description"].splitlines()
        self.assertEqual(len(lines), 4)
        self.assertEqual(lines[0].count(link), 1)
        self.assertNotIn(link, draft["summary"])
        self.assertNotIn(link, "".join(lines[1:]))
        for value in ("secret", ["https://user:pass@example.org"], ["file:///C:/hi"]):
            with self.assertRaises(ValueError):
                build_drafts(self.rows(dict(ROW, related_urls=value)))

    def test_multiple_releases_require_exact_distinct_matches(self):
        row = dict(ROW, extra_versions=["4.1.0"])
        for available in ([FIRST], [OTHER], [FIRST, "DOC-RDKS600-V4.1.0"]):
            with self.subTest(available=available), self.assertRaises(ValueError):
                build_drafts([row], available)
        for changes in (dict(extra_versions=["4.0.5"]), dict(extra_versions=["4.1.0", "V4.1.0"]),
                        dict(extra_versions=["DOC-RDKS600-V5.1.1"]), dict(version="unversioned"),
                        dict(extra_versions="4.1.0"), dict(extra_versions=[4.1]), dict(separate="true")):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                build_drafts(self.rows({**row, **changes}))
        draft, = build_drafts([row])
        del self.ctx.versions[OTHER]
        with self.assertRaises(JiraError):
            self.ctx.payload(draft)
