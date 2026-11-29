"""Permanent owner QQ C2C image input. No original images or URLs persisted."""
import asyncio
import http.client
import ipaddress
import os
from pathlib import Path
import socket
import sqlite3
import ssl
import stat
import sys
import time
from urllib.parse import urlsplit

sys.path.insert(0,str(Path(__file__).resolve().parent))
if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import vision_claim as v

DECODE=Path(__file__).with_name("vision_decode.py")
HOSTS={"multimedia.nt.qq.com.cn","multimedia.nt.qq.com","gchat.qpic.cn","c2cpicdw.qpic.cn"}
MAX=20_000_000
MAX_FILES=128
CONTEXT=ssl.create_default_context()


def active(gate):
    try:
        s=gate.lstat()
        return stat.S_ISREG(s.st_mode) and s.st_uid==0 and not s.st_mode&0o022 and s.st_size==8 and gate.read_bytes()==b"enabled\n"
    except (OSError,ValueError):
        return False


def checked_url(a):
    u=getattr(a,"url",None)
    if type(u) is not str or len(u)>4096 or not u or any(not 33<=ord(x)<=126 or x=="\\" for x in u):
        raise ValueError
    v=urlsplit("https:"+u if u.startswith("//") else u)
    if v.scheme!="https" or v.netloc.lower() not in HOSTS or v.fragment or not v.path.startswith("/"):
        raise ValueError
    if v.hostname.startswith("multimedia.nt.qq.com") and v.path!="/download":
        raise ValueError
    kind=getattr(a,"content_type",None)
    size=getattr(a,"size",None)
    if type(kind) is not str or not kind.lower().startswith("image/"):
        raise ValueError
    if size is not None and (type(size) is not int or not 0<size<=MAX):
        raise ValueError
    return v.hostname,v.path+("?" + v.query if v.query else "")


def download(host,path):
    infos=socket.getaddrinfo(host,443,socket.AF_INET,socket.SOCK_STREAM)
    ips={i[4][0] for i in infos}
    if not ips or any(not ipaddress.ip_address(i).is_global or ipaddress.ip_address(i).is_multicast for i in ips):
        raise OSError
    pinned=sorted(ips)[0]
    client=http.client.HTTPSConnection(host,443,context=CONTEXT,timeout=4)
    def direct(addr,timeout,source_address):
        return socket.create_connection((pinned,443),timeout,source_address)
    client._create_connection=direct
    start=time.monotonic()
    try:
        client.request("GET",path,headers={"Accept-Encoding":"identity","Connection":"close"})
        r=client.getresponse()
        typ=r.getheader("Content-Type","").split(";",1)[0].lower().strip()
        length=r.getheader("Content-Length")
        if (r.status!=200 or not(typ.startswith("image/") or typ=="application/octet-stream") or
            r.getheader("Content-Encoding","identity")!="identity" or length is not None and
            (not length.isdecimal() or int(length)>MAX)):
            raise OSError
        data=bytearray()
        while True:
            if time.monotonic()-start>12:
                raise TimeoutError
            part=r.read1(min(MAX+1-len(data),65536))
            if not part:
                break
            data+=part
            if len(data)>MAX:
                raise OSError
        return data
    finally:
        client.close()


class MediaFailure(ValueError):
    pass


async def preview(a):
    # Bound DNS, TLS and decoding together in one isolated child lifetime.
    try:
        host,path=checked_url(a)
    except ValueError:
        raise MediaFailure("url_rejected") from None
    p=await asyncio.create_subprocess_exec(sys.executable,"-I","-B",str(Path(__file__)), "--preview",
                stdin=asyncio.subprocess.PIPE,stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.DEVNULL)
    try:
        b,_=await asyncio.wait_for(p.communicate((host+"\n"+path).encode("ascii")),18)
    finally:
        if p.returncode is None:
            try:
                p.kill()
            except ProcessLookupError:
                pass
            await p.wait()
    if p.returncode==21:
        raise MediaFailure("download_failed")
    if p.returncode or not 0<len(b)<=v.MAX_PREVIEW or not b.startswith(b"\xff\xd8\xff") or not b.endswith(b"\xff\xd9"):
        raise MediaFailure("decode_failed")
    return b


def expire(paths):
    for path in paths:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass


def image_items(items):
    return [item for item in items if isinstance(getattr(item,"content_type",None),str)
            and item.content_type.lower().startswith("image/")]


async def ingest(db,owner,mid,caption,items,busy,active_ids,*,root,gate,render=preview):
    import store
    if not gate():
        return False
    items=image_items(items)
    if not items:
        return False
    if store.get_inbound(db,mid):
        return True
    count=min(len(items),v.MAX_IMAGES)
    omitted=min(100,len(items)-count)
    if mid in active_ids:
        return True
    written=[]
    keep=False
    try:
        # Do not queue uncapped image work in this small daemon. Record missing slots
        # even if overloaded so that the worker can honestly say it did not see them.
        if not busy.locked():
            active_ids.add(mid)
            async with busy:
                if not store.get_inbound(db,mid):
                    try:
                        capacity=sum(1 for _ in root.iterdir())+count<=MAX_FILES
                    except OSError:
                        capacity=False
                    if capacity:
                        for i,a in enumerate(items[:count],1):
                            try:
                                data=await render(a)
                                f=root/v.preview_name(mid,i)
                                with os.fdopen(os.open(f,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o640),"wb") as out:
                                    written.append(f)
                                    os.fchmod(out.fileno(),0o640)
                                    out.write(data)
                            except (OSError,TimeoutError,ValueError):
                                continue
                if store.get_inbound(db,mid):
                    return True
                if not gate():
                    return False
                keep=commit(db,owner,mid,caption,count,omitted)
        else:
            if not gate():
                return False
            commit(db,owner,mid,caption,count,omitted)
        return True
    finally:
        active_ids.discard(mid)
        if keep and written:
            asyncio.get_running_loop().call_later(v.TTL, expire, tuple(written))
        else:
            expire(written)


def commit(db,owner,mid,caption,count,omitted):
    import store
    db.execute("BEGIN IMMEDIATE")
    try:
        if not store.record_inbound(db,mid,"c2c",owner,caption or "请描述这条消息里的图片。"):
            db.execute("ROLLBACK")
            return False
        db.execute("INSERT INTO inbound_vision VALUES(?,?,?)",(mid,count,omitted))
        db.execute("COMMIT")
        return True
    except BaseException:
        if db.in_transaction:
            db.execute("ROLLBACK")
        raise


if __name__=="__main__" and sys.argv[1:]==["--preview"]:
    root=Path(__file__).parent
    sys.path.insert(0,str(root))
    import resource
    resource.setrlimit(resource.RLIMIT_AS,(105*1024*1024,)*2)
    packet=sys.stdin.buffer.read(4200).decode("ascii").split("\n",1)
    if len(packet)!=2 or packet[0] not in HOSTS:
        sys.exit(1)
    try:
        data=bytes(download(*packet))
    except (OSError,ValueError,http.client.HTTPException):
        sys.exit(21)
    from vision_decode import make_preview
    sys.stdout.buffer.write(make_preview(data))
