"""只读拉取指定飞书问题表或视图，生成本地分流清单与 Jira 离线预览。"""

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from rdk_intake import CHECK_LINK, EXPORT_FIELDS, convert


def lark(cwd, action, *flags):
    # Launch npm's Node entry point directly on Windows to avoid cmd.exe processing URLs.
    wrapper = shutil.which("lark-cli.cmd")
    if wrapper:
        script = Path(wrapper).parent / "node_modules/@larksuite/cli/scripts/run.js"
        if not script.is_file() or not shutil.which("node"):
            raise ValueError("未找到 lark-cli 的 Node 入口，请检查本机安装")
        runner = [shutil.which("node"), str(script)]
    else:
        executable = shutil.which("lark-cli")
        if not executable:
            raise ValueError("未找到 lark-cli，请先在本机配置飞书 CLI")
        runner = [executable]
    result = subprocess.run([*runner, "base", action, "--as", "user", *flags], cwd=cwd,
                            capture_output=True, encoding="utf-8", errors="strict", timeout=180)
    if result.returncode:
        raise ValueError(f"飞书 {action} 读取失败（退出码 {result.returncode}），请核对登录、表格权限与列名")
    reply = json.loads(result.stdout)
    if not isinstance(reply, dict) or reply.get("ok") is False or reply.get("identity", "user") != "user":
        raise ValueError(f"飞书 {action} 未返回用户身份的成功结果")
    data = reply.get("data", reply)
    if not isinstance(data, dict):
        raise ValueError("无法解析飞书返回的数据")
    return data


def resolve(url, cwd):
    target = urlsplit(url)
    query = parse_qs(target.query, keep_blank_values=True)
    if (target.scheme != "https" or target.username is not None or target.fragment
            or not re.fullmatch(r"[\w.-]+\.(feishu\.cn|larksuite\.com|larkoffice\.com)", target.netloc, re.I)
            or not re.fullmatch(r"/base/[A-Za-z0-9]+/?", target.path)
            or set(query) - {"table", "view", "from"} or len(query.get("table", [])) != 1
            or len(query.get("view", [""])) != 1):
        raise ValueError("请使用带 table 参数的飞书多维表格网址，可选 view 参数。请勿使用表单或单条记录网址")
    table, view = query["table"][0], query.get("view", [""])[0]
    if not re.fullmatch(r"tbl[A-Za-z0-9]+", table) or ("view" in query and not re.fullmatch(r"vew[A-Za-z0-9]+", view)):
        raise ValueError("请核对表格与视图 ID")
    info = lark(cwd, "+url-resolve", "--url", url, "--format", "json")
    base = target.path.strip("/").split("/")[-1]
    if (info.get("base_token") != base or info.get("table_id") != table
            or info.get("block_type") != "table" or (view and info.get("view_id") != view)):
        raise ValueError("链接解析结果不符合指定的表格或视图，已停止读取")
    return base, table, view


def download(cwd, base, table, view):
    # Read only the columns in the intake contract. Older copies have no linked checklist.
    schema = lark(cwd, "+field-list", "--base-token", base, "--table-id", table, "--format", "json")
    available = {f["name"]: f["type"] for f in schema.get("fields", [])}
    missing = set(EXPORT_FIELDS) - available.keys()
    if missing:
        raise ValueError("指定表缺少收集字段 " + "、".join(sorted(missing)) + "，请核对收集表和列权限")
    projection = EXPORT_FIELDS + ((CHECK_LINK,) if available.get(CHECK_LINK) == "link" else ())
    flags = ["--base-token", base, "--table-id", table, "--format", "ndjson"]
    if view:
        flags += ["--view-id", view]
    for name in projection:
        flags += ["--field-id", name]
    source = cwd / "source.ndjson"
    offset, snapshot = 0, None
    with source.open("x", encoding="utf-8") as merged:
        while True:
            part = cwd / f"page-{offset}.ndjson"
            data = lark(cwd, "+record-list", *flags, "--offset", str(offset), "--output", "./" + part.name)
            context = data.get("query_context") or {}
            scope = "view_filtered_records" if view else "all_records"
            if (data.get("base_token") != base or data.get("table_id") != table
                    or context.get("record_scope") != scope or type(data.get("has_more")) is not bool):
                raise ValueError("飞书数据范围或分页信息不完整，未生成草稿")
            current = data.get("rev"), context
            if snapshot is not None and (snapshot != current or current[0] is None):
                raise ValueError("分页时表格版本或查询范围发生变化，请重新读取")
            snapshot = current
            count = data.get("records_count")
            if type(count) is not int or count < 0 or (count and set(projection) - set(data.get("columns", {}))):
                raise ValueError("导出条数或字段不完整，请检查问题表结构及列权限")
            actual = 0
            if count or part.exists():
                with part.open(encoding="utf-8-sig") as page:
                    for line in page:
                        if line.strip():
                            actual += 1
                            merged.write(line.rstrip("\r\n") + "\n")
            if actual != count:
                raise ValueError("导出记录数与清单不一致，请重新读取")
            if not data["has_more"]:
                return source
            next_offset = data.get("next_offset")
            if not count or type(next_offset) is not int or next_offset <= offset:
                raise ValueError("飞书未给出有效的下一页位置，已停止，未使用截断的数据")
            offset = next_offset


def collect(url, dest, history=None):
    work = Path("work").resolve()
    dest = dest.resolve()
    if dest.exists() or work not in dest.parents:
        raise ValueError("请使用当前工作区 work/ 下全新的批次目录")
    work.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=work, prefix=".collect-") as temp:
        cwd = Path(temp)
        base, table, view = resolve(url, cwd)
        source = download(cwd, base, table, view)
        result = convert(source, dest, history)
        source.replace(dest / "source.ndjson")
    return ("指定视图内" if view else "指定表内") + result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", help="带 table 参数的 Base 链接，可带 view 参数限定视图")
    parser.add_argument("dest", type=Path, help="当前工作区内全新的 work/<批次> 目录")
    parser.add_argument("--history", type=Path, help="可选的历史原问题 JSON 数组")
    args = parser.parse_args(argv)
    try:
        print(collect(args.url, args.dest, args.history))
        print("原始记录与分流清单保存在", args.dest)
    except subprocess.TimeoutExpired:
        print("飞书只读请求超时，未生成草稿", file=sys.stderr)
        return 1
    except (ValueError, OSError) as exc:
        print(f"整理失败，{exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    sys.exit(main())
