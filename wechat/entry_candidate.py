"""Forced-command bridge; process stdin contains only the selected operation payload."""
import json,os,sys
from rpc_candidate import METHODS,driver

SOCKET='/run/muse-wechat/worker.sock'
NO_BODY={'status','list_pending','wait_pending','claim_reply'}

def main():
    method=os.environ.get('SSH_ORIGINAL_COMMAND','')
    if method not in METHODS:
        print('{"status":"denied"}')
        return 64
    try:
        if method in NO_BODY: payload={}
        else:
            raw=sys.stdin.buffer.read(16385)
            if not 0<len(raw)<=16384: raise ValueError
            payload=json.loads(raw)
        r=driver(SOCKET,method,payload)
    except (ValueError,RecursionError):
        r={'status':'denied'}
    except OSError:
        r={'status':'standby','live':False,'provider_connected':False} if method=='status' else {'status':'not_enabled'}
    print(json.dumps(r,ensure_ascii=False,separators=(',',':')))
    return {'denied':64,'conflict':67,'lease_lost':68,'not_enabled':69}.get(r.get('status'),0)

if __name__=='__main__': sys.exit(main())
