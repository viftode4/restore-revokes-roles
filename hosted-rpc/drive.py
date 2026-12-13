import json, os, shutil, sqlite3, subprocess, sys, time, tempfile
from pathlib import Path
sys.path.insert(0, "/tmp/acc-rpc")
import roles, replay
PY = sys.executable
root = Path(tempfile.mkdtemp(prefix="accrpc.")); db="x"
env = os.environ | {"TRYTOND_DATABASE_URI":"sqlite://","TRYTOND_DATABASE__PATH":str(root),"DB_NAME":"seed"}
o = subprocess.run([PY,"/tmp/acc-rpc/replay.py","setup"],env=env,text=True,stdout=subprocess.PIPE,check=True)
refs = json.loads(o.stdout.splitlines()[-1]); shutil.copy(root/"seed.sqlite", root/"x.sqlite")
epoch = root/"epoch.json"; epoch.write_text('{"epoch":1,"revoked":["outgoing"]}')
sh = lambda a: roles.sh(root, db, a, refs, "outgoing", epoch)
print("grant", sh("grant"))
with sqlite3.connect(root/"x.sqlite") as s, sqlite3.connect(root/"backup.sqlite") as d:
    s.backup(d); d.execute("PRAGMA journal_mode=DELETE")
print(json.dumps({"root":str(root),"refs":refs}), flush=True)
open(root/"READY","w").write("1")
while not (root/"DONE").exists(): 
    for cmd in sorted(root.glob("cmd.*")):
        a = cmd.read_text().strip(); cmd.unlink()
        if a=="revoke": r=sh("revoke")
        elif a=="restore":
            for e in ("-wal","-shm","-journal"): Path(str(root/"x.sqlite")+e).unlink(missing_ok=True)
            shutil.copy(root/"backup.sqlite", root/"x.sqlite"); r="restored"
        elif a=="reapply": r=sh("reapply")
        else: r="?"
        (root/("res."+cmd.name)).write_text(r)
    time.sleep(0.2)
