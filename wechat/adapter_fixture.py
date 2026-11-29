"""Offline candidate for admitting v1.3.2 poll envelopes before cursor commit."""
import json
import sqlite3
from collections import OrderedDict

SCHEMA="""CREATE TABLE IF NOT EXISTS inbox(
  id TEXT PRIMARY KEY, items TEXT NOT NULL, context TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending', created INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS upstream_commit(
  singleton INTEGER PRIMARY KEY CHECK(singleton=1), payload TEXT NOT NULL
);"""
KINDS={'text','image','voice','video','file'}

def parse(blob, owner, media_root=None):
    from media_candidate import normalize
    refs=[]
    if type(blob) is not bytes or len(blob)>2_000_000:
        raise ValueError('polled payload size')
    x=json.loads(blob)
    if not isinstance(x,dict) or not isinstance(x.get('msgs'),list):
        raise ValueError('poll envelope')
    c=x.get('commit')
    if not isinstance(c,dict) or set(c)!={'cursor','ids'} or not isinstance(c['cursor'],str) or len(c['cursor'])>65536 or not isinstance(c['ids'],list) or len(c['ids'])>4096:
        raise ValueError('cursor envelope')
    def valid_id(a):
        return type(a) in (int,str) and 0<len(str(a))<=256 and not any(ord(k)<32 for k in str(a))
    if not all(valid_id(m) for m in c['ids']):
        raise ValueError('invalid commit id')
    cids={str(m) for m in c['ids']}
    grouped=OrderedDict()
    for m in x['msgs']:
        if not isinstance(m,dict):
            raise ValueError('invalid item')
        if m.get('from_user_id')!=owner:
            continue
        mid=m.get('message_id')
        if not valid_id(mid) or str(mid) not in cids:
            raise ValueError('unconfirmable owner id')
        mid=str(mid)
        ctx=m.get('context_token')
        if type(ctx) is not str or not 0<len(ctx)<=8192:
            raise ValueError('invalid reply context')
        items,old=grouped.setdefault(mid,([],ctx))
        if old!=ctx or len(items)>=16:
            raise ValueError('ambiguous message')
        kind=m.get('kind')
        if type(kind) is not str:
            raise ValueError('message kind')
        # Preserve order and any text/quote. No tokens, sender IDs, paths/URLs
        # will be exposed by the downstream worker JSON.
        item={'kind':kind if kind in KINDS else 'unknown'}
        for field in ('text','quoted_text'):
            if field in m:
                val=m[field]
                if type(val) is not str or len(val)>32768:
                    raise ValueError('invalid text field')
                item[field]=val
        item['has_media']=bool(m.get('media_path')) if kind in {'image','file','voice','video'} else False
        if item['has_media'] and media_root is not None:
            leaf=normalize(media_root,m.get('media_path'))
            item['has_media']=bool(leaf)
            if leaf: refs.append((mid,len(items),leaf))
        items.append(item)
    return grouped,c,refs

def admit(db,blob,owner,now,media_root=None):
    rows,c,refs=parse(blob,owner,media_root)
    accepted=set()
    with db:
        db.execute('BEGIN IMMEDIATE')
        if db.execute('SELECT 1 FROM upstream_commit').fetchone():
            raise ValueError('previous upstream commit unresolved')
        for mid,(items,ctx) in rows.items():
            added=db.execute('INSERT INTO inbox(id,items,context,created) VALUES(?,?,?,?) ON CONFLICT(id) DO NOTHING',
                       (mid,json.dumps(items,ensure_ascii=False),ctx,now)).rowcount
            if added: accepted.add(mid)
        for mid,slot,leaf in refs:
            if mid in accepted:
                db.execute('INSERT INTO media_ref VALUES(?,?,?)',(mid,slot,leaf))
        db.execute('INSERT INTO upstream_commit VALUES(1,?)',(json.dumps(c,ensure_ascii=False),))

def after_commit_ack(db, transport_result):
    if transport_result!='COMMIT_OK':
        return False
    with db:
        db.execute('DELETE FROM upstream_commit')
    return True
