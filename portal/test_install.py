"""Offline transport and failure controls. Never uses a real home."""
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess, hashlib, json, os, sys
base=Path(__file__).resolve().parent
body=(base/'install.py').read_text()
items=[[s,'skills/core/'+s+'/SKILL.md',hashlib.sha256(s.encode()).hexdigest(),"raw"] for s in ['one','two']]
shim='''
import urllib.request, os, io
os.umask(0o002)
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
os.umask(0o077)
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
            script=shim+body.replace('INPUT',json.dumps(['a'*40,folders,args,'first'])).replace('ALLOWLIST',json.dumps([folders,[x[:2] for x in args]]))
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

# Simulate only the public catalogue and release transport. No network fallback.
import ast, fcntl, plistlib, stat
os.umask(0o002)
tools=['.agents/skills','.claude/skills','.gemini/config/skills','.cursor/skills','.dsh/skills']
mock='''
import urllib.request, os, io, time, json, hashlib, stat
from pathlib import Path
case=os.environ["CASE"]
dest=Path(os.environ["HOME"])/os.environ["TOOL"]
time.strftime=lambda *_:".bak.20251231160000"
if case=="write":
    os.fsync=lambda *_:(_ for _ in ()).throw(OSError())
if case=="uid":
    os.getuid=lambda:987654321
class Response(io.BytesIO):
    status=200
class Mock:
    def __init__(self,handler):self.handler=handler
    def open(self,url,timeout):
        prefix="https://github.com/DevSucceed/rdk-skills/releases/download/skills-downloads/"
        if url=="https://devsucceed.github.io/rdk-skills/catalog.json":
            data=[]
            for name in ("dev-one","dev-two","dev-unselected"):
                digest=hashlib.sha256((name if case=="unchanged" else name+"-new").encode()).hexdigest()
                data.append(dict(name=name,file="skills/core/"+name+"/SKILL.md",sha=digest,source="release",
                                 downloadUrl=prefix+name+"--"+digest[:8]+".SKILL.md"))
            if case=="outside":data[0]["file"]="../dev-one/SKILL.md"
            if case=="spoof":data[0]["downloadUrl"]+="?other"
            if case=="alias":data[0]["name"]="dev-other"
            if case=="collision":data.append(data[0])
            if case=="raw":data[0]["source"]="raw"
            if case=="short":data[0]["sha"]=data[0]["sha"][:8]
            if case=="redirect":
                self.handler.redirect_request(urllib.request.Request(url),None,302,"",{},"https://objects.githubusercontent.com/file")
            return Response(json.dumps(dict(rev="b"*40,items=data)).encode())
        assert url.startswith(prefix) and case!="unchanged"
        name=url.split("/")[-1].split("--")[0]
        assert name in ("dev-one","dev-two")
        if case!="fresh":
            for skill in ["dev-one","dev-two"]:
                assert not (dest/skill).exists()
                assert stat.S_IMODE((dest/(skill+".bak.20251231160000")).stat().st_mode)==0o700
        if name=="dev-two" and case=="offline":raise OSError()
        if name=="dev-two" and case=="hash":return Response(b"tampered")
        return Response((name+"-new").encode())
urllib.request.build_opener=lambda handler:Mock(handler)
'''
switch='''
real_move=move
def move(base,src,dst,fd):
    if src.startswith(".rdk-stage-") and dst=="dev-two" and case=="occupied":
        os.mkdir(dst,0o700,dir_fd=base)
    if src.startswith(".rdk-stage-") and dst=="dev-two" and case=="switch":
        raise OSError()
    return real_move(base,src,dst,fd)
'''
def payload(tool,mode):
    rows=[[n,'skills/core/'+n+'/SKILL.md',hashlib.sha256((n+'-new').encode()).hexdigest(),'release']
          for n in ['dev-one','dev-two']]
    return [rev,tool.split('/'),rows,mode]

rev='a'*40

def runner(script,home,case,tool):
    env={'HOME':str(home),'PATH':'/nonexistent','CASE':case,'TOOL':tool}
    return subprocess.run([sys.executable,'-I','-'],input=script,text=True,env=env,capture_output=True,cwd=home)

cases=['ok','fresh','offline','hash','switch','write','link','nested_link','hardlink','unsafe','mode','privileged',
       'uid','collision_backup','locked','bad_hash','outside_path','selection','tool_change','home_mode','foreign_file','occupied']
refresh=['ok','offline','hash','switch','write','unchanged','outside','spoof','alias','collision','raw','short','redirect','missing','selection']
for tool in tools:
    for mode,case_list in [('upgrade',cases),('refresh',refresh)]:
        for case in case_list:
            with TemporaryDirectory() as d:
                home=Path(d).resolve()
                dest=home/tool
                dest.mkdir(parents=True,mode=0o700)
                for parent in dest.parents:
                    if parent==home:break
                    parent.chmod(0o700)
                config=payload(tool,mode)
                allow=[config[1],[r[:2] for r in config[2]]]
                for n,*_ in config[2]:
                    if case=='fresh' or (n=='dev-two' and case=='missing'):continue
                    folder=dest/n
                    folder.mkdir(mode=0o755)
                    (folder/'SKILL.md').write_text(n)
                    (folder/'SKILL.md').chmod(0o644)
                    (folder/'extra').write_text('keep')
                    (folder/'extra').chmod(0o600)
                personal=dest/'personal'
                personal.mkdir()
                (personal/'private').symlink_to(home/'missing')
                second=dest/'dev-two'
                if case=='unsafe':second.chmod(0o777)
                if case=='home_mode':home.chmod(0o775)
                if case=='mode':dest.chmod(0o775)
                if case=='privileged':(second/'extra').chmod(0o666)
                if case=='link':
                    second.rename(dest/'old')
                    second.symlink_to(dest/'old')
                if case=='nested_link':(second/'link').symlink_to(home/'missing')
                if case=='hardlink':os.link(second/'extra',second/'other')
                if case=='collision_backup':(dest/'dev-two.bak.20251231160000').mkdir()
                if case=='foreign_file':
                    second.rename(dest/'old')
                    second.write_text('occupied')
                if case=='bad_hash':config[2][0][2]='a'*8
                if case=='outside_path':config[2][0][1]='skills/../dev-one/SKILL.md'
                if case=='selection':config[2].pop()
                if case=='tool_change':config[1]=['.other','skills']
                if case=='locked':
                    lock=os.open(dest,os.O_RDONLY|os.O_DIRECTORY)
                    fcntl.flock(lock,fcntl.LOCK_EX)
                code=body.replace('INPUT',json.dumps(config)).replace('ALLOWLIST',json.dumps(allow))
                code=mock+code.replace('def install():',switch+'\ndef install():')
                def tree():
                    return [(str(p.relative_to(home)),p.lstat().st_mode,p.lstat().st_ino,
                             p.read_bytes() if stat.S_ISREG(p.lstat().st_mode) else None)
                            for p in sorted(home.rglob('*'))]
                start=tree()
                r=runner(code,home,case,tool)
                if case=='locked':os.close(lock)
                if case=='occupied':
                    assert r.returncode!=0 and '回退受阻' in r.stderr
                    assert second.is_dir() and not list(second.iterdir())
                    assert (dest/'dev-one/SKILL.md').read_text()=='dev-one'
                    backup=dest/'dev-two.bak.20251231160000'
                    assert (backup/'SKILL.md').read_text()=='dev-two' and stat.S_IMODE(backup.stat().st_mode)==0o700
                elif case in ('ok','fresh'):
                    assert r.returncode==0,(tool,mode,case,r.stderr)
                    for name,*_ in config[2]:
                        assert (dest/name/'SKILL.md').read_text()==name+'-new'
                        assert stat.S_IMODE((dest/name/'SKILL.md').stat().st_mode)==0o600
                        if case!='fresh':
                            backup=dest/(name+'.bak.20251231160000')
                            assert (backup/'extra').read_text()=='keep' and (backup/'SKILL.md').read_text()==name
                            assert stat.S_IMODE(backup.stat().st_mode)==0o700
                    assert [x for x in start if 'personal' in x[0]]==[x for x in tree() if 'personal' in x[0]]
                else:
                    assert (r.returncode==0)==(case=='unchanged') and start==tree(),(tool,mode,case,r.stderr)
                    if case=='unchanged':assert not r.stdout and not r.stderr
        print('PASS',tool,mode,len(case_list),'umask 002, inode + contents + modes, unrelated targets unchanged')

# Intercept every service call, including uninstall. Never dispatch to a real daemon.
service_mock='''
import sys,subprocess,json
sys.platform=SYSTEM
def service(args,check):
    print(json.dumps(args))
    if args[0] not in ("launchctl","systemctl"):raise AssertionError()
subprocess.run=service
'''
for platform in ['darwin','linux']:
    for tool in tools:
        with TemporaryDirectory() as d:
            home=Path(d).resolve()
            name=tool.split('/')[0][1:]
            label='io.github.devsucceed.rdk-refresh-'+name
            config=payload(tool,'refresh')
            allow=[config[1],[r[:2] for r in config[2]]]
            worker=body.replace('INPUT',json.dumps(config)).replace('ALLOWLIST',json.dumps(allow))
            prefix=service_mock.replace('SYSTEM',repr(platform))
            setup=(base/'schedule.py').read_text().replace('SETTINGS',json.dumps([platform,name,worker]))
            remove=';'.join((base/'remove.py').read_text().replace('TARGET',json.dumps([platform,name])).strip().splitlines())
            assert "'" not in remove
            ast.parse(remove)
            r=runner(prefix+setup,home,'setup',tool)
            assert r.returncode==0 and label in r.stdout,(platform,tool,r.stderr)
            script=home/'.config'/label/'refresh.py'
            assert script.read_text().endswith(worker)
            ast.parse(script.read_text())
            if platform=='darwin':
                plist=plistlib.loads((home/'Library/LaunchAgents'/(label+'.plist')).read_bytes())
                assert plist['ProgramArguments'][1:]==['-I',str(script)] and plist['Label']==label
            else:
                units=home/'.config/systemd/user'
                assert str(script) in (units/(label+'.service')).read_text()
                assert '09:15:00' in (units/(label+'.timer')).read_text()
            assert runner(prefix+setup,home,'repeat',tool).returncode!=0
            keep=script.parent/'mine'
            keep.write_text('preserve')
            r=runner(prefix+remove,home,'off',tool)
            assert r.returncode==0 and label in r.stdout,(platform,tool,r.stderr)
            assert [p for p in home.rglob('*') if p.is_file()]==[keep]
    print('PASS',platform,'5 isolated schedules, syntax, repeat refusal, scoped uninstall')
print('PASS total',5*(16+len(cases)+len(refresh)+2),'offline scenarios',sys.platform,sys.version.split()[0])
