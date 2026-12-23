"""Explicit cloud deployment for this project only. Never print response bodies."""
import http.client
import json
import os
import re
import secrets
from pathlib import Path
from urllib.parse import urlencode

NAME = "minaaihub-control"
DATABASE = "minaaihub-private-state"
ROOT = Path(__file__).resolve().parents[1]
SCHEMA = [
    "CREATE TABLE IF NOT EXISTS hub_manager(singleton INTEGER PRIMARY KEY CHECK(singleton=1), manager TEXT NOT NULL CHECK(manager IN ('chatgpt','gemini')), epoch INTEGER NOT NULL)",
    "INSERT OR IGNORE INTO hub_manager VALUES(1,'chatgpt',1)",
    "CREATE TABLE IF NOT EXISTS hub_events(id TEXT PRIMARY KEY, created INTEGER NOT NULL)",
    "CREATE TABLE IF NOT EXISTS hub_quota(day TEXT NOT NULL, provider TEXT NOT NULL, used INTEGER NOT NULL, PRIMARY KEY(day,provider))",
    "CREATE TABLE IF NOT EXISTS hub_tasks(id TEXT PRIMARY KEY, note TEXT NOT NULL, epoch INTEGER NOT NULL)",
]

class DeployError(RuntimeError):
    pass

def required(env, name, pattern=None):
    value = env.get(name, "")
    if not value or (pattern and not re.fullmatch(pattern, value)):
        raise DeployError("missing or invalid configuration: " + name)
    return value

def settings(env):
    if env.get("HUB_FREE_DEPLOY_APPROVED") != "yes":
        raise DeployError("free deployment not explicitly approved")
    fields = {
        "account": required(env,"CLOUDFLARE_ACCOUNT_ID",r"[a-fA-F0-9]{32}"),
        "token": required(env,"CLOUDFLARE_DEPLOY_TOKEN",r"[A-Za-z0-9_-]{20,200}"),
        "SLACK_BOT_TOKEN": required(env,"SLACK_BOT_TOKEN",r"xoxb-[A-Za-z0-9-]{10,250}"),
        "SLACK_SIGNING_SECRET": required(env,"SLACK_SIGNING_SECRET",r"[a-fA-F0-9]{32}"),
        "SLACK_CHANNEL_ID": required(env,"SLACK_CHANNEL_ID",r"[CG][A-Z0-9]{7,30}"),
        "SLACK_OWNER_ID": required(env,"SLACK_OWNER_ID",r"[UW][A-Z0-9]{7,30}"),
        "INSTINCT_USER_ID": required(env,"INSTINCT_USER_ID",r"U[A-Z0-9]{7,30}"),
    }
    fields["GEMINI_FREE_CONFIRMED"] = "yes" if env.get("GEMINI_FREE_CONFIRMED") == "yes" else "no"
    if fields["GEMINI_FREE_CONFIRMED"] == "yes":
        fields["GEMINI_API_KEY"] = required(env,"GEMINI_API_KEY",r"[A-Za-z0-9_-]{20,200}")
    return fields

def api(cfg, method, path, data=None, content_type="application/json"):
    conn = http.client.HTTPSConnection("api.cloudflare.com", timeout=25)
    try:
        if isinstance(data, (dict,list)):
            data = json.dumps(data).encode()
        conn.request(method, "/client/v4/accounts/"+cfg["account"]+path, body=data,
                     headers={"Authorization":"Bearer "+cfg["token"],"Content-Type":content_type,"Accept":"application/json"})
        res=conn.getresponse()
        body=res.read(1048577)
        if res.status not in (200,201) or len(body)>1048576:
            raise DeployError("Cloudflare API failed: HTTP "+str(res.status))
        obj=json.loads(body)
        if obj.get("success") is not True:
            raise DeployError("Cloudflare operation unsuccessful")
        return obj.get("result")
    except (OSError,http.client.HTTPException,ValueError):
        raise DeployError("Cloudflare connection or response error") from None
    finally:
        conn.close()

def multipart(cfg, database_id):
    boundary="hub-"+secrets.token_hex(16)
    bindings=[{"type":"d1","name":"DB","id":database_id}]
    for key in ("SLACK_BOT_TOKEN","SLACK_SIGNING_SECRET","SLACK_CHANNEL_ID","SLACK_OWNER_ID","INSTINCT_USER_ID","GEMINI_FREE_CONFIRMED","GEMINI_API_KEY"):
        if key in cfg:
            bindings.append({"type":"secret_text","name":key,"text":cfg[key]})
    metadata={"main_module":"worker.mjs","compatibility_date":"2026-12-23","bindings":bindings,
              "observability":{"enabled":False}}
    parts=[]
    for label, filename, mime, data in [
        ("metadata",None,"application/json",json.dumps(metadata).encode()),
        ("worker.mjs","worker.mjs","application/javascript+module",(ROOT/"cloud/worker.mjs").read_bytes()),
    ]:
        header="--"+boundary+"\r\nContent-Disposition: form-data; name=\""+label+"\""
        if filename:
            header+="; filename=\""+filename+"\""
        header+="\r\nContent-Type: "+mime+"\r\n\r\n"
        parts.extend([header.encode(),data,b"\r\n"])
    parts.append(("--"+boundary+"--\r\n").encode())
    return b"".join(parts),"multipart/form-data; boundary="+boundary

def deploy(cfg):
    # Existing workers.dev account subdomain must be provisioned by the owner.
    sub=api(cfg,"GET","/workers/subdomain")
    label=sub.get("subdomain","") if isinstance(sub,dict) else ""
    if not re.fullmatch(r"[a-z0-9-]{1,63}",label):
        raise DeployError("workers.dev account subdomain not configured")
    # Search only the project database. Never modify unrelated databases.
    result=api(cfg,"GET","/d1/database?"+urlencode({"name":DATABASE,"per_page":100}))
    if not isinstance(result,list):
        raise DeployError("unexpected database list")
    matches=[x for x in result if x.get("name")==DATABASE]
    if len(matches)>1:
        raise DeployError("ambiguous project database")
    db=matches[0] if matches else api(cfg,"POST","/d1/database",{"name":DATABASE})
    dbid=db.get("uuid","")
    if not re.fullmatch(r"[a-fA-F0-9-]{36}",dbid):
        raise DeployError("invalid database identifier")
    print("Project database ready (ID withheld)",flush=True)
    for sql in SCHEMA:
        result=api(cfg,"POST","/d1/database/"+dbid+"/query",{"sql":sql})
        if not isinstance(result,list) or any(x.get("success") is not True for x in result):
            raise DeployError("database schema operation failed")
    body,mime=multipart(cfg,dbid)
    api(cfg,"PUT","/workers/scripts/"+NAME,body,mime)
    api(cfg,"POST","/workers/scripts/"+NAME+"/subdomain",{"enabled":True,"previews_enabled":False})
    # Do not log account subdomain, URL, IDs, or secrets in this public repo.
    print("Worker deployed; find minaaihub-control in Workers & Pages. Slack Events path: /slack/events",flush=True)
    host=NAME+"."+label+".workers.dev"
    conn=http.client.HTTPSConnection(host,timeout=20)
    try:
        conn.request("GET","/health")
        response=conn.getresponse()
        data=json.loads(response.read(8192))
        if response.status!=200 or data.get("service")!="MinaAIHub" or data.get("status")!="ready":
            raise DeployError("public health check not confirmed")
        print("Worker HTTPS health: PASS",flush=True)
    finally:
        conn.close()

def main():
    try:
        deploy(settings(os.environ))
    except DeployError as exc:
        print(str(exc))
        return 1
    except Exception:
        print("Deployment failed; raw details withheld")
        return 1
    return 0

if __name__=="__main__":
    raise SystemExit(main())
