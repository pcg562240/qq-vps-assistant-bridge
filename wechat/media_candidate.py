"""Lease-scoped media reads from the private bridge spool; no path in worker API."""
import base64,hashlib,json,os,re,secrets,stat
from pathlib import Path

MAX_CHUNK=128*1024
MAX_FILE=20_000_000
NAME=re.compile(r'[0-9]{1,16}_[0-9a-f]{6}\.[a-zA-Z0-9_-]{1,8}\Z')
SCHEMA="""CREATE TABLE IF NOT EXISTS media_ref(
 mid TEXT NOT NULL REFERENCES inbox(id), slot INTEGER NOT NULL,
 leaf TEXT NOT NULL, PRIMARY KEY(mid,slot)
);"""

def normalize(root, supplied):
    if type(supplied) is not str or len(supplied)>1024:
        return None
    p=Path(supplied)
    if p.parent!=root or not NAME.fullmatch(p.name):
        return None
    return p.name

def eligible(db, batch, token, mid, now):
    lease=db.execute('SELECT mids,digest,until,completed FROM lease WHERE k=?',(batch,)).fetchone()
    digest=hashlib.sha256(token.encode()).hexdigest()
    return bool(lease and not lease[3] and now<lease[2] and
            secrets.compare_digest(digest,lease[1]) and mid in json.loads(lease[0]))

def read(db, root, request, now):
    keys={'batch_id','token','msg_id','slot','offset'}
    if type(request) is not dict or set(request)!=keys: return {'status':'denied'}
    batch,tok,mid,i,n=(request[x] for x in ('batch_id','token','msg_id','slot','offset'))
    if any(type(x) is not str or not 0<len(x)<=256 for x in (batch,mid)) or type(tok) is not str or len(tok)!=48 or type(i) is not int or not 0<=i<16 or type(n) is not int or not 0<=n<=MAX_FILE:
        return {'status':'denied'}
    if not eligible(db,batch,tok,mid,now()): return {'status':'lease_lost'}
    row=db.execute('SELECT leaf FROM media_ref WHERE mid=? AND slot=?',(mid,i)).fetchone()
    if not row or not NAME.fullmatch(row[0]): return {'status':'unavailable'}
    try:
        dfd=os.open(root,os.O_DIRECTORY|os.O_NOFOLLOW|os.O_RDONLY)
        try:
            fd=os.open(row[0],os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=dfd)
            with os.fdopen(fd,'rb') as f:
                s=os.fstat(f.fileno())
                if not stat.S_ISREG(s.st_mode) or s.st_nlink!=1 or s.st_mode&0o077 or not 0<s.st_size<=MAX_FILE or n>s.st_size:
                    return {'status':'unavailable'}
                f.seek(n)
                part=f.read(MAX_CHUNK)
        finally:
            os.close(dfd)
    except OSError:
        return {'status':'unavailable'}
    if not eligible(db,batch,tok,mid,now()): return {'status':'lease_lost'}
    return {'status':'ok','offset':n,'end':n+len(part)>=s.st_size,'total':s.st_size,
            'data':base64.b64encode(part).decode('ascii')}
