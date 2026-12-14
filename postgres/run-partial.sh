#!/bin/bash
# Partial restore (advice from ced, discuss.tryton.org/t/9530): restore the pre-revocation snapshot but keep
# the live res_user, res_group and res_user-res_group data. pg container is on vlad-kit.
set -e; cd "$(dirname "$0")"
export TRYTOND_DATABASE_URI=postgresql://postgres:testpw@127.0.0.1:55432/ TRYTONPASSFILE=$PWD/pass DB_NAME=t_live
P="v/bin/python pgtest.py"; CT=/tmp/snap.dump; LV=/tmp/live-access.dump
D(){ ssh vlad-kit "docker exec tryton-pg-test $*"; }
step(){ echo "$1: $2"; }
D psql -U postgres -c '"DROP DATABASE IF EXISTS t_live WITH (FORCE)"' -c '"CREATE DATABASE t_live TEMPLATE t0"' >/dev/null
$P grant outgoing >/dev/null
step 1-role-held "$($P write outgoing)"
D pg_dump -U postgres -Fc -f $CT t_live
step 2-after-snapshot-before-revoke "snapshot taken"
$P revoke outgoing >/dev/null
step 3-role-revoked "$($P write outgoing)"
# keep the live access tables (data only), then restore the snapshot without their data
D pg_dump -U postgres -Fc --data-only -t res_user -t res_group -t '"res_user-res_group"' -f $LV t_live
D psql -U postgres -c '"DROP DATABASE t_live WITH (FORCE)"' -c '"CREATE DATABASE t_live ENCODING utf8 TEMPLATE template0"' >/dev/null
D bash -c "'pg_restore -l $CT | grep -v -E \"TABLE DATA public (res_user|res_group|res_user-res_group) \" > /tmp/keep.list; for S in pre-data data; do pg_restore -U postgres -d t_live --no-owner --section=\$S -L /tmp/keep.list $CT; done; pg_restore -U postgres -d t_live --no-owner --disable-triggers --data-only $LV; pg_restore -U postgres -d t_live --no-owner --section=post-data -L /tmp/keep.list $CT; echo restore-errors-done'" 2>&1 | grep -i "error\|warning" || echo "restore: no pg_restore errors"
step 4-partial-restore-access-tables-kept "$($P write outgoing)"
