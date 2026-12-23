import hashlib, os, re, sys, urllib.request
from urllib.parse import urlsplit

# 只读取公开 Release 或固定提交的 Markdown。不会运行下载内容。
revision, folders, items = INPUT
flags = os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY
os.umask(0o077)
if not re.fullmatch("[0-9a-f]{40}", revision):
    sys.exit("版本无效")
if folders not in ([".agents", "skills"], [".claude", "skills"], [".cursor", "skills"], [".dsh", "skills"], [".gemini", "config", "skills"]):
    sys.exit("工具目录无效")
class AssetRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        dst = urlsplit(newurl)
        if (not req.full_url.startswith(release) or dst.scheme != "https"
            or dst.netloc not in ("release-assets.githubusercontent.com", "objects.githubusercontent.com")
            or dst.fragment or "\\" in newurl):
            raise ValueError("拒绝重定向")
        return super().redirect_request(req, fp, code, msg, headers, newurl)
release = "https://github.com/DevSucceed/rdk-skills/releases/download/skills-downloads/"
opener = urllib.request.build_opener(AssetRedirect())
sources = {}
for name, path, digest, source in items:
    if (source not in ('release','raw') or not re.fullmatch("[a-z0-9]+(-[a-z0-9]+)*", name) or len(name)>64 or name in sources
        or not re.fullmatch(r"skills/(?:[A-Za-z0-9_-]+/)+SKILL\.md", path)
        or path.split("/")[-2] != name or not re.fullmatch("[0-9a-f]{64}",digest)):
        sys.exit("来源参数无效")
    url = "https://raw.githubusercontent.com/DevSucceed/rdk-skills/" + revision + "/" + path
    if source == "release":
        url = release + name + "--" + digest[:8] + ".SKILL.md"
    with opener.open(url,timeout=25) as response:
        data = response.read(1048577)
        if response.status != 200 or len(data)>1048576 or hashlib.sha256(data).hexdigest()!=digest:
            sys.exit("下载或校验失败，未安装")
    sources[name]=data

home = os.environ.get("HOME","")
if not home.startswith("/") or ".." in home.split("/"):
    sys.exit("请检查 HOME")
fds, made, files = [], [], []
def descend(parent, part):
    try:
        fd = os.open(part,flags,dir_fd=parent)
    except FileNotFoundError:
        os.mkdir(part,0o700,dir_fd=parent)
        made.append((parent,part))
        fd = os.open(part,flags,dir_fd=parent)
    fds.append(fd)
    return fd
try:
    if os.path.realpath(home) != home:
        sys.exit("请使用真实主目录")
    base = os.open(home,flags)
    fds.append(base)
    if os.fstat(base).st_uid!=os.getuid():
        sys.exit("请确认个人主目录")
    for part in folders:
        base=descend(base,part)
        info=os.fstat(base)
        if info.st_uid!=os.getuid() or info.st_mode & 0o022:
            sys.exit("请检查目标目录权限")
    for name in sources:
        try:
            os.stat(name,dir_fd=base,follow_symlinks=False)
        except FileNotFoundError:
            continue
        sys.exit(name+" 已存在，整批停止。请备份后再更新。")
    for name,data in sources.items():
        os.mkdir(name,0o700,dir_fd=base)
        made.append((base,name))
        fd=os.open(name,flags,dir_fd=base)
        fds.append(fd)
        with os.fdopen(os.open("SKILL.md",os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600,dir_fd=fd),"wb") as out:
            files.append((fd,"SKILL.md"))
            out.write(data)
            out.flush()
            os.fsync(out)
except BaseException:
    for parent,name in reversed(files):
        os.unlink(name,dir_fd=parent)
    for parent,name in reversed(made):
        os.rmdir(name,dir_fd=parent)
    raise
finally:
    for fd in reversed(fds):
        os.close(fd)
print("安装完成",", ".join(sources))
