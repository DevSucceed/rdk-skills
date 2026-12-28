"""Jira Server REST v2 client scoped to the RDK manual project."""

import json
import re
import secrets
from dataclasses import dataclass
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

from rdk_rules import COMPONENTS, SEVERITIES, affected_versions
from rdk_site import origin


PROJECT = "MANUAL"


class JiraError(RuntimeError):
    """An indeterminate write must be reconciled before retrying."""

    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


class _NoRedirect(HTTPRedirectHandler):
    # A redirect to an SSO page must never forward the Authorization header.
    def redirect_request(self, *args, **kwargs):
        return None


def issue_key(value):
    if not isinstance(value, str) or not re.fullmatch(r"MANUAL-[1-9]\d*", value):
        raise JiraError("Expected a MANUAL issue key. Verify the outcome in Jira.")
    return value


class Jira:
    def __init__(self, token, base):
        self.base = origin(base)
        self._token = token
        self._http = build_opener(_NoRedirect())

    def _request(self, endpoint, data=None, **headers):
        req = Request(f"{self.base}/rest/api/2/{endpoint}", data=data, headers={
            "Authorization": "Bearer " + self._token, "Accept": "application/json", **headers,
        })
        label = f"{req.get_method()} {endpoint.partition('?')[0]}"
        try:
            with self._http.open(req, timeout=45) as resp:
                return json.loads(resp.read())
        except HTTPError as exc:
            detail = ""
            if exc.code == 401:
                detail = ("Jira 认证失败，PAT 可能无效或已过期。若已配置 JIRA_PAT，请先更新它，"
                          "否则请在 Windows 本机运行 connect-jira.cmd 重新配置。")
            elif exc.code == 403:
                detail = "Jira 拒绝访问。请检查账号和 MANUAL 项目权限。"
            elif 300 <= exc.code < 400:
                detail = "Jira 返回了重定向。请检查网络和登录状态。"
            else:
                try:
                    body = json.loads(exc.read(16384))
                    if isinstance(body, dict):
                        detail = " ".join(str(body[k]) for k in ("errorMessages", "errors") if body.get(k))
                except (ValueError, OSError, HTTPException):
                    pass
            exc.close()
            # MANUAL has a separate workflow validator, including this spelling in its response.
            if (exc.code == 400 and label == "POST issue"
                    and re.search(r"\bno (?:permission|permissoin) to create bug\b", detail, re.I)):
                detail = ("当前账号缺少 MANUAL 项目创建 Bug 所需的角色权限。"
                          "请联系项目负责人（PM）开通权限后再提交。未改投 Support。")
            detail = detail.replace(self._token, "[redacted]")[:800]
            raise JiraError(f"{label} returned HTTP {exc.code}. {detail}", exc.code) from None
        except (OSError, HTTPException, ValueError) as exc:
            raise JiraError(f"{label} failed ({type(exc).__name__}). Check network/VPN and Jira.") from None

    def get(self, path, **params):
        return self._request(path + ("?" + urlencode(params) if params else ""))

    def create(self, payload):
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        result = self._request("issue", data, **{"Content-Type": "application/json"})
        return issue_key(result.get("key") if isinstance(result, dict) else None)

    def attach(self, key, name, image):
        if not re.fullmatch(r"[a-zA-Z0-9_-]+\.(?:png|jpe?g)", name):
            raise ValueError("Expected a safe generated screenshot filename.")
        boundary = secrets.token_hex(24)
        mime = "image/png" if name.endswith(".png") else "image/jpeg"
        head = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; '
                f'filename="{name}"\r\nContent-Type: {mime}\r\n\r\n')
        body = head.encode("ascii") + image + f"\r\n--{boundary}--\r\n".encode("ascii")
        result = self._request(f"issue/{issue_key(key)}/attachments", body, **{
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "X-Atlassian-Token": "no-check",
        })
        if (not isinstance(result, list) or len(result) != 1
                or not isinstance(result[0], dict) or result[0].get("filename") != name):
            raise JiraError(f"Could not confirm attachment {name} on {key}.")


@dataclass
class Context:
    user: str
    components: dict
    versions: dict
    severity_id: str
    severities: dict
    upload_limit: int
    base: str
    project_id: str
    bug_id: str

    def payload(self, draft):
        try:
            return {"fields": {
                "project": {"id": self.project_id},
                "issuetype": {"id": self.bug_id},
                "summary": draft["summary"],
                "description": draft["description"],
                "components": [{"id": self.components[draft["component"]]}],
                self.severity_id: {"id": self.severities[draft["severity"]]},
                "versions": [{"id": self.versions[name]} for name in affected_versions(draft)],
            }}
        except KeyError as exc:
            raise JiraError(f"Missing MANUAL Bug field or option {exc}. Check Jira settings.") from None


def _choices(field, permitted=None):
    choices = {}
    for item in field.get("allowedValues", []):
        name = item.get("name") or item.get("value")
        if item.get("archived") or (permitted is not None and name not in permitted):
            continue
        if not name or not item.get("id") or name in choices:
            raise JiraError(f"Ambiguous option for {field['fieldId']}: {name}")
        choices[name] = str(item["id"])
    if not choices:
        raise JiraError(f"No supported options returned for {field['fieldId']}.")
    return choices


def discover(jira):
    """Recheck permissions and resolve names to live IDs before any writes."""
    user = jira.get("myself").get("name")
    if not user:
        raise JiraError("Cannot identify the Jira user.")
    perms = ("BROWSE_PROJECTS", "CREATE_ISSUES", "CREATE_ATTACHMENTS")
    grants = jira.get("mypermissions", projectKey=PROJECT, permissions=",".join(perms))["permissions"]
    for perm in perms[:2]:
        if not grants.get(perm, {}).get("havePermission"):
            raise JiraError(f"Missing {perm} permission in {PROJECT}.")

    # Source IDs from the configured server, then cross-check them against its create screen.
    project = jira.get(f"project/{PROJECT}")
    project_id = str(project.get("id"))
    bugs = [str(it.get("id")) for it in project.get("issueTypes", [])
            if it.get("name") == "Bug" and not it.get("subtask")]
    if project.get("key") != PROJECT or not re.fullmatch("[1-9][0-9]*", project_id):
        raise JiraError("Cannot verify MANUAL project identity.")
    if len(bugs) != 1 or not re.fullmatch("[1-9][0-9]*", bugs[0]):
        raise JiraError("Expected exactly one MANUAL Bug issue type.")
    bug_id, = bugs
    meta = f"issue/createmeta/{PROJECT}/issuetypes/{bug_id}"
    fields = {}
    start = 0
    while True:
        page = jira.get(meta, startAt=start, maxResults=50)
        values = page["values"]
        if page["startAt"] != start or not values:
            raise JiraError("Incomplete MANUAL Bug field metadata.")
        fields.update((f["fieldId"], f) for f in values)
        start += len(values)
        if len(fields) != start or start > page["total"] or (page.get("isLast") and start < page["total"]):
            raise JiraError("Inconsistent MANUAL Bug field metadata.")
        if start == page["total"]:
            break

    required = {"project", "issuetype", "summary", "description", "components", "versions"}
    if required - fields.keys():
        raise JiraError(f"Missing fields on the create screen: {sorted(required - fields.keys())}")
    projects = fields["project"]["allowedValues"]
    if not any(p.get("key") == PROJECT and str(p["id"]) == project_id for p in projects):
        raise JiraError("Project ID does not match MANUAL.")
    if _choices(fields["issuetype"]).get("Bug") != bug_id:
        raise JiraError("The MANUAL Bug issue type has changed.")
    severity = [k for k, f in fields.items() if re.fullmatch(r"customfield_\d+", k)
                and f.get("name", "").strip().lower() == "severity"
                and f.get("schema", {}).get("type") == "option"]
    if len(severity) != 1:
        raise JiraError("Expected one Severity select field on MANUAL Bug.")
    extra = [k for k, f in fields.items() if f.get("required") and not f.get("hasDefaultValue")
             and k not in required and k != severity[0]]
    if extra:
        raise JiraError(f"Jira requires additional fields without defaults: {extra}. Check the guide.")
    limit = 0
    if "attachment" in fields and grants.get("CREATE_ATTACHMENTS", {}).get("havePermission"):
        settings = jira.get("attachment/meta")
        if settings.get("enabled"):
            limit = int(settings["uploadLimit"])
    return Context(user, _choices(fields["components"], COMPONENTS), _choices(fields["versions"]),
                   severity[0], _choices(fields[severity[0]], SEVERITIES), limit,
                   jira.base, project_id, bug_id)
