"""Private worker-to-iLink send contract. No automatic send retry."""
import hashlib

def reply_once(client, owner, delivery_key, text, context):
    if not (type(context) is str and 0<len(context)<=8192 and
            type(text) is str and 0<len(text)<=8000 and text.strip() and not text.strip().startswith("--")):
        return 'failed'
    token=client.load_session().get('bot_token')
    if not token:
        return 'failed'
    outgoing='muse-wechat-'+hashlib.sha256(delivery_key.encode()).hexdigest()[:32]
    try:
        response=client._send_raw(owner,context,text,token,client_id=outgoing)
    except Exception:
        return 'needs_check'
    if not isinstance(response,dict):
        return 'needs_check'
    code=response.get('code')
    ret=response.get('ret')
    if ((type(code) is int and code in (-14,)) or (type(ret) is int and ret==-2)):
        return 'failed'
    if (code is not None and (type(code) is not int or code!=0)) or (ret is not None and (type(ret) is not int or ret!=0)):
        return 'needs_check'
    mid=response.get('message_id')
    if type(mid) not in (int,str) or not str(mid).strip() or mid==0:
        return 'needs_check'
    return 'sent'
