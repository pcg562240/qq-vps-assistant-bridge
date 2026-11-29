"""Wrap the reviewed iLink client with bounded direct TLS and no redirects."""
import http.client,importlib.util,json,sys
from urllib.parse import urlsplit
import urllib.request
from pathlib import Path

API='ilinkai.weixin.qq.com'
CDN='novac2c.cdn.weixin.qq.com'
LIMIT=20_000_000
class RejectRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*a,**kw): return None

def url_ok(url, host):
    if type(url) is not str or not 0<len(url)<=8192 or '\\' in url or any(not 32<ord(ch)<127 for ch in url):
        return False
    try: u=urlsplit(url)
    except ValueError: return False
    return u.scheme=='https' and u.netloc.lower()==host and not u.fragment and u.path.startswith('/')

def opener():
    return urllib.request.build_opener(urllib.request.ProxyHandler({}),RejectRedirect())

def wrap(client):
    o=opener()
    def api(method,path,body=None,token=None,timeout=40):
        url='https://'+API+'/'+path
        if not url_ok(url,API) or not path.startswith('ilink/bot/'):
            raise ValueError('invalid endpoint')
        data=json.dumps(body).encode() if body is not None else None
        req=urllib.request.Request(url,data=data,method=method,headers=client.headers(token))
        with o.open(req,timeout=min(timeout,45)) as r:
            b=r.read(2_000_001)
        if len(b)>2_000_000: raise ValueError('reply too large')
        return json.loads(b)
    def range_call(url,start=0,timeout=60):
        if not url_ok(url,CDN) or urlsplit(url).path!='/c2c/download' or not 0<=start<LIMIT:
            raise ValueError('invalid media reference')
        h={'Accept-Encoding':'identity'}
        if start: h['Range']=f'bytes={start}-'
        with o.open(urllib.request.Request(url,headers=h),timeout=min(timeout,12)) as r:
            if r.status not in (200,206) or r.headers.get('Content-Encoding','identity')!='identity':
                raise ValueError('invalid media response')
            cap=LIMIT-(start if r.status==206 else 0)
            total=None
            if r.status==206:
                cr=r.headers.get('Content-Range','')
                if not cr.startswith(f'bytes {start}-') or not cr.rsplit('/',1)[-1].isdigit():
                    raise ValueError('invalid media range')
                total=int(cr.rsplit('/',1)[1])
            elif r.headers.get('Content-Length','').isdigit():
                total=int(r.headers['Content-Length'])
            if total is not None and not 0<total<=LIMIT: raise ValueError('media too large')
            try:
                data=r.read(cap+1);complete=True
            except http.client.IncompleteRead as e:
                data=e.partial;complete=False
            if len(data)>cap: raise ValueError('media too large')
            return r.status,data,total,complete
    client.api=api
    client._http_get_range=range_call
    client.MEDIA_MAX_BYTES=LIMIT
    return client

def load(path):
    spec=importlib.util.spec_from_file_location('muse_upstream',path)
    client=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(client)
    return wrap(client)

if __name__=='__main__':
    if len(sys.argv)!=3 or sys.argv[2] not in {'poll','commit'}: sys.exit(64)
    client=load(Path(sys.argv[1]))
    sys.exit(client.cmd_poll() if sys.argv[2]=='poll' else client.cmd_commit())
