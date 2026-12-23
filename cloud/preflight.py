"""Read-only permission probe of the existing Cloudflare integration."""
import http.client
import os
import re

def main():
    account=os.environ.get("CLOUDFLARE_ACCOUNT_ID","")
    token=os.environ.get("CLOUDFLARE_API_TOKEN","")
    if not re.fullmatch(r"[a-fA-F0-9]{32}",account) or not re.fullmatch(r"[A-Za-z0-9_-]{20,200}",token):
        print("PREFLIGHT missing_or_invalid_existing_credentials")
        return 1
    for name,path in [("worker_scripts","/workers/scripts"),("workers_subdomain","/workers/subdomain"),("d1_databases","/d1/database?per_page=1")]:
        conn=http.client.HTTPSConnection("api.cloudflare.com",timeout=15)
        try:
            conn.request("GET","/client/v4/accounts/"+account+path,headers={"Authorization":"Bearer "+token,"Accept":"application/json"})
            response=conn.getresponse()
            print("PREFLIGHT "+name+" HTTP "+str(response.status),flush=True)
        except (OSError,http.client.HTTPException):
            print("PREFLIGHT "+name+" network_error",flush=True)
        finally:
            conn.close()
    return 0

if __name__=="__main__":
    raise SystemExit(main())
