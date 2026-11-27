"""Read-only notification; never claims a row or returns message content."""
import json
import time

WAIT = 10.0
STEP = 0.5

def parse(raw):
    opts = json.loads(raw.decode("utf-8")) if raw else {}
    if type(opts) is not dict or not set(opts) <= {"ignore_ids"}:
        raise ValueError()
    ids = opts.get("ignore_ids", [])
    if type(ids) is not list or len(ids) > 16 or any(
        type(i) is not str or not i or len(i) > 256 for i in ids
    ):
        raise ValueError()
    return tuple(dict.fromkeys(ids))

def wait(db, owner, ignore, gate):
    if not isinstance(owner, str) or not owner:
        raise ValueError()
    deadline = time.monotonic() + WAIT
    excluded = (" AND msg_id NOT IN (" + ",".join("?" for _ in ignore) + ")") if ignore else ""
    sql = ("SELECT msg_id,received_at FROM inbound WHERE status='pending' "
           "AND scene='c2c' AND openid=? AND received_at>? AND received_at<=?" +
           excluded + " ORDER BY received_at,msg_id LIMIT 1")
    while True:
        if not gate.is_file():
            return {"status":"not_enabled"}
        now = time.time()
        cur = db.execute(sql, (owner, now - 3600, now, *ignore))
        try:
            row = cur.fetchone()
        finally:
            cur.close()
        if row:
            return {"status":"ready", "msg_id":row[0], "received_at":row[1]}
        left = deadline - time.monotonic()
        if left <= 0:
            return {"status":"timeout"}
        time.sleep(min(STEP,left))
