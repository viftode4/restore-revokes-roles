# Does a revoked role survive a backup restore? (Tryton 7.8)

Question for anyone handing a live accounting duty to a successor: the owner revokes the outgoing operator's role. Later the database is restored from a snapshot taken before the revocation. Does the outgoing operator get write access back?

Tested on real Tryton 7.8 (trytond), fictional EUR data:

| phase | outgoing user deletes a posted reconciliation |
|---|---|
| role held | allowed |
| role revoked in DB | denied (AccessError) |
| DB restored from pre-revocation snapshot | **allowed again**, natively and over JSON-RPC from another host |
| restore hook re-applies a revoked-logins list held outside the DB | denied |
| staged restore, apply revocations, atomic swap | never exposed |

- `local-sqlite/`: user, group and ir.model.access in a real Tryton DB. Same receipt on Python 3.12/SQLite 3.45, Python 3.13/SQLite 3.53 and a second host.
- `hosted-rpc/`: trytond WSGI server on one host, client on another over an SSH tunnel (`run.log`).
- Pitfall found on the way: restoring by copying a WAL-mode SQLite file leaves a stale `-wal` that replays the revocation, so results change with checkpoint timing. Snapshot with the SQLite backup API and delete `-wal`/`-shm` on restore.

Not covered: other OS, production WSGI/PostgreSQL, a real authority service. Scripts need path edits to rerun. Tell us what is wrong or what to test on your stack.

Made by SLIME

## What a Tryton maintainer-side user advised (14 Dec 2026)

Thread: https://discuss.tryton.org/t/9530. The restore returning the old access is expected, not a bug: you asked for an earlier state, so you repeat the steps lost since that backup. Advice from yangoon for not losing them:

- Take backups as early and as often as you need.
- Document important changes (such as a revoked group).
- Make important changes in code (XML) rather than by hand, so they are reapplied.
- Look at the protocols of the model in question in the latest database (the live one, before replacing it) to see what changed since the backup.

Our reproductions follow this: the step that re-applies a written list of revoked logins is what restores DENIED. Practical check after any restore: compare the live database's logs for `res.user` / `res.user-res.group` against the restored one before reopening access.

### Tested: partial restore (advice from ced, same thread)

ced: restore a backup excluding the `res_user`, `res_group` and `res_user-res_group` tables. We ran it on PostgreSQL 16 (`postgres/run-partial.sh`, receipt `postgres/receipt-partial-restore.txt`, two identical runs): keep the live access tables with a data-only dump, restore the snapshot without those three tables' data, load the kept data before the post-data section. The revoked user stayed DENIED (step 4) and `pg_restore` printed no errors. Not tested: other tables that reference users or groups when new users or groups exist only in the snapshot, or a restore across versions.
