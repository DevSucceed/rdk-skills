import unittest

from rdk_rules import build_drafts


def finding(**changes):
    return {
        "product": "RDK X5", "version": "3.5.0", "language": "英文",
        "url": "https://example.org/x5/flash", "page": "1.2.2 烧录",
        "problem": "截图与中文版不一致", "observed": "英文版截图缺少设备列表",
        "expected": "两种语言的截图都应显示设备列表", **changes,
    }


class DraftRules(unittest.TestCase):
    def test_minimal_issue(self):
        self.assertEqual(build_drafts([finding()]), [{
            "summary": "【RDK X5】【英文】1.2.2 烧录 截图与中文版不一致",
            "description": "【页面】 https://example.org/x5/flash\n"
                           "【现象】 英文版截图缺少设备列表\n"
                           "【期望】 两种语言的截图都应显示设备列表\n【截图】 无",
            "component": "RDK X3/X5", "version": "DOC-RDKX5-V3.5.0",
            "severity": "Normal", "screenshots": [],
        }])

    def test_document_version_table_and_defaults(self):
        cases = [
            (dict(product="RDK S600", version="5.1.0"), "RDK S100/S600", "DOC-RDKS600-V5.1.0"),
            (dict(product="RDK S100", version="V4.0.5"), "RDK S100/S600", "DOC-RDKS100-V4.0.5"),
            (dict(product="RDK X3", version="3.0.0"), "RDK X3/X5", "DOC-RDKX3-V3.0.0"),
            (dict(product="RDK X3", version="3.0.0", module="yes"), "RDK X3/X5", "DOC-RDKX3-MD-V3.0.0"),
            (dict(module=True), "RDK X3/X5", "DOC-RDKX5-MD-V3.5.0"),
            (dict(product="RDK S100", component="RDK S100/S600 案例", version=""), "RDK S100/S600 案例", "RDK S100"),
            (dict(component="RDK X3/X5 案例", version=""), "RDK X3/X5 案例", "RDK X5"),
            (dict(product="XBurn", version=""), "XBurn", "Xburn-V1.0"),
            (dict(product="TROS", board="RDK S600", version=""), "TROS 手册", "RDK S600"),
            (dict(product="RDK Studio", board="RDK X3", version=""), "RDK Studio", "RDK X3"),
            (dict(product="生态配件", version=""), "生态配件", "生态配件"),
            (dict(version="unversioned"), "RDK X3/X5", "RDK X5"),
        ]
        for fields, component, version in cases:
            with self.subTest(fields=fields):
                draft, = build_drafts([finding(**fields)])
                self.assertEqual((draft["component"], draft["version"]), (component, version))

    def test_latest_compatible_live_version_and_actual_in_description(self):
        versions = ["DOC-RDKX5-V3.9.0", "DOC-RDKX5-V3.10.0", "DOC-RDKX3-V9.0",
                    "DOC-RDKX5-MD-V8.0", "DOC-RDKX5-V4.0-rc1"]
        fallback, exact = build_drafts([finding(), finding(version="3.9.0")], versions)
        self.assertEqual(fallback["version"], "DOC-RDKX5-V3.10.0")
        self.assertIn("页面实际版本 3.5.0", fallback["description"])
        self.assertEqual(len(fallback["description"].splitlines()), 4)
        self.assertEqual(exact["version"], "DOC-RDKX5-V3.9.0")
        self.assertNotIn("页面实际版本", exact["description"])
        with self.assertRaisesRegex(ValueError, "DOC-RDKX5-MD"):
            build_drafts([finding(module=True)], ["DOC-RDKX5-V3.5.0"])
        with self.assertRaisesRegex(ValueError, "DOC-RDKX5"):
            build_drafts([finding()], [])

    def test_live_release_label_spacing_is_preserved_without_switching_products(self):
        canonical = "DOC-RDKX5-V3.5.0"
        spaced = "DOC- RDKX5-V3.6.0"
        versions = [canonical, spaced, "DOC-RDKX5-MD-V3.7.0", "DOC-RDKS600-V5.2.0"]
        draft, = build_drafts([finding(version="3.6.0", extra_versions=["3.5.0"])], versions)
        self.assertEqual(draft["version"], spaced)
        self.assertEqual(draft["extra_versions"], [canonical])
        self.assertNotIn("Jira 暂选", draft["description"])
        older, = build_drafts([finding(version="3.1.0")], versions)
        self.assertEqual(older["version"], spaced)
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            build_drafts([finding(version="3.6.0")], versions + ["DOC-RDKX5-V3.6.0"])

    def test_group_page_by_severity_keep_evidence_and_skip_duplicate_text(self):
        first = finding(screenshots=["one.png"])
        second = finding(url=first["url"] + "#install", problem="缺少步骤",
                         observed="镜像未解压", expected="补充解压步骤",
                         screenshots=["one.png", "two.png"])
        merged, major = build_drafts([first, second, first, finding(severity="Major")])
        self.assertEqual(major["severity"], "Major")
        self.assertEqual(merged["screenshots"], ["one.png", "two.png"])
        for value in (first["observed"], second["observed"], second["url"],
                      "（2）补充解压步骤", "见附件 2 张"):
            self.assertEqual(merged["description"].count(value), 1)
        self.assertEqual(len(merged["description"].splitlines()), 4)

    def test_keep_unrelated_reports_apart(self):
        rows = [finding(), finding(language="中文"), finding(version="3.5.1"),
                finding(version="3.5.2"), finding(url="https://example.org/x5/connect")]
        self.assertEqual(len(build_drafts(rows)), len(rows))

    def test_suggestion_separate_from_minor_bug(self):
        bug, suggestion = build_drafts([finding(severity="Minor"),
                                        finding(kind="suggestion", severity="Major")])
        self.assertTrue(suggestion["summary"].startswith("【建议】【RDK X5】【英文】"))
        self.assertEqual(suggestion["severity"], "Minor")
        self.assertNotIn("【建议】", bug["summary"])

    def test_site_merge_only_on_matching_incident(self):
        first = finding(kind="site", version="")
        second = dict(first, url="https://example.org/x5/start", page="快速开始")
        self.assertEqual(len(build_drafts([first, second])), 2)
        draft, = build_drafts([dict(r, incident="images-20261216") for r in (first, second)])
        self.assertIn("站点问题", draft["summary"])
        self.assertEqual(draft["version"], "RDK X5")
        self.assertIn(first["url"], draft["description"])
        self.assertIn(second["url"], draft["description"])
        with self.assertRaisesRegex(ValueError, "consolidate site incident"):
            build_drafts([dict(first, incident="images"), dict(second, incident="images", product="RDK S600")])

    def test_bad_input_reports_record_number(self):
        for fields in (
            dict(url=""), dict(url="not-a-url"), dict(url="https://u:p@example.org"),
            dict(problem="有问题"), dict(page="https://example.org"), dict(problem="A" * 256),
            dict(observed=""), dict(expected=""), dict(product="RDK-X5"), dict(language="en"),
            dict(severity="Medium"), dict(kind="task"), dict(labels="site"), dict(version=""),
            dict(version="current"), dict(component="RDK S100/S600"), dict(screenshots="x.png"),
            dict(product="TROS", version=""), dict(product="RDK S600", module=True),
        ):
            with self.subTest(fields=fields), self.assertRaisesRegex(ValueError, "Record 2"):
                build_drafts([finding(severity="Block"), finding(**fields)])


if __name__ == "__main__":
    unittest.main()
