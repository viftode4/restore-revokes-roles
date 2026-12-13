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
