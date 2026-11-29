"""Owner-scoped forced-command endpoint. Authentication is OpenSSH."""
import contextlib,json,os,re,sqlite3,sys,time
from pathlib import Path
import generation as g
import queue_wait as w
import vision_claim
INSTANCE=re.compile(r"[a-z][a-z0-9-]{0,14}")
def main(root,cmd,stdin=sys.stdin.buffer):
    if cmd not in {"list_pending","wait_pending","claim_reply","finish_reply","read_reply_images"}:
        return 64,{"status":"denied"}
    owner=json.loads((root/"bridge-config/owner.json").read_text())["user_openid"]
    if not isinstance(owner,str) or not owner:
        raise ValueError()
    mode="ro" if cmd in {"list_pending","wait_pending","read_reply_images"} else "rw"
    db_path=root/"queue/bridge.db"
    with contextlib.closing(sqlite3.connect(db_path.as_uri()+"?mode="+mode,uri=True,timeout=.4,isolation_level=None)) as db:
        if mode=="ro":
            db.execute("PRAGMA query_only=ON")
        if cmd=="list_pending":
            now=time.time()
            rows=db.execute("SELECT msg_id, content, received_at FROM inbound WHERE status='pending' AND scene='c2c' AND openid=? AND received_at BETWEEN ? AND ? ORDER BY received_at LIMIT 20",(owner,now-3600,now)).fetchall()
            return 0,[dict(msg_id=r[0],text=r[1],received_at=r[2]) for r in rows]
        raw=stdin.read(16385)
        if len(raw)>16384:
            raise ValueError()
        if cmd=="wait_pending":
            if len(raw)>8192: raise ValueError()
            return 0,w.wait(db,owner,w.parse(raw),root/"bridge-config/enabled")
        data=json.loads(raw)
        if cmd=="read_reply_images":
            import stat
            gate=root/"bridge-config/vision-enabled"
            try:
                fs=gate.lstat()
                if not stat.S_ISREG(fs.st_mode) or fs.st_uid!=0 or fs.st_mode&0o022 or fs.st_size!=8 or gate.read_bytes()!=b"enabled\n":
                    return 69,{"status":"not_enabled"}
            except OSError:
                return 69,{"status":"not_enabled"}
            result=vision_claim.get(db,Path("/run")/f"qqvps-{root.name}-vision",owner,data)
            return {"denied":65,"lease_lost":68,"queue_unavailable":70}.get(result["status"],0),result
        target={"msg_id"} if cmd=="claim_reply" else {"msg_id","token","text"}
        if type(data) is not dict or data.keys()!=target: raise ValueError()
        if cmd=="claim_reply":
            st,val=g.claim(db,owner,**data)
            reply={"token":val} if st=="acquired" else {}
        else:
            st,val=g.finish(db,owner,**data)
            reply={"row_id":val} if st in {"enqueued","duplicate"} else {}
        return {"conflict":67,"lease_lost":68,"denied":65}.get(st,0),dict(status=st,**reply)

def cli():
    if len(sys.argv)!=2 or not INSTANCE.fullmatch(sys.argv[1]):
        print('{"status":"denied"}')
        return 64
    root=Path("/var/lib/qqvps")/sys.argv[1]
    try:
        if not (root/"bridge-config/enabled").is_file():
            code,result=69,{"status":"not_enabled"}
        else:
            code,result=main(root,os.environ.get("SSH_ORIGINAL_COMMAND",""))
    except (OSError,sqlite3.Error,KeyError):
        code,result=70,{"status":"queue_unavailable"}
    except (ValueError,TypeError,RecursionError):
        code,result=65,{"status":"denied"}
    print(json.dumps(result,ensure_ascii=False,separators=(",",":")))
    return code
if __name__=="__main__": sys.exit(cli())
