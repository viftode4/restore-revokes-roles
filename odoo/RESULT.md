# Same test on Odoo 17

Odoo 17.0 (official docker image), PostgreSQL 16, `base` module only, no demo data, fictional user.

A user "outgoing" is in Employee + Contact Creation (`base.group_partner_manager`), which allows write on `res.partner`.

| step | result |
|---|---|
| 1 role held | ALLOWED |
| 2 pg_dump -Fc snapshot | taken |
| 3 Contact Creation removed | DENIED |
| 4 pg_restore of the pre-revocation snapshot | ALLOWED  (access is back) |
| 5 re-apply external revoked-logins list | DENIED |

Two runs, identical (receipt-run1.txt, receipt-run2.txt).

Covers: the effect is not specific to Tryton. Odoo keeps group membership in the database as well, so a restore brings it back.
Does not cover: other Odoo modules or versions, enterprise features, other restore paths (replicas, PITR, filestore), or any real deployment. This is the expected consequence of keeping access rights in the database, so we do not claim a bug, only a gap worth a documented procedure.

Run: needs docker, a postgres container `odrr-pg` and database `t0` initialised with `odoo -d t0 -i base --without-demo=all`.

Made by SLIME
