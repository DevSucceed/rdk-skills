import os,sys,subprocess,pathlib,stat
platform,tool=TARGET
mac=platform=="darwin"
label="io.github.devsucceed.rdk-refresh-"+tool
home=pathlib.Path(os.environ["HOME"])
script=home/".config"/label/"refresh.py"
root=home/".config/systemd/user"
paths=[script]+([home/"Library/LaunchAgents"/(label+".plist")] if mac else [root/(label+ext) for ext in [".service",".timer"]])
parents={p for f in paths for p in f.parents if p==home or home in p.parents}
safe=lambda p:p.lstat().st_uid==os.getuid() and not p.lstat().st_mode&0o7022
valid=sys.platform==platform and tool in ("agents","claude","gemini","cursor","dsh") and home.is_absolute() and home!=home.parent and home.resolve()==home and all(safe(p) and stat.S_ISDIR(p.lstat().st_mode) for p in parents)
valid and all(safe(p) and stat.S_ISREG(p.lstat().st_mode) and p.lstat().st_nlink==1 and (("<string>"+label+"</string>") in p.read_text() if p.suffix==".plist" else p.read_bytes().startswith(("# "+label+"\n").encode())) for p in paths) or sys.exit("配置不匹配，停止")
records={p:p.lstat() for p in paths}
stop=[["launchctl","bootout","gui/"+str(os.getuid())+"/"+label]] if mac else [["systemctl","--user","disable","--now",label+".timer"],["systemctl","--user","stop",label+".service"]]
[subprocess.run(command,check=True) for command in stop]
[p.unlink() for p in paths if os.path.samestat(records[p],p.lstat())]
mac or subprocess.run(["systemctl","--user","daemon-reload"],check=True)
