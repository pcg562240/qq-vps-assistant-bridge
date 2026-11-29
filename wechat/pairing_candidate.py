"""Offline-testable first-owner pairing; no welcomes or scheduled sends."""
from urllib.parse import urlencode
from cutover_candidate import bind_candidate
import base64,time

def valid_token(token):
    return type(token) is str and 0<len(token)<=4096 and all(32<ord(c)<127 for c in token)

def qr_parse(data):
    if type(data) is not dict or not valid_token(data.get('qrcode')): raise ValueError('qr invalid')
    img=data.get('qrcode_img_content')
    if type(img) is not str or len(img)>300_000: raise ValueError('qr invalid')
    if img.startswith('data:image/png;base64,'):
        binary=base64.b64decode(img.split(',',1)[1],validate=True)
        if not binary.startswith(b'\x89PNG\r\n\x1a\n'): raise ValueError('qr invalid')
        return data['qrcode'],('png',binary)
    from urllib.parse import urlsplit
    u=urlsplit(img)
    paths={'weixin.qq.com':('/x/','/q/'),'liteapp.weixin.qq.com':('/q/',),'ilinkai.weixin.qq.com':('/q/',)}
    if (u.scheme!='https' or not u.path.startswith(paths.get(u.netloc.lower(),())) or u.fragment or
        any(not 32<ord(c)<127 for c in img) or chr(92) in img):
        raise ValueError('qr origin unverified')
    return data['qrcode'],('url',img)

def scan_once(client, qr, until, clock=time.time):
    if clock()>=until or not valid_token(qr): return 'expired'
    st=client.api('GET','ilink/bot/get_qrcode_status?'+urlencode({'qrcode':qr}),timeout=28)
    if not isinstance(st,dict): return 'unexpected'
    status=st.get('status')
    if status=='confirmed' or status=='binded':
        if clock()>=until: return 'expired'
        if not valid_token(st.get('bot_token')): return 'unexpected'
        if client.load_session().get('bot_token'): return 'already_has_session'
        client.save_session({'bot_token':st['bot_token'],'login_at':int(clock()),'cursor':''})
        return 'logged_in'
    if status in ('wait','scaned','scanned','expired','canceled'): return status
    # Do not follow unverified cross-host links or emit a credential.
    return 'unsupported_status'

def owner_once(client, digest, until, clock=time.time):
    if clock()>=until: return 'expired'
    if client.load_owner_ids(): return 'already_bound'
    s=client.load_session()
    token=s.get('bot_token')
    if not valid_token(token): return 'no_session'
    data=client.api('POST','ilink/bot/getupdates',{'get_updates_buf':s.get('cursor',''),'base_info':{'channel_version':'1.0.2'}},token=token,timeout=28)
    if not isinstance(data,dict) or data.get('code',0)!=0 or data.get('ret',0)!=0: return 'poll_unavailable'
    messages=data.get('msgs') or []
    cursor=data.get('get_updates_buf') or s.get('cursor','')
    if type(cursor) is not str or len(cursor)>65536 or not isinstance(messages,list): return 'poll_unavailable'
    now=clock()
    if now>=until: return 'expired'
    owner=bind_candidate(messages,digest,now,until)
    if owner:
        # All messages fetched before owner confirmation are pairing-only:
        # checkpoint cursor before writing owner. Production still separately gated.
        s['cursor']=cursor
        client.save_session(s)
        client.save_owner(owner)
        return 'owner_verified'
    if cursor!=s.get('cursor',''):
        s['cursor']=cursor
        client.save_session(s)
    return 'waiting_for_owner'
