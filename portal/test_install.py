"""Offline transport and failure controls. Never uses a real home."""
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess, hashlib, json, os, sys
base=Path(__file__).resolve().parent
body=(base/'install.py').read_text()
items=[[s,'skills/core/'+s+'/SKILL.md',hashlib.sha256(s.encode()).hexdigest(),"raw"] for s in ['one','two']]
shim='''
import urllib.request, os, io
class Response(io.BytesIO):
    status = 200
if os.environ["CASE"]=="write_interrupt":
    sync=os.fsync
    def interrupt(fd):
        sync(fd)
        raise KeyboardInterrupt()
    os.fsync=interrupt
class Mock:
    def __init__(self, handler):
        self.handler=handler
    def open(self,url,timeout):
        name=url.split("/")[-2]
        case=os.environ["CASE"]
        if name=="skills-downloads" or case=="raw_redirect":
            target="https://release-assets.githubusercontent.com/a?sig=test"
            if case=="evil_redirect":target=target.replace(".com/",".com.example.org/")
            self.handler.redirect_request(urllib.request.Request(url),None,302,"",{},target)
            name=url.split("/")[-1].split("--")[0]
        if name=="two" and case=="interrupt":
            raise OSError()
        if name=="two" and case in ("bad","release_bad"):
            name="altered"
        return Response(name.encode())
urllib.request.build_opener = lambda *args: Mock(*args)
'''
for tool in ['.agents/skills','.claude/skills','.gemini/config/skills','.cursor/skills','.dsh/skills']:
    for case in ['ok','bad','interrupt','conflict','symlink','nested','traversal','shell','write_interrupt','release','release_bad','evil_redirect','raw_redirect','invalid_tool','bad_source','duplicate']:
        with TemporaryDirectory() as d:
            home=Path(d).resolve()
            dest=home/tool
            args=json.loads(json.dumps(items))
            if case=='traversal':args[1][1]='skills/../two/SKILL.md'
            if case=='shell':args[1][0]='two;echo'
            if case in ('conflict','symlink'):
                dest.mkdir(parents=True)
                if case=='conflict':(dest/'two').mkdir()
                else:(dest/'two').symlink_to(home/'missing')
            if case=='nested':(home/tool.split('/')[0]).symlink_to(home)
            if case in ("release","release_bad","evil_redirect"):
                for row in args:row[3]="release"
            if case=="bad_source":args[1][3]="https://example.org"
            if case=="duplicate":args[1]=args[0]
            folders=[".other","skills"] if case=="invalid_tool" else tool.split('/')
            script=shim+body.replace('INPUT',json.dumps(['a'*40,folders,args]))
            def run():
                return subprocess.run([sys.executable,'-I','-'],input=script,text=True,env={'HOME':str(home),'PATH':os.environ['PATH'],'CASE':case},capture_output=True,cwd=d).returncode
            def fingerprint():
                return [(p.relative_to(home),p.lstat().st_mode,p.read_bytes() if p.is_file() else None) for p in sorted(home.rglob('*'))]
            before=fingerprint()
            if case in ('ok','release'):
                assert run()==0
                for name,*_ in items:
                    assert (dest/name/'SKILL.md').read_text()==name
                before=fingerprint()
            assert run()!=0 and fingerprint()==before,(tool,case)
    print('PASS',tool,'16 cases: raw/release, redirect, write interruption, repeat refusal, hash, interruption, conflict, symlinks, traversal, shell input')
