"""Single-process Tencent QQ QR binding. Input needs no AppSecret."""
import base64,contextlib,fcntl,json,os,re,secrets,sys,tempfile,time,urllib.parse,urllib.request
from pathlib import Path
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
import segno

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None

def post(route,payload):
    request=urllib.request.Request("https://q.qq.com/lite/"+route,headers={"Content-Type":"application/json"},data=json.dumps(payload).encode(),method="POST")
    with urllib.request.build_opener(NoRedirect()).open(request,timeout=10) as r:
        return json.loads(r.read(65537))

def atomic_json(p,d):
    fd,tmp=tempfile.mkstemp(dir=p.parent,prefix=".binding.")
    try:
        with os.fdopen(fd,"w") as f:
            json.dump(d,f,separators=(",",":")); f.flush(); os.fsync(f.fileno())
        os.link(tmp,p)
    finally:
        Path(tmp).unlink(missing_ok=True)

def pair(dst,*,api=post,emit=print,sleep=time.sleep,clock=time.monotonic,ttl=285):
    auth=dst/"binding.json"
    qr=dst/"qr.png"
    qst=dst/"qr.tmp.png"
    if auth.exists(): return "already_bound"
    key=secrets.token_bytes(32)
    r=api("create_bind_task",{"key":base64.b64encode(key).decode()})
    data=r.get("data",r)
    tid=data.get("task_id") or data.get("taskId")
    if not isinstance(tid,str) or not re.fullmatch(r"[A-Za-z0-9_-]{8,256}",tid):
        return "qr_unavailable"
    url="https://q.qq.com/qqbot/openclaw/connect.html?"+urllib.parse.urlencode({"task_id":tid,"_wv":"2"})
    try:
        segno.make(url).save(str(qst),scale=8,border=4)
        os.chmod(qst,0o600); os.replace(qst,qr)
        emit(json.dumps({"status":"scan_required","qr_file":str(qr),"valid_for_seconds":ttl}),flush=True)
        deadline=clock()+ttl
        failures=0
        while clock()<deadline:
            try:
                r=api("poll_bind_result",{"task_id":tid})
                failures=0
            except (OSError,ValueError):
                failures+=1
                if failures>=3: return "poll_unavailable"
                sleep(3); continue
            data=r.get("data",r)
            if not isinstance(data,dict): return "invalid_response"
            status=str(data.get("status",""))
            if status=="2":
                app=str(data["bot_appid"]); owner=data.get("user_openid")
                if not re.fullmatch(r"[0-9]{5,32}",app) or not isinstance(owner,str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,512}",owner):
                    return "owner_binding_missing"
                enc=base64.b64decode(data["bot_encrypt_secret"],validate=True)
                secret=AESGCM(key).decrypt(enc[:12],enc[12:],None).decode("utf-8")
                if not secret or len(secret)>512 or any(ord(c)<33 or ord(c)>126 for c in secret):
                    return "invalid_credentials"
                atomic_json(auth,{"app_id":app,"client_secret":secret,"user_openid":owner})
                return "bound"
            sleep(3)
        return "expired"
    finally:
        qr.unlink(missing_ok=True); qst.unlink(missing_ok=True)

def cli():
    os.umask(0o077)
    if len(sys.argv)!=3 or sys.argv[2]!="--confirm-owner-scan":
        print('{"status":"approval_required"}'); return 64
    dst=Path(sys.argv[1])
    try:
        if dst.is_symlink() or dst.stat().st_uid!=os.getuid() or dst.stat().st_mode & 0o077:
            return 65
        with open(dst/"pair.lock","a") as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            st=pair(dst)
    except BlockingIOError:
        st="pair_in_progress"
    except Exception:
        st="pair_failed"
    print(json.dumps({"status":st}),flush=True)
    return 0 if st in {"bound","already_bound"} else 1
if __name__=="__main__":sys.exit(cli())
