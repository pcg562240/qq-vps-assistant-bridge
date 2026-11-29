import io,json,os,sqlite3,sys,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"muse"))
import entry,vision_claim
from vision_decode import make_preview
from PIL import Image

class OwnerVision(unittest.TestCase):
    def test_private_preview_and_fenced_read(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            (root/"queue").mkdir()
            (root/"bridge-config").mkdir()
            (root/"bridge-config/owner.json").write_text('{"user_openid":"fixture-owner"}')
            gate=root/"bridge-config/vision-enabled"
            db=sqlite3.connect(root/"queue/bridge.db")
            try:
                db.executescript("""CREATE TABLE inbound(msg_id TEXT PRIMARY KEY, received_at REAL, scene TEXT, openid TEXT,status TEXT);
                    CREATE TABLE reply_lease(msg_id TEXT PRIMARY KEY, expires_at REAL, token TEXT);""")
                db.execute(vision_claim.SCHEMA)
                now=time.time()
                db.execute("INSERT INTO inbound VALUES (?,?,?,?,?)",("fake-1",now,"c2c","fixture-owner","pending"))
                db.execute("INSERT INTO reply_lease VALUES (?,?,?)",("fake-1",now+60,"fixture-claim"))
                db.execute("INSERT INTO inbound_vision VALUES (?,?,?)",("fake-1",2,0))
                db.commit()
                src=io.BytesIO()
                Image.new("RGB",(40,30),"red").save(src,"PNG")
                f=root/vision_claim.preview_name("fake-1",1)
                f.write_bytes(make_preview(src.getvalue()))
                f.chmod(0o640)
                request={"msg_id":"fake-1","token":"fixture-claim"}
                result=vision_claim.get(db,root,"fixture-owner",request)
                self.assertEqual((result["status"],result["image_count"],len(result["images"])),("ok",2,1))
                self.assertNotIn("path",result["images"][0])
                self.assertEqual(vision_claim.get(db,root,"foreign",request)["status"],"lease_lost")
                self.assertEqual(vision_claim.get(db,root,"fixture-owner",{**request,"token":"wrong"})["status"],"lease_lost")
                raw=json.dumps(request).encode()
                self.assertEqual(entry.main(root,"read_reply_images",io.BytesIO(raw))[0],69)
                gate.write_text("enabled\n")
                old_lstat=Path.lstat
                def fake_lstat(p):
                    if p==gate:
                        from types import SimpleNamespace
                        st=old_lstat(p)
                        return SimpleNamespace(st_mode=st.st_mode,st_size=st.st_size,st_uid=0)
                    return old_lstat(p)
                with patch.object(Path,"lstat",fake_lstat),patch.object(entry.vision_claim,"get",return_value=result):
                    self.assertEqual(entry.main(root,"read_reply_images",io.BytesIO(raw)),(0,result))
                f.unlink()
                f.symlink_to("/dev/null")
                self.assertEqual(vision_claim.get(db,root,"fixture-owner",request)["images"],[])
            finally:
                db.close()

if __name__=="__main__":
    unittest.main()
