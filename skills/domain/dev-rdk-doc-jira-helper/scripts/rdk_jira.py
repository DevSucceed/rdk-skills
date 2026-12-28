"""Turn RDK Docs feedback into a reviewed batch of MANUAL Bugs."""

import argparse
import os
import sys
import webbrowser
from pathlib import Path

from rdk_api import Jira, JiraError, discover
from rdk_auth import forget_token, get_token, prompt_token, save_token
from rdk_batch import approval, plan, submit, verify
from rdk_input import extract_docx, read_records
from rdk_rules import affected_versions
from rdk_review import write_review
from rdk_site import PAT_PATH, configure, load_server


def parser():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="command", required=True)
    config = commands.add_parser("configure", help="Pin the trusted HTTPS Jira origin for this user")
    config.add_argument("server", nargs="?", help="Server origin only, never a PAT")
    login = commands.add_parser("login", help="Verify a PAT and save it in Windows Credential Manager")
    login.add_argument("--open-browser", action="store_true", help="Open the personal token settings page")
    commands.add_parser("forget", help="Remove the saved Windows credential only")
    auth = argparse.ArgumentParser(add_help=False)
    auth.add_argument("--no-prompt", action="store_true",
                      help="Use JIRA_PAT or a saved Windows credential without prompting")
    commands.add_parser("doctor", parents=[auth], help="Read Jira permissions and field options using a PAT")
    extract = commands.add_parser("extract", help="Extract a Word document and images for review")
    extract.add_argument("source", type=Path)
    extract.add_argument("dest", type=Path, help="New or empty output directory")
    for name, help_text in (
        ("preview", "Offline preview of structured findings"),
        ("check", "Read live fields and search for duplicates. No Jira writes"),
        ("submit", "Recheck and post the reviewed batch to MANUAL"),
        ("verify", "Read back previously created issues and compare them to local drafts"),
    ):
        cmd = commands.add_parser(name, help=help_text, parents=[] if name == "preview" else [auth])
        cmd.add_argument("source", type=Path, help="DOCX, Markdown, text, CSV or JSON")
        cmd.add_argument("--only", type=int, nargs="+", help="Use these grouped draft numbers")
        if name == "submit":
            cmd.add_argument("--confirm", required=True, help="Review code printed by check")
        else:
            cmd.add_argument("--out", type=Path, help="New HTML review page (.html) or Markdown file (.md)")
            cmd.add_argument("--notes", type=Path, help="Local review evidence and related issues (JSON, HTML only)")
    return cli


def render(items, context=None):
    lines = ["# RDK 在线手册（MANUAL）· Bug 审核清单", ""]
    if context:
        lines += [f"账号 **{context.user}** · {context.base} · 本次检查未写入 Jira。", ""]
    else:
        lines += ["离线预览，尚未核验 Jira 账号和在线版本选项，未查重，未提交。", ""]
    examples = any(i["action"] == "example" for i in items)
    if examples:
        lines += ["**示例地址不能提交。** 请将 .invalid 链接替换为实际页面后重新检查。", ""]
    actions = {"preview": "离线预览", "create": "待创建", "done": "已提交",
               "resume": "只补传截图", "duplicate": "重复，跳过", "example": "仅演示"}
    for item in items:
        draft = item["draft"]
        lines += [f"## 草稿 {item['index']} · {actions[item['action']]}", "",
                  f"组件 **{draft['component']}** · 严重程度 **{draft['severity']}** · 影响版本 **{'、'.join(affected_versions(draft))}**", ""]
        lines += ["来源记录 " + "、".join(map(str, item["sources"])), ""]
        # Literal blocks keep copied Markdown and Jira markup inert in the preview.
        text = draft["summary"] + "\n\n" + draft["description"]
        lines += ["    " + line if line else "" for line in text.splitlines()]
        for f in item["files"]:
            status = ""
            if item["action"] == "resume":
                status = " · 待补传" if f in item["remaining"] else " · 已上传"
            lines += [f"    {f['ref']}  →  {f['name']} ({f['size']} bytes){status}"]
        if item["key"]:
            lines += [f"    {context.base}/browse/{item['key']}"]
        for m in item["matches"]:
            label = "标题和描述一致" if m["exact"] else "请核对疑似重复项"
            lines += [f"    {label} · {context.base}/browse/{m['key']} · {m['summary']}"]
        lines += [""]
    if context:
        creates = sum(i["action"] == "create" for i in items)
        resumes = sum(i["action"] == "resume" for i in items)
        lines += [f"**待创建 {creates} 单 · 待补传 {resumes} 单 · 跳过 {len(items)-creates-resumes} 单**", ""]
        if not examples and creates + resumes:
            if any(i["matches"] for i in items):
                lines += ["请核对相关工单，使用 --only 选择确需提交的草稿。", ""]
            lines += [f"审核码（Review code）`{approval(context, items)}`"]
    return "\n".join(lines).rstrip() + "\n"


def login_server():
    if sys.platform != "win32":
        raise ValueError("login 仅用于 Windows。请运行 configure，再通过本机 JIRA_PAT 使用 doctor。")
    if not sys.stdin or not sys.stdin.isatty():
        raise ValueError("请在本机交互式终端中登录。")
    return load_server(setup=True)


def run(args):
    if args.command == "extract":
        print(extract_docx(args.source, args.dest))
        return
    if args.command == "configure":
        print("本机 Jira 地址已绑定", configure(args.server))
        return
    if args.command == "forget":
        forget_token(load_server())
        print("Local Jira credential removed. The server token is unchanged.")
        return
    if args.command in ("login", "doctor"):
        if args.command == "login":
            base = login_server()
            print(f"请确认这是团队的 Jira 服务地址 {base} 。如有疑问，按 Ctrl+C 停止。")
            if args.open_browser:
                print("个人访问令牌页面", base + PAT_PATH, flush=True)
                webbrowser.open(base + PAT_PATH)
            token = prompt_token(base)
        else:
            base = load_server()
            token = get_token(base, allow_prompt=not args.no_prompt)
        ctx = discover(Jira(token, base))
        print(f"{ctx.user} 已通过 {ctx.base} 认证。MANUAL 项目浏览和通用建单权限检查通过。")
        print("已读取 Bug 创建字段。只读检查无法确认 Bug 角色权限，提交时由 Jira 校验。")
        print(f"{ctx.severity_id} · " + ", ".join(ctx.severities))
        print("Components · " + ", ".join(ctx.components))
        print("Affects Versions · " + ", ".join(ctx.versions))
        print(f"Screenshot limit · {ctx.upload_limit} bytes" if ctx.upload_limit else "Attachments unavailable")
        if args.command == "login":
            save_token(base, token)
            print("已将验证通过的 PAT 保存到 Windows 凭据管理器。")
            if os.environ.get("JIRA_PAT"):
                print("注意，本机 JIRA_PAT 优先于保存的令牌。请用 doctor 核对实际账号。")
        return

    partial = args.command == "preview" and args.notes is not None and not args.only
    records = read_records(args.source, allow_empty=partial)
    folder = args.source.resolve().parent
    jira = ctx = None
    if args.command != "preview":
        base = load_server()
        jira = Jira(get_token(base, allow_prompt=not args.no_prompt), base)
        ctx = discover(jira)
    if args.command == "verify":
        items = verify(records, folder, jira, ctx, args.only)
        if args.out or args.notes:
            if not args.out or args.out.suffix.lower() != ".html":
                raise ValueError("verify 请使用 --out 指定新的 .html 文件。")
            path = write_review(args.out, folder, items, ctx, "", args.notes)
            print(f"已保存回读清单至 {path}")
        return
    if partial and not records:
        path = write_review(args.out, folder, [], None, "", args.notes)
        print(f"没有可提交的草稿。未纳入的问题见 {path}")
        return
    items = plan(records, folder, jira, ctx, args.only)
    if args.command == "submit":
        submit(jira, ctx, items, folder, args.confirm)
        return
    review = render(items, ctx)
    print(review, flush=True)
    out = write_review(args.out, folder, items, ctx, review, args.notes)
    if out:
        print(f"审核清单已保存至 {out}")


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        run(args)
        return 0
    except (KeyError, TypeError, AttributeError) as exc:
        print(f"Unexpected data format ({exc}). Check the input and Jira API response.", file=sys.stderr)
    except (EOFError, KeyboardInterrupt):
        print("操作中断。若已开始提交，请先查回执和 Jira。", file=sys.stderr)
    except (ValueError, JiraError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    sys.exit(main())
