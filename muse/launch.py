"""Narrow reviewed upstream daemon to verified-owner C2C text and optional image previews."""
import asyncio,json,logging,os,sys,time
from pathlib import Path
import generation as lease

root, upstream=map(Path,sys.argv[1:])
bind=json.loads((root/"private/binding.json").read_text())
owner=bind["user_openid"]
if not owner or not (root/"bridge-config/enabled").is_file():
    raise SystemExit(78)
os.environ["QQBOT_DB_PATH"]=str(root/"queue/bridge.db")
sys.path.insert(0,str(upstream))
import daemon
import vision_claim
import vision_receive
preview_root = Path("/run") / f"qqvps-{root.name}-vision"
vision_gate = root/"bridge-config/vision-enabled"
daemon.log.setLevel(logging.ERROR)
logging.root.setLevel(logging.ERROR)
logging.getLogger("botpy").setLevel(logging.CRITICAL)
class OwnerBridge(daemon.Bridge):
    def __init__(self,*a,**k):
        super().__init__(*a,**k)
        self.db.execute(lease.SCHEMA)
        self.db.execute(vision_claim.SCHEMA)
        self.vision_lock=asyncio.Lock()
        self.vision_active=set()
    def _enqueue(self,scene,msg_id,openid,author_id,content,raw):
        if scene!="c2c" or openid!=owner or not isinstance(content,str) or not content.strip(): return False
        return daemon.store.record_inbound(self.db,msg_id,scene,openid,content)
    async def on_c2c_message_create(self, message):
        mid=getattr(message,"id",None)
        if getattr(message.author,"user_openid",None)!=owner or not isinstance(mid,str) or not 0<len(mid)<=256:
            return
        caption=getattr(message,"content",None) or ""
        if await vision_receive.ingest(self.db, owner, mid, caption, getattr(message,"attachments",[]) or [],
                  self.vision_lock,self.vision_active,root=preview_root,gate=lambda:vision_receive.active(vision_gate)):
            return
        self._enqueue("c2c",mid,owner,owner,caption,None)
    async def on_group_at_message_create(self, message): return None
    async def _send_one(self,row):
        if row["scene"]!="c2c" or row["openid"]!=owner:
            daemon.store.mark_failed(self.db,row["id"],"route_denied")
            return
        received=self.db.execute("SELECT received_at FROM inbound WHERE msg_id=?", (row["msg_id"],)).fetchone()
        if not received or not 0 <= time.time()-received[0] < 3600:
            daemon.store.mark_failed(self.db,row["id"],"passive_window_expired")
            return
        await super()._send_one(row)
    def _alert_needs_check(self,msg_id,reason):
        print("qq_send_needs_check",file=sys.stderr,flush=True)
    async def on_ready(self):
        await super().on_ready()
        print("qq_gateway_ready",flush=True)

bot=OwnerBridge(intents=daemon.botpy.Intents(public_messages=True),is_sandbox=(root/"sandbox").read_text().strip()=="1",ext_handlers=False)
bot.run(appid=bind["app_id"],secret=bind["client_secret"])
