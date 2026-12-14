"""Does a revoked Tryton role survive a PostgreSQL restore? Smaller scenario than the SQLite run:
party.party write access via a group + ir.model.access. Fictional data only.
Env: TRYTOND_DATABASE_URI, DB_NAME. Snapshot/restore = pg_dump -Fc / pg_restore through docker exec on the DB host."""
import json, os, subprocess, sys
DB = os.environ["DB_NAME"]
SSH = ["ssh", "vlad-kit", "docker", "exec", "-i", "tryton-pg-test"]
def sh(*a, inp=None):
    return subprocess.run(list(a), input=inp, check=True, capture_output=True).stdout
def psql(sql, db="postgres"): sh(*SSH, "psql", "-U", "postgres", "-d", db, "-c", sql)
def dump(path_in_ct): sh(*SSH, "pg_dump", "-U", "postgres", "-Fc", "-f", path_in_ct, DB)
def restore(path_in_ct, db):
    psql(f'DROP DATABASE IF EXISTS "{db}" WITH (FORCE)'); psql(f'CREATE DATABASE "{db}" ENCODING utf8 TEMPLATE template0')
    sh(*SSH, "pg_restore", "-U", "postgres", "-d", db, "--no-owner", path_in_ct)

def work(action, login, db=None, epoch_file=None):
    from trytond.pool import Pool
    from trytond.transaction import Transaction
    from trytond.exceptions import UserError
    db = db or DB
    Pool.start(); pool = Pool(db); pool.init()
    User = pool.get("res.user"); Group = pool.get("res.group"); Party = pool.get("party.party")
    if action == "grant":
        with Transaction().start(db, 1, context={"language": "en"}) as t:
            Access = pool.get("ir.model.access")
            g, = Group.create([{"name": "ledger-writers"}])
            Access.create([{"model": "party.party", "group": None,
                            "perm_read": True, "perm_write": False, "perm_create": False, "perm_delete": False},
                           {"model": "party.party", "group": g.id,
                            "perm_read": True, "perm_write": True, "perm_create": True, "perm_delete": True}])
            u, = User.create([{"name": login, "login": login, "groups": [("add", [g.id])]}])
            p, = Party.create([{"name": "Fictional Customer BV"}])
            t.commit(); return {"party": p.id}
    if action == "revoke":
        with Transaction().start(db, 1, context={"language": "en"}) as t:
            u, = User.search([("login", "=", login)]); u.groups = []; u.save(); t.commit(); return "revoked"
    if action == "reapply":
        revoked = json.load(open(epoch_file))["revoked"]
        with Transaction().start(db, 1, context={"language": "en"}) as t:
            for u in User.search([("login", "in", revoked)]): u.groups = []; u.save()
            t.commit(); return "reapplied"
    if action == "write":
        with Transaction().start(db, 1) as t:
            u, = User.search([("login", "=", login)]); uid = u.id
            pid, = [x.id for x in Party.search([("name", "=", "Fictional Customer BV")])]
        try:
            with Transaction().start(db, uid, context={"language": "en", "_check_access": True}) as t:
                Party.write([Party(pid)], {"name": "Fictional Customer BV"}); t.commit(); return "ALLOWED"
        except Exception as e:
            return "DENIED:" + type(e).__name__

if __name__ == "__main__":
    a = sys.argv
    print(json.dumps(work(a[1], a[2], a[3] if len(a) > 3 and a[3] != "-" else None, a[4] if len(a) > 4 else None)))
