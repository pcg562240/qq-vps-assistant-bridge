import json,sqlite3,unittest
from adapter_fixture import SCHEMA,admit,after_commit_ack
def item(mid,text,kind='text',owner='fixture-owner'):
    return dict(from_user_id=owner,message_id=mid,context_token='fixture-only',kind=kind,text=text)
def packet(items,ids):
    return json.dumps(dict(msgs=items,commit=dict(cursor='next',ids=ids))).encode()
class Fixture(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.executescript(SCHEMA)
    def test_album_and_order(self):
        admit(self.db,packet([item(22,'hello'),item(22,'photo','image'),item(23,'stranger',owner='else')],[22,23]),'fixture-owner',10)
        self.assertEqual(self.db.execute('select count(*) from inbox').fetchone()[0],1)
        val=json.loads(self.db.execute('select items from inbox').fetchone()[0])
        self.assertEqual([x['kind'] for x in val],['text','image'])
        self.assertNotIn('context_token',val[0])
    def test_no_cursor_or_poll_until_ack(self):
        data=packet([item(22,'hello')],[22])
        admit(self.db,data,'fixture-owner',10)
        self.assertFalse(after_commit_ack(self.db,'COMMIT_ERROR'))
        with self.assertRaises(ValueError): admit(self.db,data,'fixture-owner',11)
        self.assertTrue(after_commit_ack(self.db,'COMMIT_OK'))
        admit(self.db,data,'fixture-owner',12)
        self.assertEqual(self.db.execute('select count(*) from inbox').fetchone()[0],1)
    def test_bad_id_fails_closed(self):
        with self.assertRaises(ValueError): admit(self.db,packet([item(22,'hello')],[]),'fixture-owner',10)
        self.assertEqual(self.db.execute('select count(*) from upstream_commit').fetchone()[0],0)
        self.assertEqual(self.db.execute('select count(*) from inbox').fetchone()[0],0)
