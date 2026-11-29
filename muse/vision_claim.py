"""Owner-scoped preview reads over the existing forced SSH command.

JPEG previews are in a dedicated, daemon-written volatile runtime directory;
neither original image bytes nor CDN URLs enter SQLite or the worker output.
"""
import base64
import hashlib
import hmac
import os
import stat
import time

MAX_PREVIEW = 30 * 1024
MAX_IMAGES = 4
TTL = 600


def preview_name(mid, index):
    return f"{hashlib.sha256(mid.encode('utf-8')).hexdigest()}.{index}.jpg"


def eligible(db, owner, mid, token, now):
    row = db.execute("""SELECT i.received_at,l.expires_at,l.token,m.image_count,m.images_omitted
        FROM inbound i JOIN reply_lease l USING(msg_id)
        LEFT JOIN inbound_vision m USING(msg_id)
        WHERE i.msg_id=? AND i.scene='c2c' AND i.openid=? AND i.status='pending'""",
        (mid,owner)).fetchone()
    return row if (row and 0 <= now-row[0] < 3600 and now < row[1] and
        hmac.compare_digest(row[2].encode(),token.encode())) else None


def read_preview(root_fd, mid, index, now):
    try:
        fd = os.open(preview_name(mid,index), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=root_fd)
        with os.fdopen(fd,"rb") as f:
            info = os.fstat(f.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_mode & 0o027 or
                not 0 < info.st_size <= MAX_PREVIEW or not 0 <= now-info.st_mtime < TTL):
                return None
            data=f.read(MAX_PREVIEW+1)
        return data if len(data)==info.st_size and data.startswith(b"\xff\xd8\xff") and data.endswith(b"\xff\xd9") else None
    except OSError:
        return None


def get(db, root, owner, request, clock=time.time):
    if (type(request) is not dict or set(request)!={"msg_id","token"} or
        type(request["msg_id"]) is not str or not 0<len(request["msg_id"])<=256 or
        type(request["token"]) is not str or not 0<len(request["token"])<=64):
        return {"status":"denied"}
    mid,token=request["msg_id"],request["token"]
    row=eligible(db,owner,mid,token,clock())
    if not row:
        return {"status":"lease_lost"}
    count,omitted=row[3] or 0,row[4] or 0
    if not 0<=count<=MAX_IMAGES or not 0<=omitted<=100:
        return {"status":"queue_unavailable"}
    images=[]
    if count:
        try:
            fd=os.open(root, os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        except OSError:
            fd=None
        if fd is not None:
            try:
                for i in range(1,count+1):
                    data=read_preview(fd,mid,i,clock())
                    if data:
                        images.append({"index":i,"mime_type":"image/jpeg","data":base64.b64encode(data).decode("ascii")})
            finally:
                os.close(fd)
    if not eligible(db,owner,mid,token,clock()):
        return {"status":"lease_lost"}
    return {"status":"ok","image_count":count,"images_omitted":omitted,"images":images}


SCHEMA="""CREATE TABLE IF NOT EXISTS inbound_vision (
    msg_id TEXT PRIMARY KEY REFERENCES inbound(msg_id),
    image_count INTEGER NOT NULL CHECK(image_count BETWEEN 1 AND 4),
    images_omitted INTEGER NOT NULL CHECK(images_omitted BETWEEN 0 AND 100)
)"""
