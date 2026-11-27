"""Generate private, single-owner config for the pinned Dot driver."""
import getpass,json,os,re,secrets,sys,warnings
from pathlib import Path

def put(path,data):
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"w") as f:
        f.write(data); f.flush(); os.fsync(f.fileno())

def configuration(state,qq,router,tunnel,org,host,app):
    v=state/"private"
    match=lambda pattern, x: isinstance(x,str) and re.fullmatch(pattern,x)
    if not (match(r"tunnel_[0-9a-f]{32}",tunnel) and match(r"org-[A-Za-z0-9]{8,64}",org)
            and match(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{1,62}",host)
            and match(r"[0-9]{5,32}",app)):
        raise ValueError("invalid configuration")
    ports=[int(qq),int(router)]
    if ports[0]==ports[1] or min(ports)<1024 or max(ports)>65535: raise ValueError("invalid ports")
    qq,router=ports
    shared="""AUTH_MODE=tunnel-service
BRIDGE_MODE=tunnel
TUNNEL_SERVICE_OPERATION=live
TUNNEL_SERVICE_OWNER_ID=tunnel-owner:qqvps
HOST=127.0.0.1
"""
    backend=shared+f"""PORT={qq}
TUNNEL_SERVICE_KEY_FILE={v}/qq/service-key
QQ_TRANSPORT=gateway
QQ_API_PROFILE=tencent-sdk
QQ_APP_ID={app}
QQ_CREDENTIALS_FILE={v}/qq/credentials.json
STORAGE_KEY_FILE={v}/qq/storage-key
DATABASE_PATH={state}/db/bridge.sqlite
BRIDGE_LOCK_DIRECTORY={state}/locks
CALLBACK_TRANSPORT_MODE=standard
MCP_CALLBACK_ALLOWED_HOSTS={host}
"""
    routerenv=shared+f"""PORT={router}
TUNNEL_SERVICE_KEY_FILE={v}/tunnel/aggregate-service-key
TUNNEL_CHANNELS=qq
TUNNEL_LIVE_CHANNELS=qq
QQ_SERVICE_KEY_FILE={v}/qq/service-key
QQ_MCP_PORT={qq}
"""
    profile=f"""config_version: 1
control_plane:
  base_url: https://api.openai.com
  organization_id: {org}
  tunnel_id: {tunnel}
  api_key: file:{v}/tunnel/runtime-key
  max_inflight_requests: 4
health:
  listen_addr: 127.0.0.1:0
admin_ui:
  open_browser: false
mcp:
  server_urls:
    - channel: main
      url: http://127.0.0.1:{router}/mcp
  extra_headers:
    X-Dot-Bridge-Service-Key: file:{v}/tunnel/aggregate-service-key
  oauth_discovery: disabled
"""
    return {"qq.env":backend,"router.env":routerenv,"tunnel/profile.yaml":profile}

def main():
    os.umask(0o077)
    state,qq,router,tunnel,org,host=sys.argv[1:]
    state=Path(state)
    p=state/"private"
    with (p/"qq/credentials.json").open() as f:
        d=json.load(f)
    if d.get("owner_evidence")!="official-qr-response" or not d.get("owner_openid"):
        raise ValueError("official owner evidence required")
    files=configuration(state,qq,router,tunnel,org,host,str(d["app_id"]))
    files.update({x:secrets.token_urlsafe(32) for x in ("qq/service-key","qq/storage-key","tunnel/aggregate-service-key")})
    if any((p/x).exists() or (p/x).is_symlink() for x in [*files,"tunnel/runtime-key"]):
        raise ValueError("existing config not overwritten")
    with warnings.catch_warnings():
        warnings.simplefilter("error",getpass.GetPassWarning)
        key=getpass.getpass("Restricted OpenAI Tunnel key (input hidden): ")
    if not re.fullmatch(r"sk-[A-Za-z0-9_-]{20,250}",key):
        raise ValueError("invalid key shape")
    files["tunnel/runtime-key"]=key
    written=[]
    try:
        for path,text in files.items():
            f=p/path; put(f,text); written.append(f)
    except BaseException:
        for f in written: f.unlink(missing_ok=True)
        raise
    print("dot_config=ready services_started=no")
if __name__=="__main__":
    try: main()
    except (ValueError,TypeError,KeyError,OSError,getpass.GetPassWarning):
        print("dot_config=failed (QR evidence, identifiers, permissions, or existing config)",file=sys.stderr); sys.exit(2)
