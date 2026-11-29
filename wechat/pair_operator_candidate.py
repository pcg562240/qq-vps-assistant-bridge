"""Manual operator entrypoint. No activity with the root-controlled permit absent."""
import hashlib,json,os,secrets,stat,sys,time
from pathlib import Path
from guarded_upstream_candidate import load
from pairing_candidate import qr_parse,scan_once,owner_once

ROOT=Path('/var/lib/muse-wechat/ilink')
CONTROL=Path('/etc/muse-wechat')
PAIR=ROOT/'pair-attempt.json'
UPSTREAM=Path(__file__).with_name('upstream-ilink.py')

def permission():
    try:
        if (CONTROL/'live-enabled').exists(): return 0
        p=CONTROL/'pair-until'
        s=p.lstat()
        if not stat.S_ISREG(s.st_mode) or s.st_uid!=0 or s.st_mode&0o022 or not 1<=s.st_size<=12: return 0
        t=int(p.read_text())
        return t if 0<t-time.time()<=600 else 0
    except (OSError,ValueError): return 0

def begin(client,until):
    if client.load_session().get('bot_token') or client.load_owner_ids() or PAIR.exists():
        raise ValueError('pairing state not empty')
    qr,(fmt,payload)=qr_parse(client._fetch_qrcode())
    if not permission(): raise ValueError('pairing window closed')
    owner='绑定-'+secrets.token_hex(12)
    b=json.dumps({'qr':qr,'digest':hashlib.sha256(owner.encode()).hexdigest(),'until':until})
    fd=os.open(PAIR,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'w') as f: f.write(b)
    if fmt=='png':
        fd=os.open(ROOT/'pair-qr.png',os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600)
        with os.fdopen(fd,'wb') as f: f.write(payload)
    print(json.dumps({'qr_kind':fmt,'qr_url':payload if fmt=='url' else None,'challenge':owner},
                     ensure_ascii=False))

def wait(client,end):
    with PAIR.open() as f: p=json.load(f)
    end=min(end,p['until'])
    while permission() and time.time()<end:
        try:
            if client.load_session().get('bot_token'):
                status=owner_once(client,p['digest'],end)
            else:
                status=scan_once(client,p['qr'],end)
        except (OSError,ValueError):
            status='transport_pending'
        if status=='owner_verified':
            PAIR.unlink(missing_ok=True); (ROOT/'pair-qr.png').unlink(missing_ok=True)
            print('owner_verified')
            return 0
        if status in {'unsupported_status','unexpected','expired','canceled','already_bound'}:
            print(status)
            return 78
        time.sleep(1)
    print('pair_window_closed')
    return 78

def main():
    os.umask(0o077)
    until=permission()
    if not until or len(sys.argv)!=2 or sys.argv[1] not in {'begin','wait'}:
        return 78
    os.environ['ILINK_DATA_DIR']=str(ROOT)
    c=load(UPSTREAM)
    if sys.argv[1]=='wait': return wait(c,until)
    begin(c,until)
    return 0

if __name__=='__main__':
    try:
        raise SystemExit(main())
    except (OSError,ValueError,KeyError):
        print('pairing_failed')
        raise SystemExit(78) from None
