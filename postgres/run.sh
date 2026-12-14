#!/bin/bash
# usage: run.sh ; needs tunnel 55432 -> vlad-kit pg, DB t0 initialized with party
set -e; cd "$(dirname "$0")"
export TRYTOND_DATABASE_URI=postgresql://postgres:testpw@127.0.0.1:55432/ TRYTONPASSFILE=$PWD/pass DB_NAME=t_live
P="v/bin/python pgtest.py"; CT=/tmp/snap.dump
echo '{"revoked":["outgoing"]}' > revoked.json
step(){ echo "$1: $2"; }
bash -c 'docker exec tryton-pg-test psql -U postgres -c "DROP DATABASE IF EXISTS t_live WITH (FORCE)" -c "CREATE DATABASE t_live TEMPLATE t0"' >/dev/null
$P grant outgoing >/dev/null
step 1-role-held "$($P write outgoing)"
docker exec tryton-pg-test pg_dump -U postgres -Fc -f $CT t_live
step 2-after-snapshot-before-revoke "snapshot taken"
$P revoke outgoing >/dev/null
step 3-role-revoked "$($P write outgoing)"
# restore pre-revocation snapshot into t_live
bash -c 'docker exec tryton-pg-test psql -U postgres -c "DROP DATABASE t_live WITH (FORCE)" -c "CREATE DATABASE t_live ENCODING utf8 TEMPLATE template0" && docker exec tryton-pg-test pg_restore -U postgres -d t_live --no-owner '$CT >/dev/null
step 4-restored-pre-revocation-snapshot "$($P write outgoing)"
$P reapply outgoing - revoked.json >/dev/null
step 5-restore-hook-reapplied "$($P write outgoing)"
