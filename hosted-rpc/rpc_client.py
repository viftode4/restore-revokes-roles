import json, sys, base64, urllib.request
def call(port, db, login, pw, ops):
    def rpc(method, params, auth=None):
        req = urllib.request.Request(f"http://127.0.0.1:{port}/{db}/", json.dumps({"id":1,"method":method,"params":params}).encode(),
            {"Content-Type":"application/json"} | ({"Authorization":"Session "+auth} if auth else {}))
        try: r = json.load(urllib.request.urlopen(req, timeout=20))
        except urllib.error.HTTPError as e: return {"http":e.code}
        return r
    r = rpc("common.db.login", [login, {"password": pw}, "en"])
    if "result" not in r: return ["login-failed", str(r)[:120]]
    uid, sess = r["result"][0], r["result"][1]; auth = base64.b64encode(f"{login}:{uid}:{sess}".encode()).decode()
    out = []
    rr = rpc("model.account.move.line.read", [[ids["P"]], ["reconciliation"], {"language":"en"}], auth)
    rid = (rr.get("result") or [{}])[0].get("reconciliation") or 999999
    ops = [("model.account.move.reconciliation.delete", [[rid]])]
    out.append("P.reconciliation=%s" % rid)
    for m, p in ops:
        r = rpc(m, p + [{"language":"en"}], auth)
        out.append("ok" if "result" in r else "denied:" + str(r.get("error", r))[:90])
    return out
if __name__ == "__main__":
    port, db, login, pw, ids = sys.argv[1:6]; ids = json.loads(ids)
    print(json.dumps(call(port, db, login, pw, [("model.account.move.line.read", [[ids["P"]], ["id"]]),
         ("model.account.move.line.write", [[ids["C"]], {"description":"rpc"}])])))
