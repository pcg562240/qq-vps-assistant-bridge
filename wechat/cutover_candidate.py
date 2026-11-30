"""Offline policy checks for the owner-verified login and scheduled sends."""
import datetime as dt
import hashlib,hmac,re
from zoneinfo import ZoneInfo
TZ=ZoneInfo('Asia/Hong_Kong')
JOB_ID=re.compile(r'[a-z][a-z0-9_-]{0,63}')

def bind_candidate(raw, expected_digest, now, expires):
    if now>=expires or not isinstance(raw,list) or len(raw)>1000:
        return None
    matches=set()
    for m in raw:
        if not isinstance(m,dict) or m.get('message_type')!=1: continue
        owner=m.get('from_user_id')
        if type(owner) is not str or not 0<len(owner)<=256: continue
        items=m.get('item_list')
        if not isinstance(items,list) or len(items)!=1 or not isinstance(items[0],dict) or items[0].get('type')!=1: continue
        named=items[0].get('text_item')
        text=named.get('text') if isinstance(named,dict) else None
        if type(text) is str and 0<len(text)<=80:
            d=hashlib.sha256(text.strip().encode()).hexdigest()
            if hmac.compare_digest(d,expected_digest):
                matches.add(owner)
    return next(iter(matches)) if len(matches)==1 else None

def proactive_key(kind, occurrence, now, *, no_before, max_delay=600):
    if (type(kind) is not str or not JOB_ID.fullmatch(kind) or
        type(occurrence) is not int or not no_before<=occurrence<=now or
        now-occurrence>max_delay):
        return None
    if kind=='daily_gold':
        date=dt.datetime.fromtimestamp(occurrence,TZ)
        if (date.hour,date.minute)!=(9,49): return None
        return 'daily_gold:'+date.date().isoformat()
    return f'{kind}:{occurrence}'
