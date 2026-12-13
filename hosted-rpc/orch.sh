set -u
rm -f /tmp/x; K="ssh -n vlad-kit"; PYK=$(ssh vlad-kit 'ls /tmp/accounts-role-venv.*/bin/python | head -1')
$K "cd /tmp/acc-rpc && rm -f drive.out && setsid nohup $PYK drive.py > drive.out 2>&1 < /dev/null & echo \$! > drive.pid"
for i in $(seq 60); do $K 'test -f /tmp/acc-rpc/drive.out && grep -q root /tmp/acc-rpc/drive.out' && break; sleep 1; done
J=$($K 'grep root /tmp/acc-rpc/drive.out'); ROOT=$(echo "$J" | python3 -c 'import json,sys;print(json.load(sys.stdin)["root"])'); REFS=$(echo "$J" | python3 -c 'import json,sys;print(json.dumps(json.load(sys.stdin)["refs"]))')
echo "ROOT $ROOT REFS $REFS"
serve(){ $K "cd /tmp/acc-rpc; test -f srv.pid && kill \$(cat srv.pid); sleep 1; setsid nohup $PYK rpc_server.py $ROOT x 18911 > srv.out 2>&1 < /dev/null & echo \$! > srv.pid"; sleep 10; }
ssh -N -L 28911:127.0.0.1:18911 vlad-kit & TUN=$!; sleep 4
cl(){ python3 /tmp/acc-rpc/rpc_client.py 28911 x outgoing Rpc-pass-12345 "$REFS"; }
cmd(){ $K "echo $1 > $ROOT/cmd.$2; for i in \$(seq 40); do test -f $ROOT/res.cmd.$2 && break; sleep 0.5; done; cat $ROOT/res.cmd.$2"; }
echo "== held"; serve; cl
echo "== revoke"; cmd revoke 1; serve; cl
echo "== restore pre-revocation snapshot"; cmd restore 2; serve; cl
echo "== reapply external revoked list"; cmd reapply 3; serve; cl
$K "touch $ROOT/DONE; kill \$(cat /tmp/acc-rpc/srv.pid)"; kill $TUN 
