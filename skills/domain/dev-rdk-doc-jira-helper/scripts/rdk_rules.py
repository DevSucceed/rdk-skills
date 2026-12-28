"""Convert RDK document findings to reviewable MANUAL Bug drafts, offline."""

import re
from urllib.parse import urlsplit


BOARDS = {
    "RDK X3": "RDK X3/X5",
    "RDK X5": "RDK X3/X5",
    "RDK S100": "RDK S100/S600",
    "RDK S600": "RDK S100/S600",
}
MANUALS = {**BOARDS, "TROS": "TROS 手册", "RDK Studio": "RDK Studio",
           "XBurn": "XBurn", "生态配件": "生态配件"}
COMPONENTS = set(MANUALS.values()) | {"RDK S100/S600 案例", "RDK X3/X5 案例"}
SEVERITIES = ("Block", "Major", "Normal", "Minor")

# Offline examples only. The server supplies selectable versions during review.
OFFLINE_VERSIONS = (
    *BOARDS, "生态配件", "Xburn-V1.0",
    "DOC-RDKS600-V5.1.1", "DOC-RDKS600-V5.1.0",
    "DOC-RDKS100-V4.1.0", "DOC-RDKS100-V4.0.5",
    "DOC-RDKX5-V3.5.0", "DOC-RDKX3-V3.0.0",
    "DOC-RDKX5-MD-V3.5.0", "DOC-RDKX3-MD-V3.0.0",
)
REQUIRED = ("product", "language", "page", "url", "problem", "observed", "expected")
OPTIONAL = ("board", "component", "severity", "version", "kind", "module", "incident",
            "screenshots", "extra_versions", "separate", "related_urls")


def affected_versions(draft):
    return [draft["version"], *draft.get("extra_versions", [])]


def _releases(available, prefix):
    """Match Jira labels with an incidental space after DOC-, retaining their exact spelling."""
    prefix = re.sub(r"^DOC- +(?=RDK)", "DOC-", prefix)
    matches = {}
    for label in available:
        canonical = re.sub(r"^DOC- +(?=RDK)", "DOC-", label)
        if re.fullmatch(re.escape(prefix) + r"[0-9]+(?:\.[0-9]+)+", canonical):
            number = canonical[len(prefix):]
            if number in matches and matches[number] != label:
                raise ValueError(f"ambiguous Jira version matching {prefix}{number}")
            matches[number] = label
    return matches


def _version(row, available):
    """Return (Jira version, actual page version if a fallback was needed)."""
    product, component = row["product"], row["component"]
    board = row.get("board") or (product if product in BOARDS else "")
    if board and board not in BOARDS:
        raise ValueError(f"board must be one of {', '.join(BOARDS)}")
    if product in BOARDS and board != product:
        raise ValueError("board conflicts with product")
    family = component.removesuffix(" 案例")
    if family in BOARDS.values() and BOARDS.get(board) != family:
        raise ValueError("component does not match the target board")

    module = row.get("module", False)
    if isinstance(module, str):
        module = {"yes": True, "no": False, "": False}.get(module.lower())
    if not isinstance(module, bool):
        raise ValueError("module must be true/false or yes/no")
    if module and component != "RDK X3/X5":
        raise ValueError("module is only for the RDK X3/X5 main manual")

    number = re.sub(r"^[Vv](?=[0-9])", "", row.get("version", ""))
    unversioned = (row["kind"] == "site" or component.endswith(" 案例")
                   or component in ("TROS 手册", "RDK Studio", "生态配件"))
    if unversioned or (number == "unversioned" and component != "XBurn"):
        if number not in ("", "unversioned"):
            raise ValueError("omit version for a site or unversioned manual")
        if component == "生态配件":
            name = "生态配件"
        elif component == "XBurn":
            name = "XBurn" if "XBurn" in available else "Xburn-V1.0"
        else:
            name = board
        if not name:
            raise ValueError(f"board is required for {component}")
        if name not in available:
            raise ValueError(f"Affects Version {name!r} is unavailable in Jira")
        return name, ""

    if component == "XBurn":
        prefix = "Xburn-V"
        number = number or "1.0"
    else:
        prefix = "DOC-" + board.replace(" ", "") + ("-MD-V" if module else "-V")
    numeric = r"[0-9]+(?:\.[0-9]+)+"
    if not re.fullmatch(numeric, number):
        raise ValueError("supply the page version (e.g. 3.5.0) or 'unversioned' for an old page")
    candidates = _releases(available, prefix)
    if number in candidates:
        return candidates[number], ""

    # Never substitute a board manual for a module manual, or sort 5.10 before 5.9.
    if not candidates:
        raise ValueError(f"no selectable Jira version matching {prefix}*")
    latest = candidates[max(candidates, key=lambda v: tuple(map(int, v.split("."))))]
    # An implicit XBurn default is not evidence of the actual page version.
    return latest, number if row.get("version") else ""


def _normalize(record, available):
    if not isinstance(record, dict):
        raise ValueError("expected an object with finding fields")
    unknown = set(record).difference(REQUIRED, OPTIONAL)
    if unknown:
        raise ValueError(f"unknown fields: {', '.join(map(str, unknown))}")
    row = {}
    for key, value in record.items():
        if key in ("module", "screenshots", "separate", "extra_versions", "related_urls"):
            row[key] = value
        elif not isinstance(value, str):
            raise ValueError(f"{key} must be text")
        else:
            row[key] = " ".join(line.strip() for line in value.splitlines() if line.strip())
    missing = [name for name in REQUIRED if not row.get(name)]
    if missing:
        raise ValueError(f"missing {', '.join(missing)}")

    related = row.get("related_urls", [])
    if not isinstance(related, list) or not all(isinstance(u, str) for u in related):
        raise ValueError("related_urls must be a list of links")
    for url in [row["url"], *related]:
        parsed = urlsplit(url)
        if (parsed.scheme not in ("https", "http") or not parsed.hostname or
                parsed.username is not None or re.search(r"[\s\x00-\x1f]", url)):
            raise ValueError("url must be a single HTTP(S) page URL without credentials")
    for key in ("page", "problem", "observed", "expected"):
        if re.search(r"https?://|\bwww\.", row[key], re.I):
            raise ValueError(f"links belong in url only, remove the link from {key}")
    if row["problem"] in ("有问题", "需要优化"):
        raise ValueError("problem must describe a specific symptom")
    images = row.get("screenshots", [])
    if not isinstance(images, list) or any(not isinstance(p, str) or not p.strip() for p in images):
        raise ValueError("screenshots must be a list of image paths")
    row["screenshots"] = images

    if row["product"] not in MANUALS:
        raise ValueError(f"product must be one of {', '.join(MANUALS)}")
    if row["language"] not in ("中文", "英文", "中英文"):
        raise ValueError("language must be 中文, 英文 or 中英文")
    row["component"] = row.get("component") or MANUALS[row["product"]]
    if row["component"] not in COMPONENTS:
        raise ValueError(f"component must be one of {', '.join(sorted(COMPONENTS))}")
    row["kind"] = row.get("kind") or "bug"
    if row["kind"] not in ("bug", "suggestion", "site"):
        raise ValueError("kind must be bug, suggestion or site")
    if row.get("incident") and row["kind"] != "site":
        raise ValueError("incident may only group site reports")
    row["severity"] = row.get("severity") or "Normal"
    if row["severity"] not in SEVERITIES:
        raise ValueError(f"severity must be one of {', '.join(SEVERITIES)}")
    if row["kind"] == "suggestion":
        row["severity"] = "Minor"
    if not isinstance(row.get("separate", False), bool):
        raise ValueError("separate must be a boolean")
    extra = row.get("extra_versions", [])
    if not isinstance(extra, list):
        raise ValueError("extra_versions must be an array of release numbers")
    row["version"], row["actual"] = _version(row, available)
    row["extra_versions"] = []
    if extra:
        # Explicit multi-release reports require exact matches, never a fallback.
        prefix, _, release = row["version"].rpartition("-V")
        if row["actual"] or not prefix or not release:
            raise ValueError("extra_versions requires an exact, versioned manual release")
        for value in extra:
            if not isinstance(value, str) or not re.fullmatch(r"[vV]?[0-9]+(?:\.[0-9]+)+", value):
                raise ValueError("extra_versions must contain release numbers such as 4.1.0")
            name = _releases(available, prefix + "-V").get(value.lstrip("vV"))
            if not name or name in affected_versions(row):
                raise ValueError(f"Unavailable or duplicate Affects Version {value!r}")
            row["extra_versions"].append(name)
    return row


def _draft(rows):
    first = rows[0]
    urls = list(dict.fromkeys(r["url"] for r in rows))
    images = list(dict.fromkeys(path for r in rows for path in r["screenshots"]))
    findings = list(dict.fromkeys((r["problem"], r["observed"], r["expected"]) for r in rows))
    prefix = "【建议】" if first["kind"] == "suggestion" else ""
    page = first["page"]
    if first["kind"] == "site":
        page = "站点问题 " + page + (f"等{len(urls)}页" if len(urls) > 1 else "")
    summary = f"{prefix}【{first['product']}】【{first['language']}】{page} {first['problem']}"
    if len(findings) > 1:
        summary += f"等{len(findings)}" + ("条建议" if prefix else "处问题")
    if len(summary.encode("utf-16-le")) > 255 * 2:
        raise ValueError("summary exceeds Jira's 255-character limit, shorten page or problem")

    observed, expected = first["observed"], first["expected"]
    if len(findings) > 1:
        observations, expectations = [], []
        for i, (problem, seen, wanted) in enumerate(findings, 1):
            detail = seen if problem in seen else f"{problem}（{seen}）"
            observations.append(f"（{i}）{detail}")
            expectations.append(f"（{i}）{wanted}")
        observed, expected = " ".join(observations), " ".join(expectations)
    location = " ".join(urls)
    references = dict.fromkeys(u for r in rows for u in r.get("related_urls", []) if u not in urls)
    if references:
        location += "  相关链接 " + " ".join(references)
    if first["actual"]:
        location += f" （页面实际版本 {first['actual']}，Jira 暂选 {first['version']}）"
    evidence = f"见附件 {len(images)} 张" if images else "无"
    description = (f"【页面】 {location}\n【现象】 {observed}\n"
                   f"【期望】 {expected}\n【截图】 {evidence}")
    draft = dict(summary=summary, description=description, component=first["component"],
                 severity=first["severity"], version=first["version"], screenshots=images)
    if first["extra_versions"]:
        draft["extra_versions"] = first["extra_versions"]
    return draft


def build_drafts(records: list[dict], versions: list[str] | None = None) -> list[dict]:
    return [draft for draft, _ in grouped_drafts(records, versions)]


def grouped_drafts(records, versions=None):
    """Keep the original row numbers even when grouping by page, impact or incident."""
    if not records:
        raise ValueError("no findings supplied")
    available = OFFLINE_VERSIONS if versions is None else versions
    groups, incidents = {}, {}
    for index, record in enumerate(records, 1):
        try:
            row = _normalize(record, available)
        except ValueError as exc:
            raise ValueError(f"Record {index}: {exc}") from exc
        # Different section anchors still belong to one documentation page.
        url = row["url"]
        page = url if "#/" in url or "#!/" in url else url.partition("#")[0]
        location = ("incident", row["incident"]) if row.get("incident") else ("page", page)
        key = (location, row["product"], row["language"], row["component"], row["kind"],
               row["severity"], tuple(affected_versions(row)), row["actual"])
        if row.get("incident"):
            incident = row["incident"]
            if incidents.setdefault(incident, key) != key:
                raise ValueError(f"Record {index}: consolidate site incident {incident!r} under one "
                                 "primary product, language, component, target board and severity.")
        row["index"] = index
        groups.setdefault(index if row.get("separate") else key, []).append(row)
    drafts = []
    for rows in groups.values():
        try:
            drafts.append((_draft(rows), [row["index"] for row in rows]))
        except ValueError as exc:
            raise ValueError(f"Record {rows[0]['index']}: {exc}") from exc
    return drafts
