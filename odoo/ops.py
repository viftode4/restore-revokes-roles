import os, json
act=os.environ["ACT"]
if act=="grant":
    gu=env.ref("base.group_user"); gp=env.ref("base.group_partner_manager")
    env["res.users"].create({"name":"Outgoing","login":"outgoing","groups_id":[(6,0,[gu.id,gp.id])]})
    env.cr.commit()
elif act=="revoke":
    u=env["res.users"].search([("login","=","outgoing")]); u.write({"groups_id":[(6,0,[env.ref("base.group_user").id])]}); env.cr.commit()
elif act=="reapply":
    for l in json.load(open("/work/revoked.json"))["revoked"]:
        u=env["res.users"].search([("login","=",l)]); u.write({"groups_id":[(6,0,[env.ref("base.group_user").id])]})
    env.cr.commit()
elif act=="write":
    u=env["res.users"].search([("login","=","outgoing")])
    ok=env["res.partner"].with_user(u).check_access_rights("write",raise_exception=False)
    print("RESULT", "ALLOWED" if ok else "DENIED")
