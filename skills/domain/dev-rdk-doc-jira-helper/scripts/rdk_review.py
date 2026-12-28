"""Render a local-only review page. The page has no access to the CLI or Jira."""

import base64
import hashlib
import json
import re
from datetime import datetime
from pathlib import Path
from urllib.parse import quote, urlsplit

from rdk_api import issue_key
from rdk_rules import affected_versions


TEMPLATE = Path(__file__).resolve().parents[1] / "references" / "review.html"


def _text(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("复查备注请使用非空文本。")
    return value.strip()


def _links(values, base=None):
    if not isinstance(values, dict):
        raise ValueError("复查参考链接和相关工单应分别使用 JSON 对象。")
    for label, value in values.items():
        if base:
            yield {"label": issue_key(label), "url": f"{base}/browse/{label}", "detail": _text(value)}
        else:
            url = _text(value)
            parsed = urlsplit(url)
            if (parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username is not None
                    or re.search(r"[\s\\\x00-\x1f]", url)):
                raise ValueError("复查参考链接须为不含登录信息的 HTTP(S) 页面。")
            yield {"label": _text(label), "url": url}


def _notes(source, items):
    if not source:
        return {}, []
    data = source if isinstance(source, dict) else json.loads(source.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or data.keys() - {"drafts", "excluded"}:
        raise ValueError("请核对复查备注中的 drafts 与 excluded。")
    drafts, excluded = data.get("drafts", {}), data.get("excluded", [])
    if not isinstance(drafts, dict) or not isinstance(excluded, list):
        raise ValueError("drafts 应为按编号索引的对象，excluded 应为文本数组。")
    if drafts.keys() - {str(item["index"]) for item in items}:
        raise ValueError("复查备注与本次选中的草稿编号不符。请核对分组及 --only。")
    for info in drafts.values():
        if not isinstance(info, dict) or info.keys() - {"source", "evidence", "links", "related"}:
            raise ValueError("复查备注支持 source、evidence、links、related。")
    return drafts, [_text(s) for s in excluded]


def render_html(items, context, folder, out, notes=None):
    extra, excluded = _notes(notes, items)
    if not items and not excluded:
        raise ValueError("没有可复查的草稿或排除项。")
    rows = []
    for item in items:
        draft = item["draft"]
        details = extra.get(str(item["index"]), {})
        if details.get("related") and not context:
            raise ValueError("离线时请勿添加在线工单链接，改在 check 阶段核实并补充。")
        files = []
        for f in item["files"]:
            # Only link to reviewed evidence beside the page. Do not embed or fetch images.
            href = None
            if out.resolve().parent == folder.resolve():
                href = "./" + quote(Path(f["ref"]).as_posix(), safe="/")
            files.append({"ref": f["ref"], "size": f["size"], "name": f["name"], "href": href})
        rows.append({
            "id": item["index"], "sources": item["sources"], "action": item["action"],
            "summary": draft["summary"], "description": draft["description"],
            "component": draft["component"], "severity": draft["severity"],
            "versions": affected_versions(draft), "files": files, "key": item["key"],
            "matches": item["matches"],
            "remaining": [f["name"] for f in item.get("remaining", [])],
            "source": _text(details["source"]) if "source" in details else "",
            "evidence": _text(details["evidence"]) if "evidence" in details else "",
            "links": list(_links(details.get("links", {}))),
            "related": list(_links(details.get("related", {}), context.base)) if context else [],
        })
    data = {"user": context.user if context else None, "base": context.base if context else None,
            "created": datetime.now().astimezone().isoformat(timespec="minutes"), "items": rows,
            "excluded": excluded}
    # Untrusted reports and third-party summaries must never terminate the JSON data block.
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    text = text.replace("&", r"\u0026").replace("<", r"\u003c").replace(">", r"\u003e")
    template = TEMPLATE.read_text(encoding="utf-8")
    scripts = re.findall(r"<script>(.*?)</script>", template, re.S)
    if len(scripts) != 1 or template.count("__REVIEW_DATA__") != 1 or template.count("__SCRIPT_HASH__") != 1:
        raise ValueError("HTML 复查模板不完整，请获取同一版本的 references/review.html。")
    digest = base64.b64encode(hashlib.sha256(scripts[0].encode()).digest()).decode()
    return template.replace("__SCRIPT_HASH__", digest).replace("__REVIEW_DATA__", text)


def write_review(out, folder, items, context, markdown, notes=None):
    """Default to a fresh page inside work/<batch>. Never overwrite an earlier review."""
    if out is None:
        if not folder.resolve().is_relative_to((Path.cwd() / "work").resolve()):
            if notes:
                raise ValueError("请用 --out 指定批次目录内的新 HTML 文件。")
            return None
        stem = "review" if context else "preview"
        number = 1
        out = folder / f"{stem}-{number:02}.html"
        while out.exists():
            number += 1
            out = folder / f"{stem}-{number:02}.html"
    if out.suffix.lower() == ".html":
        result = render_html(items, context, folder, out, notes)
    elif out.suffix.lower() == ".md" and not notes:
        result = markdown
    else:
        raise ValueError("请指定 .html 或 .md 文件，--notes 仅支持 HTML。")
    with out.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(result)
    return out
