"""Keep MUSE's restricted worker command separate from iLink state and credentials."""
import json, socket, socketserver, struct, sys, threading, time
from contextlib import closing
from transport_candidate import get_status
from worker_candidate import claim,finish
from media_candidate import read as read_media
from proactive_candidate import enqueue as enqueue_proactive

METHODS={'status','list_pending','wait_pending','claim_reply','finish_reply','read_media','enqueue_proactive'}
MAX_FRAME=2_000_000
MAX_REQUEST=16384

def transfer(sock, count):
    parts=bytearray()
    while len(parts)<count:
        b=sock.recv(count-len(parts))
        if not b: raise ValueError('short packet')
        parts.extend(b)
    return bytes(parts)

def unpack(sock, max_bytes):
    n=struct.unpack('!I',transfer(sock,4))[0]
    if not 0<n<=max_bytes: raise ValueError('bad length')
    return json.loads(transfer(sock,n))

def pack(sock, value, max_bytes=MAX_FRAME):
    body=json.dumps(value,ensure_ascii=False,separators=(',',':')).encode()
    if not 0<len(body)<=max_bytes: raise ValueError('bad length')
    sock.sendall(struct.pack('!I',len(body))+body)

def handler(db, method, payload, now, sleep=time.sleep, mono=time.monotonic, media_root=None, no_before=None):
    if type(payload) is not dict or type(method) is not str or method not in METHODS:
        return {'status':'denied'}
    if method=='read_media':
        return read_media(db,media_root,payload,time.time) if media_root else {'status':'not_enabled'}
    if method=='enqueue_proactive':
        if no_before is None: return {'status':'not_enabled'}
        if set(payload)!={'kind','occurrence','text'}: return {'status':'denied'}
        if type(payload['kind']) is not str: return {'status':'denied'}
        return {'status':enqueue_proactive(db,payload['kind'],payload['occurrence'],payload['text'],now,no_before)}
    if method=='status':
        return {'status':'ok',**get_status(db)} if not payload else {'status':'denied'}
    if method=='claim_reply':
        return claim(db,now) if not payload else {'status':'denied'}
    if method=='finish_reply':
        if set(payload)!={'batch_id','token','text'}: return {'status':'denied'}
        return {'status':finish(db,payload['batch_id'],payload['token'],payload['text'],now)}
    if method in {'list_pending','wait_pending'} and not payload:
        end=mono()+(9 if method=='wait_pending' else 0)
        while True:
            row=db.execute("SELECT EXISTS(SELECT 1 FROM inbox WHERE status='pending'),EXISTS(SELECT 1 FROM lease WHERE completed IS NULL AND until>unixepoch())").fetchone()
            if row[0] and not row[1]:
                return {'status':'pending'}
            if mono()>=end: return {'status':'empty' if method=='list_pending' else 'timeout'}
            sleep(.4)
    return {'status':'denied'}

class Server(socketserver.ThreadingUnixStreamServer):
    daemon_threads=True
    def __init__(self, socketname, get_db, is_enabled, handler_cls=None, *, media_root=None, no_before=None):
        self.get_db=get_db; self.is_enabled=is_enabled; self.media_root=media_root; self.no_before=no_before
        self._slots=threading.BoundedSemaphore(8)
        super().__init__(socketname,handler_cls or Request)
    def verify_request(self,*args):
        return self._slots.acquire(blocking=False)
    def process_request_thread(self,*args):
        try: super().process_request_thread(*args)
        finally: self._slots.release()
    def handle_error(self,*args):
        pass # Do not emit worker arguments, payloads, or internal paths.

class Request(socketserver.BaseRequestHandler):
    def handle(self):
        self.request.settimeout(12)
        try:
            req=unpack(self.request,MAX_REQUEST)
            if isinstance(req,dict) and set(req)=={'method','payload'} and self.server.is_enabled():
                with closing(self.server.get_db()) as db:
                    result=handler(db,req['method'],req['payload'],int(time.time()),media_root=self.server.media_root,no_before=self.server.no_before)
            else: result={'status':'not_enabled'}
            pack(self.request,result)
        except (OSError,ValueError,RecursionError):
            pass

def driver(sockname, method, payload):
    if method not in METHODS: return {'status':'denied'}
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as sock:
        sock.settimeout(13)
        sock.connect(sockname)
        pack(sock,{'method':method,'payload':payload},MAX_REQUEST)
        return unpack(sock,MAX_FRAME)
