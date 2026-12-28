import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import rdk_intake
from rdk_batch import plan
from rdk_input import read_records
from rdk_jira import render


ROW = {"产品": ["X5"], "语言": ["英文"], "页面标题": "System Burning",
       "页面链接或来源": "https://example.invalid/en/boot#download", "版本": "3.5.0",
       "复现步骤": "点击下载", "遇到的问题": "按钮返回首页", "预期结果": "进入镜像列表",
       "影响": ["可绕行"], "检查编号": "X5-D2-1", "分流": ["文档候选"],
       "已有工单": [], "截图或录屏": [], "地区与环境": "德国，Chrome"}


class IntakeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.src, self.dest, self.history = base / "rows.ndjson", base / "batch", base / "old.json"

    def export(self, *rows):
        self.src.write_text("".join(json.dumps(dict(ROW, record_id=f"rec{i}") | r,
                                                  ensure_ascii=False) + "\n"
                                    for i, r in enumerate(rows, 1)), encoding="utf-8-sig")

    def run_import(self, with_history=False):
        with patch("rdk_jira.get_token", side_effect=AssertionError("offline only")), \
                patch("rdk_api.Jira.get", side_effect=AssertionError("offline only")):
            rdk_intake.convert(self.src, self.dest, self.history if with_history else None)
        self.findings = json.loads((self.dest / "findings.json").read_text(encoding="utf8"))
        return (self.dest / "triage.md").read_text(encoding="utf8")

    def test_grouped_preview_matches_jira_cli_no_attachments(self):
        self.export({"截图或录屏": [{"name": "../../private.png", "token": "hidden"}]},
                    {"遇到的问题": "固件链接失效", "影响": ["关键命令或资源失效"]},
                    {"遇到的问题": "缺少文件大小", "页面链接或来源": "https://example.invalid/en/boot#size"})
        out = self.run_import()
        self.assertIn("附件待人工核对", out)
        self.assertNotIn("private.png", out)
        self.assertNotIn("hidden", out)
        self.assertNotIn("screenshots", self.findings[0])
        self.assertIn("德国，Chrome", self.findings[0]["observed"])
        self.assertEqual([f["severity"] for f in self.findings], ["Normal", "Major", "Normal"])
        self.assertIn("草稿 1 · findings 第 3 条 · rec3 · X5-D2-1", out)
        self.assertIn("草稿 2 · findings 第 2 条 · rec2", out)
        records = read_records(self.dest / "findings.json")
        self.assertEqual(render(plan(records, self.dest)), (self.dest / "preview.md").read_text(encoding="utf8"))

    def test_manual_review_and_existing_ticket_precede_routing(self):
        self.export({"分流": []}, {"分流": ["暂缓"]}, {"分流": ["转平台"]},
                    {"分流": ["转产品"]}, {"分流": ["转社区"]}, {"已有工单": [{"id": "recABC"}]},
                    {"产品": ["S100P"]}, {"产品": ["X7 系列"]}, {"语言": []},
                    {"遇到的问题": "缺操作截图", "版本": None, "页面标题": None},
                    {"页面链接或来源": "线下培训材料"}, {"分流": ["未知"]},
                    {"页面链接或来源": "https://user:secret@example.invalid/login"})
        out = self.run_import()
        self.assertEqual(self.findings, [])
        self.assertFalse((self.dest / "preview.md").exists())
        for expected in ["待整理（2）", "暂缓", "转平台", "转产品", "转社区", "已有单", "所属手册",
                         "语言", "页面标题、版本", "rec13", "待补充（6）"]:
            self.assertIn(expected, out)
        self.assertNotIn("secret", out)

    def test_module_and_explicit_multiple_versions(self):
        self.export({"产品": ["X5 Module"], "页面标题": None,
                     "页面链接或来源": "[Boot](https://example.invalid/en/install)", "影响": ["文字"]},
                    {"产品": ["S100"], "版本": "4.0.5、4.1.0", "影响": ["阻断"]})
        self.run_import()
        self.assertTrue(self.findings[0]["module"])
        self.assertEqual(self.findings[0]["page"], "Boot")
        self.assertEqual(self.findings[1]["extra_versions"], ["4.1.0"])
        preview = (self.dest / "preview.md").read_text(encoding="utf8")
        for term in ("DOC-RDKX5-MD-V3.5.0", "DOC-RDKS100-V4.0.5、DOC-RDKS100-V4.1.0", "Minor", "Block"):
            self.assertIn(term, preview)

    def test_all_routes_keep_source_context_and_multiline_notes(self):
        routes = [None, [], [" "], ["转平台"], ["转产品"], ["转社区"], ["暂缓"], ["已有单"],
                  ["排除"], ["待补充"], ["待核实"], ["文档候选"]]
        self.export(*[{"分流": route, "遇到的问题": "下载失败\n# 错误  404", "截图或录屏": [{"token": "hidden"}]}
                      for route in routes])
        out = self.run_import()
        self.assertIn("待整理（3）", out)
        for expected in ["德国，Chrome", "X5-D2-1", "下载失败\n    # 错误  404", "点击下载", "进入镜像列表",
                         "https://example.invalid/en/boot#download", "附件待人工核对"]:
            self.assertEqual(out.count(expected), len(routes))
        self.assertNotIn("hidden", out)
        self.assertEqual(len(self.findings), 1)

    def test_linked_checks_require_one_unambiguous_current_display_name(self):
        entry = {"id": "recTask", "text": "UX-X5-11 · 复制命令", "token": "hidden"}
        self.export({"检查编号": None, "对应检查项": [entry]},
                    {"检查编号": None, "产品": ["S100/S100P"],
                     "对应检查项": [{"record_id": "recABC", "name": "UX-S100-11 · 复制命令"}]},
                    {"检查编号": "X5-11", "对应检查项": [entry]},
                    {"检查编号": "", "对应检查项": [entry, {"id": "recOther"}]},
                    {"检查编号": "", "对应检查项": [{"id": "recOld", "name": "X5-11 · 设备"}]},
                    {"检查编号": "", "对应检查项": [{"id": "recTask", "text": "UX-S600-13 · 模型"}]},
                    {"检查编号": "", "对应检查项": [{"id": "recTask"}], "已有工单": [{"id": "recOldTicket"}]},
                    {"检查编号": "", "新单链接": "https://example.invalid/browse/MANUAL-900012"},
                    {"检查编号": "X5-11", "分流": []})
        out = self.run_import()
        for expected in ["rec1 · UX-X5-11", "rec2 · UX-S100-11", "rec3 · X5-11 · 对应检查项待核对",
                         "rec4 · 对应检查项待核对", "recOther", "rec5 · 对应检查项待核对 recOld",
                         "rec6 · 对应检查项待核对", "rec7 · 对应检查项待核对 recTask", "recOldTicket",
                         "https://example.invalid/browse/MANUAL-900012", "rec9 · X5-11 · X5", "已有单（2）"]:
            self.assertIn(expected, out)
        self.assertNotIn("hidden", out)
        self.assertNotIn("rec9 · UX-", out)

    def test_history_flags_same_page_and_holds_same_title(self):
        self.history.write_text(json.dumps([{"product": "X5", "id": "H07", "disposition": "暂缓",
                                             "title": ROW["遇到的问题"], "url": ROW["页面链接或来源"]},
                                            {"product": "X5", "id": "A01", "title": "已报告",
                                             "url": ROW["页面链接或来源"], "key": "MANUAL-111"}]), encoding="utf8")
        self.export({}, {"遇到的问题": "另一独立问题", "页面链接或来源": "https://example.invalid/en/boot#notes"})
        out = self.run_import(True)
        self.assertIn("同页同题 H07 暂缓", out)
        self.assertIn("A01 MANUAL-111", out)
        self.assertEqual(len(self.findings), 1)
        self.assertEqual(self.findings[0]["problem"], "另一独立问题")

    def test_empty_export_and_new_directory(self):
        self.export()
        self.assertIn("共 0 条记录", self.run_import())
        with self.assertRaisesRegex(ValueError, "新批次"):
            rdk_intake.convert(self.src, self.dest)

    def test_new_issue_url_and_untriaged_context(self):
        self.export({"新单链接": "[MANUAL-999](https://example.invalid/MANUAL-999)"},
                    {"分流": ["待整理"]}, {"分流": None})
        out = self.run_import()
        self.assertIn("新单链接已填写", out)
        for clue in ("页面链接或来源", "复现步骤", "预期结果", "语言", "版本", "地区与环境", "影响"):
            self.assertIn(clue + " " + rdk_intake.cell(ROW[clue]), out)
        self.assertEqual(self.findings, [])

    def test_duplicate_record_id_rejected_without_partial_batch(self):
        self.export({}, {"record_id": "rec1"})
        with self.assertRaisesRegex(ValueError, "record_id"):
            rdk_intake.convert(self.src, self.dest)
        self.assertFalse(self.dest.exists())

    def test_group_title_too_long_only_holds_group_and_renumbers_retained_findings(self):
        # Choose an exact 255 UTF-16 unit single-issue title. Appending 等2处问题 overflows.
        symptom = "错" * (255 - len("【RDK X5】【英文】Boot "))
        self.export({"页面标题": "Boot", "遇到的问题": symptom},
                    {"遇到的问题": "其他板块", "页面链接或来源": "https://example.invalid/ssh"},
                    {"页面标题": "Boot", "遇到的问题": "合并后超出长度"},
                    {"遇到的问题": "不同影响", "影响": ["文字"]},
                    {"遇到的问题": "另一个问题", "页面链接或来源": "https://example.invalid/ssh#part"})
        out = self.run_import()
        self.assertIn("待补充（2）", out)
        self.assertIn("255 字符", out)
        self.assertIn("草稿 1 · findings 第 1 条 · rec2", out)
        self.assertIn("草稿 2 · findings 第 2 条 · rec4", out)
        self.assertIn("草稿 1 · findings 第 3 条 · rec5", out)
        self.assertEqual([r["problem"] for r in self.findings], ["其他板块", "不同影响", "另一个问题"])
        for n in range(1, 6):
            self.assertEqual(out.count(f"rec{n} ·"), 1)

    def test_obvious_other_sources_and_product_conflicts_held_for_manual_review(self):
        sources = ["tros/", "rdk_x_case/en/amr", "cases/robot", "rdk-studio/en", "XBurn/",
                   "D-Robotics/rdk_x5_model_zoo", "rdk_s_doc/en/install", "docs?p=RDK+S100",
                   "rdk_x_doc/en/rdk_x3/boot", "docs/#/S600/setup"]
        self.export(*[{"页面链接或来源": "https://example.invalid/" + suffix} for suffix in sources],
                    {"页面标题": "TogetherROS Setup"},
                    {"页面链接或来源": "https://example.invalid/rdk_x_doc/en/Application_case/amr/?p=RDK+X5",
                     "页面标题": "AMR Setup"},
                    {"页面链接或来源": "https://example.invalid/rdk_x_doc/en/Quick_start/rdk_studio/",
                     "页面标题": "RDK Studio"})
        out = self.run_import()
        self.assertIn("待核实（11）", out)
        self.assertEqual([f["page"] for f in self.findings], ["AMR Setup", "RDK Studio"])

    def test_non_title_link_and_explicit_exclusion(self):
        self.export({"分流": ["排除"]},
                    {"页面标题": "", "页面链接或来源": "[查看原文](https://example.invalid/start)"},
                    {"页面标题": "", "页面链接或来源": "[点击查看](https://example.invalid/start)"})
        out = self.run_import()
        self.assertEqual(self.findings, [])
        self.assertIn("排除（1）", out)
        self.assertIn("待补充（2）", out)
        self.assertIn("页面标题", out)

    def test_shared_s100_manual_history_and_explicit_variant(self):
        url = "https://example.invalid/rdk_s_doc/en/boot?p=RDK+S100"
        self.history.write_text(json.dumps([{"product": "S100", "id": "2-a", "key": "MANUAL-900012",
                                             "title": "已提出", "url": url}]), encoding="utf8")
        shared = {"产品": ["S100/S100P"], "版本": "4.0.5", "页面标题": "S100/S100P Manual",
                  "页面链接或来源": url, "地区与环境": "仅 S100P 实测"}
        self.export(shared, dict(shared, 遇到的问题="已提出"),
                    dict(shared, 页面链接或来源="https://example.invalid/rdk_s100p_doc/en/boot"),
                    dict(shared, 页面标题="S100P 专属手册"))
        out = self.run_import(True)
        self.assertIn("历史待核对（1）", out)
        self.assertIn("待核实（2）", out)
        self.assertIn("MANUAL-900012", out)
        self.assertEqual(len(self.findings), 1)
        self.assertEqual(self.findings[0]["product"], "RDK S100")
        self.assertIn("S100/S100P 共用手册", self.findings[0]["observed"])
        self.assertIn("仅 S100P 实测", self.findings[0]["observed"])
        self.assertIn("DOC-RDKS100-V4.0.5", (self.dest / "preview.md").read_text(encoding="utf8"))
