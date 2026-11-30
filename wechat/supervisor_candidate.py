"""Prepare production service wiring; cannot start without verified local pairing."""
from contextlib import closing
import os,stat,threading,time
from guarded_upstream_candidate import load
from pathlib import Path
from transport_candidate import connect,enabled,round_poll,round_send,recover,invoke
from send_candidate import reply_once
import proactive_candidate
from rpc_candidate import Server
from worker_candidate import ensure
ROOT=Path('/var/lib/muse-wechat')
RUNTIME=Path('/run/muse-wechat')
CONTROL=Path('/etc/muse-wechat')
UPSTREAM=Path(__file__).with_name('upstream-ilink.py')

def load_owner(client):
    owner=client.load_owner_ids()
    if len(owner)!=1 or not isinstance(next(iter(owner)),str):
        raise ValueError('single verified owner required')
    return next(iter(owner))

def safe_input(path):
    s=path.lstat()
    return stat.S_ISREG(s.st_mode) and s.st_nlink==1 and s.st_uid==os.geteuid() and not s.st_mode&0o077

def run():
    os.umask(0o077)
    active=lambda:enabled(CONTROL/'live-enabled')
    if not active() or not safe_input(ROOT/'ilink'/'session.json') or not safe_input(ROOT/'ilink'/'owner.json'):
        return 78
    os.environ['ILINK_DATA_DIR']=str(ROOT/'ilink')
    client=load(UPSTREAM)
    owner=load_owner(client)
    if not client.load_session().get('bot_token'):
        return 78
    socket_path=RUNTIME/'worker.sock'
    if socket_path.exists() or socket_path.is_symlink():
        return 78
    def database():
        return connect(ROOT/'bridge.db')
    with closing(database()) as db:
        ensure(db); recover(db); proactive_candidate.recover(db)
    def poll():
        with closing(database()) as db:
            while active():
                result=round_poll(db,lambda method,payload:invoke(UPSTREAM,ROOT/'ilink',method,payload),owner,int(time.time()),ROOT/'ilink'/'media')
                time.sleep(10 if result!='ok' else .12)
    poller=threading.Thread(target=poll,daemon=True)
    # The live gate, freshness window, and single verified owner still apply.
    with Server(str(socket_path),database,active,media_root=ROOT/'ilink'/'media',no_before=0) as server:
        os.chmod(socket_path,0o660)
        listener=threading.Thread(target=server.serve_forever,daemon=True)
        listener.start()
        poller.start()
        try:
            with closing(database()) as db:
                while active() and poller.is_alive() and listener.is_alive():
                    round_send(db,lambda key,mid,text,ctx:reply_once(client,owner,key,text,ctx))
                    proactive_candidate.dispatch(db,client,owner,int(time.time()))
                    time.sleep(1)
        finally:
            server.shutdown()
            socket_path.unlink(missing_ok=True)
    return 0 if not active() else 1

if __name__=='__main__':
    # Fixed failure event only. Never log Python tracebacks containing provider data.
    try:
        raise SystemExit(run())
    except (OSError,ValueError):
        raise SystemExit(78) from None
