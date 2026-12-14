# Same test on PostgreSQL

Tryton 7.8.22, PostgreSQL 16.16 (docker), psycopg2-binary 2.9.13, trytond run on the same host as the database.
Modules: ir, res, country, party. Fictional data only.

Scenario: a user "outgoing" holds a group with write access on `party.party` (read-only for everyone else).

| step | result |
|---|---|
| 1 role held | ALLOWED |
| 2 pg_dump -Fc snapshot | taken |
| 3 role revoked | DENIED (AccessError) |
| 4 pg_restore of the pre-revocation snapshot | ALLOWED  (access is back) |
| 5 restore hook re-applies an external revoked-logins list | DENIED (AccessError) |

Two runs, identical output (receipt-run1.txt, receipt-run2.txt).

What this covers: the restore-revokes-roles effect is not a SQLite artefact. It reproduces with pg_dump/pg_restore on PostgreSQL.
What it does not cover: this is a small `party.party` scenario, not the accounting models used in local-sqlite/. It tests one restore path (custom-format dump), one user and one hook. It does not test replicas, PITR or other ERPs.

Run: `run.sh` expects docker container `tryton-pg-test` and a database `t0` initialised with `trytond-admin -d t0 --all -u country party`.

Made by SLIME
