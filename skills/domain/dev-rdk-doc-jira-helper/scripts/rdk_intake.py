"""离线整理飞书多维表格的扁平 NDJSON，生成 MANUAL 草稿和分流清单。"""

import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from rdk_batch import plan
from rdk_duplicates import _pages, _title
from rdk_jira import render
from rdk_review import write_review
from rdk_rules import BOARDS, build_drafts


FIELDS = ("产品", "语言", "页面链接或来源", "页面标题", "版本", "遇到的问题", "预期结果", "影响")
DETAILS = ("分流", "检查编号", "复现步骤", "地区与环境")
EXPORT_FIELDS = (*FIELDS, *DETAILS, "截图或录屏", "已有工单", "新单链接")
CHECK_LINK = "对应检查项"
SHARED_S100 = "S100/S100P"
CHECK_PREFIX = {"X5": "X5", SHARED_S100: "S100", "S600": "S600", "公共入口": "WEB"}
IMPACT = {"阻断": "Block", "关键命令或资源失效": "Major", "可绕行": "Normal",
          "体验": "Normal", "文字": "Minor"}
ROUTES = {"转平台", "转产品", "转社区", "已有单", "暂缓", "排除", "待补充", "待整理", "待核实"}
ACTION_LABEL = re.compile(
    r"(?:点击|点此|请)?(?:查看|查|打开|访问|前往|跳转到|阅读)?(?:链接|页面|原文|原页面|原链接|详情|网页|来源|这里)?"
    r"|(?:click here|view|open|read|go to)(?: the)?(?: original| source)?(?: page| link| article)?|link|source", re.I)


def cell(value):
    """Single-select values are arrays. Never pick one of several options."""
    if isinstance(value, list) and len(value) == 1:
        value = value[0]
    return value.strip() if isinstance(value, str) else ""


def linked_refs(value, pattern):
    """Read only a record ID and a recognized key, never dump raw link metadata."""
    for entry in value if isinstance(value, list) else [value]:
        if isinstance(entry, dict):
            rid = cell(entry.get("id")) or cell(entry.get("record_id"))
            labels = [cell(entry.get(k)) for k in ("text", "name", "display_name", "title", "primary_field")]
        else:
            rid = cell(entry)
            labels = [rid]
        codes = {m[1] for label in labels if (m := re.fullmatch(pattern, label))}
        yield (codes.pop() if len(codes) == 1 else "",
               rid if re.fullmatch(r"rec[A-Za-z0-9]+", rid) else "")


def check_number(row, fields):
    text = fields["检查编号"]
    value = row.get(CHECK_LINK)
    if not value:
        return text
    refs = list(linked_refs(value, r"(UX-(?:X5|S100|S600|WEB)-[0-9]{2})(?:\s*·\s*.+)?"))
    if len(refs) == 1:
        code = refs[0][0]
        if code and code.split("-")[1] == CHECK_PREFIX.get(fields["产品"]) and text in ("", code):
            return code
    # Several links, incompatible board, older codes and ID-only exports need a human check.
    detail = "、".join(" ".join(filter(None, pair)) or "无显示名" for pair in refs)
    return " · ".join(filter(None, [text, f"对应检查项待核对 {detail}"]))


def summary_line(row, fields, note):
    parts = [row["record_id"], check_number(row, fields), fields["产品"], fields["遇到的问题"], note]
    for name in ("页面链接或来源", "页面标题", "语言", "版本", "复现步骤", "地区与环境", "预期结果", "影响"):
        if fields[name]:
            parts.append(name + " " + fields[name])
    if row.get("已有工单"):
        refs = linked_refs(row["已有工单"], r"(MANUAL-[0-9]+)(?:\s+.*)?")
        parts.extend("工单 " + (key or rid) for key, rid in refs if key or rid)
    if url := cell(row.get("新单链接")):
        parts.append("新单链接 " + url)
    if row.get("截图或录屏"):
        parts.append("附件待人工核对，未挂图")
    # Retain the user's line breaks and indentation, keeping Markdown inert on each line.
    text = " · ".join(x for x in parts if x)
    text = re.sub(r"(?i)(https?://)[^/?#\s]+@", r"\1", text)
    return "\n    ".join(text.splitlines())


def load_rows(source):
    seen = set()
    with source.open(encoding="utf-8-sig") as stream:
        for line_number, line in enumerate(stream, 1):
            if not line.strip():
                continue
            row = json.loads(line)
            rid = row.get("record_id") if isinstance(row, dict) else None
            if not isinstance(rid, str) or not rid.strip() or rid in seen:
                raise ValueError(f"第 {line_number} 行缺少唯一 record_id，请检查导出范围")
            seen.add(rid)
            yield row


def load_history(path):
    by_page = defaultdict(list)
    if path is not None:
        rows = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(rows, list):
            raise ValueError("历史文件应为原问题数组")
        for item in rows:
            if not isinstance(item, dict) or not all(cell(item.get(k)) for k in ("product", "id", "title", "url")):
                raise ValueError("历史文件缺少 product、id、title 或 url")
            for page in _pages(item["url"]):
                by_page[(item["product"], page)].append(item)
    return by_page


def source_warning(fields):
    """Flag explicit conflicts without treating a product mentioned in a chapter as its manual."""
    parsed = urlsplit(fields["页面链接或来源"])
    shared = fields["产品"] == SHARED_S100
    board = "s100" if shared else fields["产品"].removesuffix(" Module").lower()
    path = unquote(parsed.path).lower()
    if parsed.fragment.startswith(("/", "!/")):
        path += unquote(parsed.fragment).lower()
    family = re.search(r"/rdk[_-]([xs])[_-]doc(?:/|$)", path)
    origin_title = re.sub(r"s100\s*[/、&]\s*s100p", "", path + " " + fields["页面标题"], flags=re.I)
    if shared and re.search(r"s100p[ _-]*(?:only|doc|manual|专用|专属|独立)", origin_title, re.I):
        return "疑似 S100P 专属手册，请核对来源、组件与实际影响板型"
    if family and not board.startswith(family[1]):
        return "链接所属手册系列与产品不一致，请核对板型"
    query = parse_qs(parsed.query)
    selectors = [value for name in ("p", "board", "product") for value in query.get(name, [])]
    for value in [path, *selectors]:
        for match in re.finditer(r"(?:^|[/_-])(?:rdk[ _-]*)?(x3|x5|x7|s100p?|s600)(?=$|[ /_.-])", value, re.I):
            if shared and family and match[1].lower() == "s100p":
                continue
            if match[1].lower() != board:
                return "链接中的板型与产品不一致，请核对所属手册"
    if family:
        # E.g. /rdk_x_doc/en/Application_case/amr/ and /Quick_start/rdk_studio/
        # are chapters in the X manual, not independent case and tool manuals.
        return ""
    origin = (parsed.hostname or "").lower() + path
    if (re.search(r"(?:^|[./_-])(?:tros|together[-_]?ros|x[-_]?burn|studio|model[-_]?zoo)(?=$|[./_-])", origin)
            or re.search(r"(?:^|[./])(?:rdk[-_]?(?:[xs]\d*[-_]?)?)?(?:cases?|examples)(?:[-_]doc)?(?=$|[./])", origin)
            or re.match(r"(?:tros|together\s*ros|x[- ]?burn|rdk\s*studio|model[ _-]?zoo)\b", fields["页面标题"], re.I)):
        return "疑似独立工具、案例或模型资料，请核对所属手册和 Jira 组件"
    return ""


def candidate(fields):
    missing = [k for k in FIELDS if not fields[k]]
    if missing:
        raise ValueError("缺少或需确认 " + "、".join(missing))
    shared = fields["产品"] == SHARED_S100
    board = "S100" if shared else fields["产品"].removesuffix(" Module")
    product = "RDK " + board
    if product not in BOARDS:
        raise ValueError("请核对所属手册、组件与适用版本，不能直接套用其他板型")
    if fields["影响"] not in IMPACT or fields["语言"] not in {"英文", "中文"}:
        raise ValueError("请核对影响和页面语言")
    versions = re.split(r"\s*[,，、]\s*", fields["版本"])
    problem = fields["遇到的问题"]
    observed = []
    if shared:
        observed.append("来源为 S100/S100P 共用手册，具体影响板型以本条记录为准")
    if fields["地区与环境"]:
        observed.append("环境为 " + fields["地区与环境"])
    if fields["复现步骤"]:
        observed.append(fields["复现步骤"])
    observed.append(problem)
    result = dict(product=product, language=fields["语言"], page=fields["页面标题"],
                  url=fields["页面链接或来源"], version=versions[0], problem=problem.splitlines()[0],
                  observed="。".join(observed), expected=fields["预期结果"], severity=IMPACT[fields["影响"]])
    if fields["产品"].endswith(" Module"):
        result["module"] = True
    if len(versions) > 1:
        result["extra_versions"] = versions[1:]
    build_drafts([result])  # Use the same URL, release and text validation as the CLI.
    return result


def classify(row, fields, history):
    route = fields["分流"] or "待整理"
    if row.get("新单链接"):
        return "已有单", "新单链接已填写，保留原分流「" + route + "」", None
    if row.get("已有工单"):
        return "已有单", "已有工单关联，保留原分流「" + route + "」", None
    if route != "文档候选":
        return route if route in ROUTES else "待整理", "未进入文档草稿", None
    link = re.fullmatch(r"\[(.+?)\]\((https?://\S+)\)", fields["页面链接或来源"], re.I)
    if link:
        fields["页面链接或来源"] = link[2]
        if not fields["页面标题"] and not ACTION_LABEL.fullmatch(link[1].strip()):
            fields["页面标题"] = link[1].strip()
    products = (SHARED_S100, "S100") if fields["产品"] == SHARED_S100 else (fields["产品"],)
    matches = [old for url in _pages(fields["页面链接或来源"]) for product in products
               for old in history.get((product, url), [])]
    hints = []
    for old in matches:
        ref = old["id"] + " " + (old.get("key") or old.get("disposition") or "原记录")
        if _title(old["title"]) == _title(fields["遇到的问题"]):
            return "历史待核对", "同页同题 " + ref + "，核对后决定是否为独立问题", None
        hints.append(ref)
    note = "同页请核对 " + "、".join(hints) if hints else ""
    try:
        warning = source_warning(fields)
        if warning:
            return "待核实", " · ".join(filter(None, [warning, note])), None
        return "文档草稿", note, candidate(fields)
    except ValueError as exc:
        return "待补充", " · ".join(filter(None, [str(exc), note])), None


def draft_numbers(findings):
    """Match grouped drafts to inputs using the rules for versioned board manuals."""
    numbers = {}
    for f in findings:
        url = f["url"]
        page = url if "#/" in url or "#!/" in url else url.partition("#")[0]
        versions = tuple(v.lstrip("vV") for v in [f["version"], *f.get("extra_versions", [])])
        key = (page, f["product"], f.get("module"), f["language"], f["severity"], versions)
        yield numbers.setdefault(key, len(numbers) + 1)


def withhold_invalid_groups(findings, groups):
    """A grouped title can exceed the limit even if each individual title fits."""
    numbers = list(draft_numbers(findings))
    members, errors = defaultdict(list), {}
    for number, finding in zip(numbers, findings, strict=True):
        members[number].append(finding)
    for number, rows in members.items():
        if len(rows) > 1:
            try:
                build_drafts(rows)
            except ValueError as exc:
                errors[number] = ("合并标题超出 Jira 的 255 字符限制，请缩短本组首条问题或页面标题"
                                  if "255-character" in str(exc) else f"合并后校验失败，{exc}")
    if not errors:
        return findings
    ready = []
    for number, finding, row in zip(numbers, findings, groups.pop("文档草稿"), strict=True):
        if number in errors:
            groups["待补充"].append(row + " · " + errors[number])
        else:
            ready.append(finding)
            groups["文档草稿"].append(row)
    return ready


def convert(source, dest, history_path=None):
    if dest.exists():
        raise ValueError("请选择尚不存在的新批次目录，已有结果不会覆盖")
    history = load_history(history_path)
    findings, groups = [], defaultdict(list)
    for row in load_rows(source):
        fields = {k: cell(row.get(k)) for k in (*FIELDS, *DETAILS)}
        state, note, finding = classify(row, fields, history)
        if finding:
            findings.append(finding)
        groups[state].append(summary_line(row, fields, note))
    findings = withhold_invalid_groups(findings, groups)
    items = plan(findings, dest) if findings else []
    numbers = list(draft_numbers(findings))
    if len(set(numbers)) != len(items):
        raise ValueError("离线预览分组与来源映射不一致，请核对手册和版本")
    count = sum(map(len, groups.values()))
    lines = ["# 飞书问题分流与草稿对照", "",
             f"共 {count} 条记录，纳入 {len(findings)} 条，合并后 {len(items)} 张离线草稿。",
             "未访问 Jira、未下载附件、未提交。原记录按飞书 record_id 定位。", "",
             "历史提示仅比较同产品、同页的本地记录，仍需在线查重。" if history_path else "未提供历史文件。",
             "核实页面、语言、版本、影响、中文表述及复现条件。按原记录逐张核对 PNG/JPEG 内容与归属后再挂图。",
             "整理后重新预览并核对分组。提交范围及附件须经用户确认。", ""]
    for state, rows in groups.items():
        lines.extend([f"## {state}（{len(rows)}）", ""])
        for i, row in enumerate(rows, 1):
            prefix = f"草稿 {numbers[i-1]} · findings 第 {i} 条 · " if state == "文档草稿" else ""
            lines.append(f"    {prefix}{row}")
        lines.append("")
    dest.mkdir(parents=True)
    (dest / "triage.md").write_text("\n".join(lines), encoding="utf-8")
    (dest / "findings.json").write_text(json.dumps(findings, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if items:
        (dest / "preview.md").write_text(render(items), encoding="utf-8")
    if count:
        # Each draft links back to every contributing row. No raw attachment metadata.
        sources = defaultdict(list)
        for number, row in zip(numbers, groups.get("文档草稿", []), strict=True):
            sources[str(number)].append(row.split(" · ", 1)[0])
        notes = {
            "drafts": {index: {"source": "飞书记录 " + "、".join(ids)} for index, ids in sources.items()},
            "excluded": [f"{category} · {row}" for category, rows in groups.items()
                         if category != "文档草稿" for row in rows],
        }
        write_review(dest / "preview.html", dest, items, None, "", notes)
    return lines[2]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="飞书导出的 UTF-8 NDJSON")
    parser.add_argument("dest", type=Path, help="新的 work/<批次> 目录")
    parser.add_argument("--history", type=Path, help="历史原问题 JSON 数组，供同页核对")
    args = parser.parse_args(argv)
    try:
        print(convert(args.source, args.dest, args.history))
        print("分流与来源对照见", args.dest / "triage.md")
    except (ValueError, OSError) as exc:
        print(f"整理失败，{exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    sys.exit(main())
