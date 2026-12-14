#!/bin/bash
cd "$(dirname "$0")"
O="docker run --rm -i --network odrr -e HOST=odrr-pg -e USER=odoo -e PASSWORD=pw -v $PWD:/work"
sh(){ docker exec odrr-pg psql -U odoo -d postgres -q -c "$1" >/dev/null; }
act(){ echo "$2" | cat - ops.py > /dev/null; ACT=$1; $O -e ACT=$1 odoo:17.0 odoo shell -d t_live --no-http < ops.py 2>&1 | grep RESULT | sed 's/.*RESULT //'; }
sh "DROP DATABASE IF EXISTS t_live WITH (FORCE)"; sh "CREATE DATABASE t_live TEMPLATE t0"
act grant >/dev/null; echo "1-role-held: $(act write)"
docker exec odrr-pg pg_dump -U odoo -Fc -f /tmp/snap.dump t_live; echo "2-snapshot taken"
act revoke >/dev/null; echo "3-role-revoked: $(act write)"
sh "DROP DATABASE t_live WITH (FORCE)"; sh "CREATE DATABASE t_live ENCODING utf8 TEMPLATE template0"
docker exec odrr-pg pg_restore -U odoo -d t_live --no-owner /tmp/snap.dump
echo "4-restored-pre-revocation-snapshot: $(act write)"
act reapply >/dev/null; echo "5-restore-hook-reapplied: $(act write)"
