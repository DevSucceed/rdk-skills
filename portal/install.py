# 仅保存核验后的 SKILL.md，不执行远端内容。
import ctypes
import fcntl
import hashlib
import json
import os
import re
import secrets
import signal
import stat
import sys
import time
import urllib.request
from urllib.parse import urlsplit

revision, folders, items, mode = INPUT
allowed = ALLOWLIST
os.umask(0o077)
flags = os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY
release = "https://github.com/DevSucceed/rdk-skills/releases/download/skills-downloads/"
catalog = "https://devsucceed.github.io/rdk-skills/catalog.json"


def require(ok):
    if not ok:
        raise ValueError("来源、目录或权限不安全")


class AssetRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        dst = urlsplit(newurl)
        require(req.full_url.startswith(release) and dst.scheme == "https"
                and dst.netloc in ("release-assets.githubusercontent.com", "objects.githubusercontent.com")
                and not dst.fragment and "\\" not in newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url, limit=1048576):
    with urllib.request.build_opener(AssetRedirect()).open(url, timeout=25) as response:
        data = response.read(limit + 1)
        require(response.status == 200 and len(data) <= limit)
        return data


def asset(name, digest):
    require(re.fullmatch("[0-9a-f]{64}", digest))
    return release + name + "--" + digest[:8] + ".SKILL.md"


def unique(pairs):
    require(len(pairs) == len(dict(pairs)))
    return dict(pairs)


def sources():
    require(mode in ("first", "upgrade", "refresh") and re.fullmatch("[0-9a-f]{40}", revision))
    require(folders in ([".agents", "skills"], [".claude", "skills"], [".cursor", "skills"],
                        [".dsh", "skills"], [".gemini", "config", "skills"]))
    require(items and [folders, [row[:2] for row in items]] == allowed)
    result = {}
    for name, path, digest, source in items:
        require(source in ("release", "raw") and re.fullmatch("[a-z0-9]+(-[a-z0-9]+)*", name)
                and len(name) <= 64 and name not in result
                and re.fullmatch(r"skills/(?:[A-Za-z0-9_-]+/)+SKILL\.md", path)
                and path.split("/")[-2] == name)
        url = asset(name, digest)
        if source == "raw":
            url = "https://raw.githubusercontent.com/DevSucceed/rdk-skills/" + revision + "/" + path
        result[name] = (url, digest)
    if mode == "refresh":
        current = json.loads(fetch(catalog, 8388608), object_pairs_hook=unique)
        require(re.fullmatch("[0-9a-f]{40}", current["rev"]))
        for name, path, *_ in items:
            require(re.fullmatch("dev-[a-z0-9-]+", name))
            row, = [r for r in current["items"] if r["name"] == name]
            url = asset(name, row["sha"])
            require(row["file"] == path and row["source"] == "release" and row["downloadUrl"] == url)
            result[name] = (url, row["sha"])
    return result


def secure(info):
    require(info.st_uid == os.getuid() and not info.st_mode & 0o7022)


def directory(parent, part):
    fd = os.open(part, flags, dir_fd=parent)
    try:
        secure(os.fstat(fd))
        return fd
    except BaseException:
        os.close(fd)
        raise


def entry(parent, name):
    try:
        return os.stat(name, dir_fd=parent, follow_symlinks=False)
    except FileNotFoundError:
        return None


def same(parent, name, fd):
    info = entry(parent, name)
    return info is not None and os.path.samestat(info, os.fstat(fd))


def inspect(fd):
    for part in os.listdir(fd):
        info = entry(fd, part)
        secure(info)
        require(info.st_dev == os.fstat(fd).st_dev)
        if stat.S_ISDIR(info.st_mode):
            child = directory(fd, part)
            try:
                inspect(child)
            finally:
                os.close(child)
        else:
            require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1)


def matches(fd, digest):
    with os.fdopen(os.open("SKILL.md", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd), "rb") as stream:
        info = os.fstat(stream.fileno())
        secure(info)
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
        return hashlib.sha256(stream.read(1048577)).hexdigest() == digest and info.st_size <= 1048576


# Atomic, no-clobber rename. Refuse unsupported kernels and filesystems.
def move(base, src, dst, fd):
    require(same(base, src, fd))
    libc = ctypes.CDLL(None, use_errno=True)
    if sys.platform == "darwin":
        rename, option = libc.renameatx_np, 4  # RENAME_EXCL
    else:
        rename, option = libc.renameat2, 1  # RENAME_NOREPLACE
    if rename(base, os.fsencode(src), base, os.fsencode(dst), option):
        raise OSError(ctypes.get_errno(), "原子切换失败")
    require(same(base, dst, fd))


def restore(base, row):
    name, backup, stage = row["name"], row["backup"], row["stage"]
    new, old = row.get("new"), row.get("old")
    if new is not None and same(base, name, new):
        move(base, name, stage, new)
    if old is not None and same(base, backup, old):
        move(base, backup, name, old)
        os.fchmod(old, row["permissions"])
    if new is not None and same(base, stage, new):
        if "file" in row and same(new, "SKILL.md", row["file"]):
            os.unlink("SKILL.md", dir_fd=new)
        os.rmdir(stage, dir_fd=base)


def install():
    plan = sources()
    home = os.environ.get("HOME", "")
    require(home.startswith("/") and home != "/" and os.path.realpath(home) == home)
    handles, created, changes = [], [], []
    try:
        base = directory(None, home)
        handles.append(base)
        for part in folders:
            if entry(base, part) is None:
                os.mkdir(part, 0o700, dir_fd=base)
                created.append((base, part, entry(base, part)))
            base = directory(base, part)
            handles.append(base)
        fcntl.flock(base, fcntl.LOCK_EX | fcntl.LOCK_NB)
        suffix = time.strftime(".bak.%Y%m%d%H%M%S")
        for name, (url, digest) in plan.items():
            row = dict(name=name, url=url, digest=digest, backup=name + suffix,
                       stage=".rdk-stage-" + secrets.token_hex(16))
            if entry(base, name) is not None:
                if mode == "first":
                    sys.exit("已有目录，整批停止。需要替换时请显式选择安全升级。")
                old = directory(base, name)
                handles.append(old)
                inspect(old)
                if mode == "refresh" and matches(old, digest):
                    continue
                require(entry(base, row["backup"]) is None)
                row.update(old=old, permissions=stat.S_IMODE(os.fstat(old).st_mode))
            else:
                require(mode != "refresh")  # never recreate a removed Skill
            changes.append(row)
        for row in changes:
            if "old" in row:
                move(base, row["name"], row["backup"], row["old"])
                os.fchmod(row["old"], 0o700)
        for row in changes:
            data = fetch(row["url"])
            require(hashlib.sha256(data).hexdigest() == row["digest"])
            os.mkdir(row["stage"], 0o700, dir_fd=base)
            new = row["new"] = directory(base, row["stage"])
            handles.append(new)
            fd = row["file"] = os.open("SKILL.md", os.O_WRONLY | os.O_CREAT | os.O_EXCL |
                                       os.O_NOFOLLOW, 0o600, dir_fd=new)
            handles.append(fd)
            with os.fdopen(fd, "wb", closefd=False) as out:
                require(out.write(data) == len(data))
                out.flush()
                os.fsync(fd)
            require(matches(new, row["digest"]))
        for row in changes:
            move(base, row["stage"], row["name"], row["new"])
    except BaseException:
        incomplete = False
        for row in reversed(changes):
            try:
                restore(base, row)
            except Exception:
                incomplete = True
        for parent, part, info in reversed(created):
            try:
                if os.path.samestat(info, entry(parent, part)):
                    os.rmdir(part, dir_fd=parent)
            except OSError:
                pass
        if incomplete:
            sys.exit("回退受阻，已保留现场。请检查同级备份与目录占用。")
        raise
    finally:
        for fd in reversed(handles):
            os.close(fd)
    if changes:
        print("安装完成", ", ".join(r["name"] for r in changes))


def interrupt(*_):
    raise KeyboardInterrupt()


signal.signal(signal.SIGTERM, interrupt)
try:
    install()
except (Exception, KeyboardInterrupt):
    sys.exit("安装停止，请核对下载、摘要、工具与目录权限。")
