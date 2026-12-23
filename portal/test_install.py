"""Offline transport and failure controls. Never uses a real home."""
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess, hashlib, json, os, sys
base=Path(__file__).resolve().parent
body=(base/'install.py').read_text()
items=[[s,'skills/core/'+s+'/SKILL.md',hashlib.sha256(s.encode()).hexdigest()] for s in ['one','two']]
shim='''
import urllib.request, os, io
class Response(io.BytesIO):
    status = 200
class Mock:
    def open(self,url,timeout):
        name=url.split("/")[-2]
        if name=="two" and os.environ["CASE"]=="interrupt":
            raise OSError()
        if name=="two" and os.environ["CASE"]=="bad":
            name="altered"
        return Response(name.encode())
urllib.request.build_opener = lambda *args: Mock()
'''
for tool in ['.agents/skills','.claude/skills','.gemini/config/skills','.cursor/skills']:
    for case in ['ok','bad','interrupt','conflict','symlink','nested','traversal','shell']:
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
            script=shim+body.replace('INPUT',json.dumps(['a'*40,tool.split('/'),args]))
            def run():
                return subprocess.run([sys.executable,'-I','-'],input=script,text=True,env={'HOME':str(home),'PATH':os.environ['PATH'],'CASE':case},capture_output=True,cwd=d).returncode
            def fingerprint():
                return [(p.relative_to(home),p.lstat().st_mode,p.read_bytes() if p.is_file() else None) for p in sorted(home.rglob('*'))]
            before=fingerprint()
            if case=='ok':
                assert run()==0
                for name,_,_ in items:
                    assert (dest/name/'SKILL.md').read_text()==name
                before=fingerprint()
            assert run()!=0 and fingerprint()==before,(tool,case)
    print('PASS',tool,'isolated copy, repeat refusal, hash, interruption, conflict, symlinks, traversal, shell input')
