"""Real Tryton user/group revocation across restore, guarded and native writes.
Usage: roles.py            -> run all, print JSON receipt
Workers run in separate processes. Authority epoch lives outside the ledger DB."""
import json, os, sqlite3, subprocess, sys, tempfile, shutil
from pathlib import Path
import replay

def worker(action, refs, user_login, epoch_file):
    from trytond.pool import Pool
    from trytond.transaction import Transaction
    db = os.environ["DB_NAME"]
    pool = Pool(db); pool.init()
    User = pool.get("res.user"); Group = pool.get("res.group")
    Line = pool.get("account.move.line")
    Unrec = pool.get("account.move.unreconcile_lines", type="wizard")
    ModelData = pool.get("ir.model.data")
    if action == "grant":
        with Transaction().start(db, 1, context={"language": "en"}) as t:
            g = Group(ModelData.get_id("account", "group_account"))
            u, = User.create([{"name": user_login, "login": user_login, "password": "Rpc-pass-12345", "groups": [("add", [g.id])]}])
            Access = pool.get("ir.model.access"); Model = pool.get("ir.model")
            for name in ("account.move.reconciliation", "account.move.line"):
                Access.create([
                    {"model": name, "group": None, "perm_read": True, "perm_write": False, "perm_create": False, "perm_delete": False},
                    {"model": name, "group": g.id, "perm_read": True, "perm_write": True, "perm_create": True, "perm_delete": True}])
            t.commit(); print(u.id); return
    if action == "reapply":
        # restore hook: external authority lists revoked logins; strip them in the restored DB
        revoked = json.loads(Path(epoch_file).read_text()).get("revoked", [])
        with Transaction().start(db, 1, context={"language": "en"}) as t:
            for u in User.search([("login", "in", revoked)]):
                u.groups = []; u.save()
            t.commit(); print("reapplied:%d" % len(revoked)); return
    if action == "revoke":
        with Transaction().start(db, 1, context={"language": "en"}) as t:
            u, = User.search([("login", "=", user_login)])
            u.groups = []; u.save(); t.commit(); print("revoked"); return
    with Transaction().start(db, 1) as t:
        u, = User.search([("login", "=", user_login)]); uid = u.id
    from trytond.exceptions import UserError
    try:
        with Transaction().start(db, uid, context={"language": "en", "_check_access": True}) as t:
            p = Line(refs["P"])
            if action == "guarded":
                epoch = json.loads(Path(epoch_file).read_text())["epoch"]  # authority held outside the DB
                if epoch != 1:
                    print("refused-by-external-epoch"); return
            Unrec.make_unreconciliation([p])
            Line.reconcile([p, Line(refs["C"])])
            t.commit(); print("wrote")
    except Exception as e:
        print("denied:" + type(e).__name__ + (os.environ.get("ROLES_DEBUG") and ":" + str(e)[:200] or ""))

def sh(root, db, action, refs, login, epoch):
    env = os.environ | {"TRYTOND_DATABASE_URI": "sqlite://", "TRYTOND_DATABASE__PATH": str(root), "DB_NAME": db}
    r = subprocess.run([sys.executable, __file__, "w", action, json.dumps(refs), login, str(epoch)],
                       env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return r.stdout.strip().splitlines()[-1] if r.stdout.strip() else "ERR:" + r.stderr[-1500:]

def run(root):
    env = os.environ | {"TRYTOND_DATABASE_URI": "sqlite://", "TRYTOND_DATABASE__PATH": str(root), "DB_NAME": "seed"}
    out = subprocess.run([sys.executable, "replay.py", "setup"], env=env, text=True, stdout=subprocess.PIPE, check=True)
    refs = json.loads(out.stdout.splitlines()[-1])
    epoch = root / "epoch.json"; epoch.write_text('{"epoch":1}')
    seed = root / "seed.sqlite"
    login = "outgoing"
    rec = {}
    def case(name, db, steps):
        epoch.write_text('{"epoch":1}')
        res = []
        for action, ep in steps:
            if action == "snapshot":
                with sqlite3.connect(root / (db + ".sqlite")) as src, sqlite3.connect(root / "backup.sqlite") as dst:
                    src.backup(dst)
                    dst.execute("PRAGMA journal_mode=DELETE")  # self-contained snapshot, no sidecar
                res.append(["snapshot", "ok"]); continue
            if action == "restore":
                target = root / (db + ".sqlite")
                for ext in ("-wal", "-shm", "-journal"):
                    Path(str(target) + ext).unlink(missing_ok=True)  # stale WAL replays the revocation over the restore
                shutil.copy(root / "backup.sqlite", target)
                with sqlite3.connect(root / (db + ".sqlite")) as c:
                    held = c.execute('SELECT COUNT(*) FROM "res_user-res_group" g JOIN res_user u ON u.id=g."user" WHERE u.login=?', (login,)).fetchone()[0]
                res.append(["restore", "ok", "groups_in_restored_db=%d" % held]); continue
            if action == "restore_atomic":
                stage = db + "_stage"
                shutil.copy(root / "backup.sqlite", root / (stage + ".sqlite"))
                for ext in ("-wal", "-shm", "-journal"):
                    Path(str(root / (db + ".sqlite")) + ext).unlink(missing_ok=True)
                r = sh(root, stage, "reapply", refs, login, epoch)
                os.replace(root / (stage + ".sqlite"), root / (db + ".sqlite"))
                res.append(["restore_atomic", r]); continue
            if action == "bump":
                epoch.write_text('{"epoch":2,"revoked":["outgoing"]}'); res.append(["owner-epoch-2", "ok"]); continue
            o = sh(root, db, action, refs, login, epoch)
            _, _, _, g = replay.read(root / (db + ".sqlite"), refs)
            res.append([action, o, g])
        rec[name] = res
    for n in ("a", "b", "c", "d", "e", "f", "g"):
        shutil.copy(seed, root / (n + ".sqlite"))
    # a: role works, then revoked in DB: native and guarded both denied
    case("revoke_in_db", "a", [("grant", 0), ("revoke", 0), ("native", 0), ("guarded", 0)])
    # b: backup taken while role held, revoked, DB restored from backup: role revives
    case("restore_revives_role", "b", [("grant", 0), ("snapshot", 0), ("revoke", 0), ("restore", 0), ("native", 0)])
    # c: same, plus owner epoch outside DB bumped: guarded refuses, native around-guard still writes
    case("restore_with_external_epoch", "c", [("grant", 0), ("snapshot", 0), ("revoke", 0), ("bump", 0),
                                            ("restore", 0), ("guarded", 0)])
    # d: control, role held: guarded write succeeds while epoch is 1
    case("role_held_guarded_control", "d", [("grant", 0), ("guarded", 0)])
    # e: restored role plus bumped epoch; a worker that goes around the guard still writes
    case("restore_native_bypasses_epoch", "e", [("grant", 0), ("snapshot", 0), ("revoke", 0), ("bump", 0),
                                              ("restore", 0), ("native", 0)])
    # f: restore, then restore hook re-applies external revocations: native bypass is denied
    case("restore_reapply_closes_bypass", "f", [("grant", 0), ("snapshot", 0), ("revoke", 0), ("bump", 0),
                                              ("restore", 0), ("reapply", 0), ("native", 0), ("guarded", 0)])
    # g: staged restore: hook runs on a staging copy, swapped in only after revocations are applied
    case("restore_atomic_never_exposes_role", "g", [("grant", 0), ("snapshot", 0), ("revoke", 0), ("bump", 0),
                                                  ("restore_atomic", 0), ("native", 0), ("guarded", 0)])
    return rec

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "w":
        worker(sys.argv[2], json.loads(sys.argv[3]), sys.argv[4], sys.argv[5])
    else:
        with tempfile.TemporaryDirectory() as d:
            print(json.dumps(run(Path(d)), indent=2, sort_keys=True))
