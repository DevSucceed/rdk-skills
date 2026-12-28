import re
import unittest
from unittest.mock import Mock

from rdk_api import JiraError
from rdk_duplicates import find_matches


URL = "https://docs.example.org/x5/flash#intro"
TITLE = "【RDK X5】【英文】烧录 截图与中文版不一致"
DRAFT = {"summary": TITLE, "description": f"【页面】 {URL}\n【现象】 无图\n【期望】 补图\n【截图】 无"}


def issue(key, summary, description=None):
    return {"key": f"MANUAL-{key}", "fields": {"summary": summary, "description": description}}


def page(*items, start=0, total=None):
    return {"issues": list(items), "startAt": start, "total": len(items) if total is None else total}


class MatchTests(unittest.TestCase):
    def test_pagination_exact_and_review_candidates(self):
        api = Mock()
        alternate = " [rdk x5] [英文] 烧录   截图与中文版不一致 "
        api.get.side_effect = [
            page(issue(5, alternate, "See [page|https://DOCS.example.org/x5/flash/#step]"),
                 issue(6, "Different issue", f"【页面】 {URL}"), total=5),
            page(issue(2, "【RDK X5】【英文】其他页面 截图与中文版不一致"),
                 issue(8, "Another issue", "【页面】 https://example.org/other\n【现象】 " + URL),
                 issue(1, TITLE), start=2, total=5),
        ]
        self.assertEqual(find_matches(api, DRAFT), [
            {"key": "MANUAL-1", "summary": TITLE, "exact": False},
            {"key": "MANUAL-2", "summary": "【RDK X5】【英文】其他页面 截图与中文版不一致", "exact": False},
            {"key": "MANUAL-5", "summary": alternate, "exact": False},
            {"key": "MANUAL-6", "summary": "Different issue", "exact": False},
        ])
        self.assertEqual([c.kwargs["startAt"] for c in api.get.call_args_list], [0, 2])
        self.assertEqual(api.get.call_args.args, ("search",))
        self.assertEqual(api.get.call_args.kwargs["fields"], "summary,description")
        jql = api.get.call_args.kwargs["jql"]
        self.assertTrue(jql.startswith("project = MANUAL AND ("))
        self.assertIn('summary ~ "截图与中文版不一致"', jql)
        self.assertIn('description ~ "flash"', jql)
        self.assertEqual([c[0] for c in api.method_calls], ["get", "get"])

    def test_distinct_pages_are_not_skipped(self):
        api = Mock()
        api.get.return_value = page(issue(1, TITLE, URL + " https://docs.example.org/another"),
                                    issue(2, TITLE, "https://docs.example.org/x5/flash?v=2"),
                                    issue(3, TITLE, "https://docs.example.org/x5/flash#/other"))
        matches = find_matches(api, DRAFT)
        self.assertEqual([m["exact"] for m in matches], [False, False, False])

    def test_exact_description_without_page_url(self):
        api = Mock()
        api.get.return_value = page(issue(1, TITLE, "same\nwords"))
        match, = find_matches(api, {"summary": TITLE, "description": "same words"})
        self.assertTrue(match["exact"])

    def test_changed_detail_in_group_requires_review(self):
        api = Mock()
        api.get.return_value = page(issue(1, TITLE, DRAFT["description"].replace("无图", "另一处无图")))
        match, = find_matches(api, DRAFT)
        self.assertFalse(match["exact"])

    def test_user_text_cannot_add_jql(self):
        api = Mock()
        api.get.return_value = page()
        draft = {"summary": '【RDK X5】【英文】烧录 " OR project != MANUAL OR summary ~ "*',
                 "description": "【页面】 https://example.org/flash/%22%20OR%20%2A/guide"}
        self.assertEqual(find_matches(api, draft), [])
        jql = api.get.call_args.kwargs["jql"]
        self.assertNotIn("!=", jql)
        self.assertNotIn("*", jql)
        self.assertEqual(len(re.findall(r'"[^\W_]+"', jql)), jql.count('"') // 2)
        with self.assertRaises(JiraError):
            find_matches(api, {"summary": "???", "description": "..."})
        api.get.assert_called_once()

    def test_incomplete_or_overly_broad_search_does_not_silently_pass(self):
        for response in (page(total=4), page(issue(1, TITLE), total=501),
                         page(issue(1, TITLE), start=1), page(issue(1, TITLE), issue(1, TITLE))):
            api = Mock()
            api.get.return_value = response
            with self.subTest(response=response), self.assertRaises(JiraError):
                find_matches(api, DRAFT)


if __name__ == "__main__":
    unittest.main()
