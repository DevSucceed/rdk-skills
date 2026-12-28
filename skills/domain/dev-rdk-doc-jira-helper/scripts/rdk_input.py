"""Read structured feedback locally, or unpack a Word document for human review."""

import csv
import json
import posixpath
import re
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile


_ALIASES = {
    "产品": "product", "语言": "language", "页面标题": "page", "页面": "url",
    "链接": "url", "问题": "problem", "现象": "observed", "期望": "expected",
    "组件": "component", "严重程度": "severity", "版本": "version", "板卡": "board",
    "类型": "kind", "模组": "module", "事件": "incident", "截图": "screenshots",
}
_FIELDS = set(_ALIASES.values()) | {"extra_versions", "separate", "related_urls"}


def _key(value: str) -> str:
    key = value.strip().lower()
    return _ALIASES.get(key, key)


def _json_object(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Repeated JSON field. Put each report in a separate object.")
    return obj


def _record(pairs, where: str) -> dict:
    result = {}
    seen = set()
    for name, value in pairs:
        key = _key(name)
        if key not in _FIELDS:
            raise ValueError(f"{where}: unknown field {name!r}")
        if key in seen:
            raise ValueError(f"{where}: repeated field {name!r}")
        seen.add(key)
        if isinstance(value, str):
            value = value.strip()
        if key in ("extra_versions", "related_urls"):
            if not isinstance(value, list) or not all(isinstance(v, str) and v.strip() for v in value):
                raise ValueError(f"{where}: {key} must be a JSON array of strings")
            value = [v.strip() for v in value]
        elif key == "separate":
            if not isinstance(value, bool):
                raise ValueError(f"{where}: separate must be a JSON boolean")
        elif value is None or value == "":
            continue
        elif key == "screenshots":
            if value == "无":
                continue
            if isinstance(value, str):
                value = value.split("|")
            if not isinstance(value, list) or not all(isinstance(p, str) and p.strip() for p in value):
                raise ValueError(f"{where}: screenshots must be a list of file paths")
            value = [p.strip() for p in value]
        elif not isinstance(value, str) and not (key == "module" and isinstance(value, bool)):
            raise ValueError(f"{where}: {key} must be text")
        result[key] = value
    if not result:
        raise ValueError(f"{where}: empty record")
    return result


def _table(rows) -> list[dict]:
    rows = (row for row in rows if any(cell.strip() for cell in row))
    header = next(rows, [])
    records = []
    for n, row in enumerate(rows, 2):
        if len(row) != len(header):
            raise ValueError(f"Row {n}: expected {len(header)} cells, got {len(row)}")
        records.append(_record(zip(header, row), f"Row {n}"))
    return records


def _paragraphs(lines) -> list[dict]:
    records, fields = [], []
    start = 1
    for n, line in enumerate(lines, 1):
        line = line.strip()
        if not line:
            continue
        heading = re.match(r"^#{1,6}(?:\s|$)", line)
        parts = re.split("[:：]", re.sub(r"^[-*+]\s+", "", line), maxsplit=1)
        new_product = _key(parts[0]) == "product" and any(_key(k) == "product" for k, _ in fields)
        if fields and (heading or new_product):
            records.append(_record(fields, f"Line {start}"))
            fields = []
        if heading:
            continue
        if len(parts) != 2:
            raise ValueError(f"Line {n}: expected 'field: value' under a ## heading")
        if not fields:
            start = n
        fields.append(parts)
    if fields:
        records.append(_record(fields, f"Line {start}"))
    return records


_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


def _list_labels(doc, body):
    """Recover simple explicit Word list markers for review, without guessing hierarchies."""
    def value(parent, tag, default=""):
        child = parent.find(_W + tag) if parent is not None else None
        return child.get(_W + "val", default) if child is not None else default

    definitions = {}
    if "word/numbering.xml" in doc.namelist():
        root = ET.fromstring(doc.read("word/numbering.xml"))
        abstract = {a.get(_W + "abstractNumId"): a for a in root.findall(_W + "abstractNum")}
        for num in root.findall(_W + "num"):
            base = abstract.get(value(num, "abstractNumId"))
            if base is None:
                continue
            levels = base.findall(_W + "lvl")
            if len(levels) != 1 or levels[0].get(_W + "ilvl", "0") != "0":
                continue
            level = levels[0]
            override = num.find(_W + "lvlOverride")
            if override is not None and (override.get(_W + "ilvl") != "0" or
                                         override.find(_W + "lvl") is not None):
                continue
            start = value(override, "startOverride", value(level, "start"))
            fmt, text = value(level, "numFmt"), value(level, "lvlText")
            if (re.fullmatch(r"[0-9]{1,9}", start) and fmt in ("decimal", "lowerLetter", "upperLetter")
                    and re.fullmatch(r"\(?%1[.)]?", text)):
                definitions[num.get(_W + "numId")] = int(start), fmt, text

    labels = {}
    for p in body.iter(_W + "p"):
        props = p.find(_W + "pPr")
        numbering = props.find(_W + "numPr") if props is not None else None
        key = value(numbering, "numId")
        if not key or key == "0":
            continue
        labels[p] = "[list] "
        if key not in definitions or value(numbering, "ilvl", "0") != "0":
            continue
        number, fmt, text = definitions[key]
        definitions[key] = number + 1, fmt, text
        marker = str(number)
        if fmt != "decimal":
            if not 1 <= number <= 26:
                continue
            marker = chr(ord("a" if fmt == "lowerLetter" else "A") + number - 1)
        indent = props.find(_W + "ind")
        inset = indent is not None and indent.get(_W + "left", "0") != "0"
        labels[p] = ("  " if inset else "") + text.replace("%1", marker) + " "
    return labels


def _word(path: Path, review: bool):
    """Read the main document in order. Never fetch external relationship targets."""
    blocks, images = [], {}
    with ZipFile(path) as doc:
        if sum(i.file_size for i in doc.infolist()) > 128 * 1024 * 1024:
            raise ValueError("DOCX exceeds 128 MiB uncompressed")
        body = ET.fromstring(doc.read("word/document.xml")).find(_W + "body")
        if body is None:
            raise ValueError("Missing Word document body")
        labels = _list_labels(doc, body) if review else {}
        rels_name = "word/_rels/document.xml.rels"
        rels = {}
        if rels_name in doc.namelist():
            rels = {r.get("Id"): r for r in ET.fromstring(doc.read(rels_name))}

        def render(node):
            if node.tag == _W + "t":
                return node.text or ""
            if node.tag in (_W + "br", _W + "cr"):
                return "\n"
            if node.tag == _W + "tab":
                return "\t"
            if node.tag.endswith(("}blip", "}imagedata")):
                if not review:
                    raise ValueError("Embedded images need review before assigning them to reports")
                rel = rels.get(node.get(_R + "embed") or node.get(_R + "id"))
                if rel is None or rel.get("TargetMode") == "External":
                    return "[linked or missing image]"
                member = posixpath.normpath(posixpath.join("word", rel.get("Target", ""))).lstrip("/")
                ext = posixpath.splitext(member)[1].lower()
                if not member.startswith("word/media/") or ext not in (".png", ".jpeg", ".jpg"):
                    return "[unsupported image]"
                if member not in images:
                    filename = f"screenshot-{len(images) + 1:03d}{ext}"
                    images[member] = (filename, doc.read(member))
                return f"[{images[member][0]}]"
            text = "".join(render(child) for child in node)
            if node in labels:
                return labels[node] + text
            if node.tag == _W + "hyperlink":
                rel = rels.get(node.get(_R + "id"))
                target = rel.get("Target", "") if rel is not None else ""
                if target.startswith(("https://", "http://")):
                    return f"{text} ({target})" if review and text and text != target else target
            return text

        for node in body:
            if node.tag == _W + "p":
                style = node.find(_W + "pPr/" + _W + "pStyle")
                name = style.get(_W + "val", "").lower() if style is not None else ""
                heading = name.startswith(("heading", "title", "标题"))
                blocks.append(("## " if heading else "") + render(node))
            elif node.tag == _W + "tbl":
                blocks.append([
                    [" ".join(render(p) for p in cell.findall(_W + "p"))
                     for cell in row.findall(_W + "tc")]
                    for row in node.findall(_W + "tr")
                ])
    return blocks, images.values()


def _docx(path: Path, review=False):
    try:
        return _word(path, review)
    except (BadZipFile, KeyError, ET.ParseError, RuntimeError) as exc:
        raise ValueError(f"Cannot read Word document {path.name}: {exc}") from exc


def extract_docx(path: Path, dest: Path) -> Path:
    """Export review.txt plus referenced PNG/JPEG files to a fresh or empty directory."""
    path, dest = Path(path), Path(dest)
    blocks, images = _docx(path, review=True)
    dest.mkdir(parents=True, exist_ok=True)
    if any(dest.iterdir()):
        raise ValueError(f"Use an empty extraction directory: {dest}")
    lines = []
    for block in blocks:
        if isinstance(block, str):
            lines.append(block)
        else:
            lines.extend("\t".join(row) for row in block)
    for name, data in images:
        with (dest / name).open("xb") as image:
            image.write(data)
    out = dest / "review.txt"
    with out.open("x", encoding="utf-8") as fp:
        fp.write("\n".join(lines) + "\n")
    return out


def read_records(path: Path, *, allow_empty=False) -> list[dict]:
    """Parse structured reports. Business rules are checked by rdk_rules.build_drafts."""
    path = Path(path)
    ext = path.suffix.lower()
    if ext == ".docx":
        try:
            blocks, _ = _docx(path)
            tables = [block for block in blocks if isinstance(block, list)]
            text = "\n".join(block for block in blocks if isinstance(block, str))
            if tables:
                if any(s.strip() and not s.startswith("#") for s in text.splitlines()):
                    raise ValueError("Mixed paragraphs and tables")
                records = [r for table in tables for r in _table(table)]
            else:
                records = _paragraphs(text.splitlines())
        except ValueError as exc:
            raise ValueError(f"{exc}. For free-form DOCX use extract_docx first.") from exc
    elif ext == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as fp:
            try:
                records = _table(csv.reader(fp, strict=True))
            except csv.Error as exc:
                raise ValueError(f"Invalid CSV: {exc}") from exc
    elif ext in (".md", ".txt"):
        records = _paragraphs(path.read_text(encoding="utf-8-sig").splitlines())
    elif ext == ".json":
        data = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=_json_object)
        if not isinstance(data, list) or not all(isinstance(row, dict) for row in data):
            raise ValueError("Expected a JSON array of report objects")
        records = [_record(row.items(), f"Record {i}") for i, row in enumerate(data, 1)]
    else:
        raise ValueError("Use a .json, .csv, .md, .txt or .docx file")
    if not records and not (allow_empty and ext == ".json"):
        raise ValueError(f"No reports found in {path.name}")
    return records
