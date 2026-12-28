"""Keep the trusted Jira origin in the user's profile, never in a report or checkout."""

import re
from pathlib import Path
from urllib.parse import urlsplit


SITE_FILE = Path.home() / ".config" / "dev-rdk-doc-jira-helper" / "server"
PAT_PATH = "/secure/ViewProfile.jspa?selectedTab=com.atlassian.pats.pats-plugin"


def origin(value: str) -> str:
    """Accept a DNS HTTPS origin with an optional port, without userinfo or paths."""
    message = "请核对 Jira 服务地址。只填 https://主机名 和可选端口，不要填页面路径、账号或令牌。"
    if not isinstance(value, str) or not re.fullmatch(
            r"https://[a-zA-Z0-9.-]+(?::[0-9]{1,5})?/?", value, re.I):
        raise ValueError(message)
    parts = urlsplit(value)
    host = parts.hostname
    if (not host or len(host) > 253 or any(not re.fullmatch(
            r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label) for label in host.split("."))):
        raise ValueError(message)
    try:
        port = parts.port
    except ValueError:
        raise ValueError(message) from None
    if port == 0:
        raise ValueError(message)
    return "https://" + host + (f":{port}" if port and port != 443 else "")


def load_server(*, setup=False):
    try:
        return origin(SITE_FILE.read_text(encoding="utf-8").rstrip("\r\n"))
    except FileNotFoundError:
        if setup:
            return configure()
        raise ValueError("尚未设置 Jira 地址。请在本机运行 configure 或双击 connect-jira.cmd。") from None


def configure(value=None):
    """Only explicit setup can pin a destination. Never replace an existing origin."""
    if value is None:
        value = input("Jira 服务地址（https://主机名，可含端口，请勿输入令牌）> ").strip()
    base = origin(value)
    SITE_FILE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        with SITE_FILE.open("x", encoding="utf-8") as stream:
            stream.write(base + "\n")
    except FileExistsError:
        if load_server() != base:
            raise ValueError(f"本机已绑定其他 Jira 地址，未更改。请先人工核对 {SITE_FILE}。") from None
    return base
