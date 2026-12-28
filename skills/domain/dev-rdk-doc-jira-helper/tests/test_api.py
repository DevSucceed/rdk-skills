"""Offline contract tests. Only the relevant entries from MANUAL are modeled."""

import io
import json
import unittest
from unittest.mock import Mock, call, patch
from urllib.error import HTTPError

from rdk_api import Jira, JiraError, discover


DRAFT = dict(summary="【RDK X5】【中文】示例 缺图", description="测试描述",
             component="RDK X3/X5", severity="Normal", version="DOC-RDKX5-V3.5.0")
META = "issue/createmeta/MANUAL/issuetypes/202"


class FieldsTests(unittest.TestCase):
    def setUp(self):
        self.fields = [
            dict(fieldId="project", allowedValues=[dict(id="101", key="MANUAL")]),
            dict(fieldId="issuetype", allowedValues=[dict(id="202", name="Bug")]),
            dict(fieldId="summary"), dict(fieldId="description"), dict(fieldId="attachment"),
            dict(fieldId="components", allowedValues=[
                dict(id="401", name="RDK X3/X5"), dict(id="402", name="RDK S100/S600"),
                dict(id="404", name="Doc center")]),
            dict(fieldId="versions", allowedValues=[
                dict(id="501", name=DRAFT["version"]), dict(id="42", name="Old", archived=True)]),
            dict(fieldId="customfield_303", name="Severity", schema={"type": "option"},
                 allowedValues=[dict(id=k, value=v) for k, v in [
                     ("601", "Block"), ("602", "Major"), ("603", "Normal"),
                     ("604", "Minor"), ("605", "Critical")]]),
            dict(fieldId="priority", required=True, hasDefaultValue=True,
                 defaultValue={"name": "Medium", "id": "3"}),
        ]
        self.grants = {name: {"havePermission": True} for name in
                       ("BROWSE_PROJECTS", "CREATE_ISSUES", "CREATE_ATTACHMENTS")}
        self.jira = Mock(base="https://jira.example.invalid")
        self.jira.get.side_effect = [
            {"name": "reviewer"}, {"permissions": self.grants},
            dict(key="MANUAL", id="101", issueTypes=[dict(name="Bug", id="202", subtask=False)]),
            dict(values=self.fields[:5], startAt=0, total=9, isLast=False),
            dict(values=self.fields[5:], startAt=5, total=9, isLast=True),
            dict(enabled=True, uploadLimit=419430400),
        ]

    def test_paged_fields_and_exact_payload(self):
        ctx = discover(self.jira)
        self.jira.get.assert_has_calls([call(META, startAt=0, maxResults=50),
                                        call(META, startAt=5, maxResults=50)])
        self.assertEqual(ctx.upload_limit, 419430400)
        self.assertEqual(ctx.payload(DRAFT), {"fields": {
            "project": {"id": "101"}, "issuetype": {"id": "202"},
            "summary": DRAFT["summary"], "description": DRAFT["description"],
            "components": [{"id": "401"}], "customfield_303": {"id": "603"},
            "versions": [{"id": "501"}],
        }})
        for key, value in (("component", "Doc center"), ("severity", "Critical"), ("version", "Old")):
            with self.subTest(key=key), self.assertRaises(JiraError):
                ctx.payload({**DRAFT, key: value})

    def test_required_priority_lost_its_default(self):
        self.fields[-1]["hasDefaultValue"] = False
        del self.fields[-1]["defaultValue"]
        with self.assertRaisesRegex(JiraError, "priority"):
            discover(self.jira)

    def test_discovered_project_and_issue_type_must_match_create_screen(self):
        cases = [
            {"key": "OTHER", "id": "101", "issueTypes": [{"id": "202", "name": "Bug"}]},
            {"key": "MANUAL", "id": "101", "issueTypes": [{"id": "202", "name": "Support"}]},
            {"key": "MANUAL", "id": "101", "issueTypes": [{"id": "202", "name": "Bug", "subtask": True}]},
            {"key": "MANUAL", "id": "101", "issueTypes": [{"id": "202", "name": "Bug"}] * 2},
            {"key": "MANUAL", "id": "101", "issueTypes": [{"id": "../bad", "name": "Bug"}]},
            {"key": "MANUAL", "id": "999", "issueTypes": [{"id": "202", "name": "Bug"}]},
            {"key": "MANUAL", "id": "101", "issueTypes": [{"id": "999", "name": "Bug"}]},
        ]
        for project in cases:
            client = Mock()
            client.get.side_effect = [{"name": "reader"}, {"permissions": self.grants}, project,
                                      dict(values=self.fields, startAt=0, total=len(self.fields), isLast=True)]
            with self.subTest(project=project), self.assertRaises(JiraError):
                discover(client)
            client.create.assert_not_called()

    def test_no_upload_permission(self):
        self.grants["CREATE_ATTACHMENTS"]["havePermission"] = False
        self.assertEqual(discover(self.jira).upload_limit, 0)
        self.assertNotIn(call("attachment/meta"), self.jira.get.call_args_list)


class TransportTests(unittest.TestCase):
    def setUp(self):
        with patch("rdk_api.build_opener") as opener:
            self.jira = Jira("mock-PAT", "https://jira.example.invalid")
            self.redirect = opener.call_args.args[0]
            self.open = opener.return_value.open

    def test_create_and_attach(self):
        data = {"fields": {"summary": DRAFT["summary"]}}
        self.open.side_effect = [io.BytesIO(b'{"key":"MANUAL-123"}'),
                                 io.BytesIO(b'[{"filename":"evidence.png"}]')]
        key = self.jira.create(data)
        image = b"\x89PNG\r\n\x1a\n\xff\x00"
        self.jira.attach(key, "evidence.png", image)
        create, upload = (c.args[0] for c in self.open.call_args_list)
        self.assertEqual(create.get_method(), "POST")
        self.assertEqual(create.full_url, "https://jira.example.invalid/rest/api/2/issue")
        self.assertEqual(create.get_header("Authorization"), "Bearer mock-PAT")
        self.assertEqual(json.loads(create.data), data)
        self.assertEqual(upload.full_url, create.full_url + "/MANUAL-123/attachments")
        self.assertEqual(upload.get_header("X-atlassian-token"), "no-check")
        mime, boundary = upload.get_header("Content-type").split("; boundary=")
        self.assertEqual(mime, "multipart/form-data")
        marker = b"--" + boundary.encode("ascii")
        self.assertEqual(upload.data, marker + b'\r\nContent-Disposition: form-data; name="file"; '
                         b'filename="evidence.png"\r\nContent-Type: image/png\r\n\r\n'
                         + image + b"\r\n" + marker + b"--\r\n")

    def test_errors_redact_secret_and_block_redirects(self):
        self.assertIsNone(self.redirect.redirect_request(
            Mock(), None, 302, "Moved", {}, "https://elsewhere.invalid"))
        for status in (302, 400, 401, 403):
            body = io.BytesIO(b'{"errors":{"field":"mock-PAT"}}')
            error = HTTPError("url", status, "error", {}, body)
            self.addCleanup(error.close)
            self.open.side_effect = error
            with self.subTest(status=status), self.assertRaises(JiraError) as caught:
                self.jira.get("myself")
            self.assertEqual(caught.exception.status, status)
            self.assertNotIn("mock-PAT", str(caught.exception))

    def test_uncertain_create_is_not_retried(self):
        self.open.return_value = io.BytesIO(b"<html>SSO</html>")
        with self.assertRaises(JiraError) as caught:
            self.jira.create({})
        self.assertIsNone(caught.exception.status)
        self.open.assert_called_once()
