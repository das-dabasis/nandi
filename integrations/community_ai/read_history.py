"""Read-only child helper. Uses Community AI's Graph client, never its reply pipeline."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import re
import sys

if __package__:
    from .conversation_history import history_snapshot
else:
    from conversation_history import history_snapshot


def fetch_snapshot(client: object, conversation_id: str, page_id: str) -> dict:
    if not re.fullmatch(r"(?:t_)?[0-9]{1,80}", conversation_id):
        raise ValueError('Invalid conversation identity')
    messages = client.get_messages(conversation_id)
    customers = [m for m in messages if str(m.get('from',{}).get('id') or '') not in {'',page_id}]
    latest = max(customers,key=lambda m:str(m.get('created_time') or ''),default={})
    customer_id = str(latest.get('from',{}).get('id') or 'unknown')
    return {**history_snapshot(messages,page_id=page_id,recipient_id=customer_id),
        'ready':True,'conversation_id':conversation_id,'live':True,
        'refreshedAt':datetime.now(timezone(timedelta(hours=6))).strftime('%d %b %Y · %I:%M %p Bangladesh'),
        'status':'Refreshed from Facebook. Times are in Bangladesh time. Only API-accessible messages are shown.'}


def main() -> int:
    sys.path.insert(0,str(Path.cwd()))
    from dotenv import load_dotenv
    load_dotenv(Path.cwd()/'.env',override=True)
    from reply_facebook.auto_reply.config import load_config
    from reply_facebook.auto_reply.graph_client import FacebookGraphClient
    request=json.loads(sys.stdin.read(2000))
    config=load_config()
    result=fetch_snapshot(FacebookGraphClient(config),str(request.get('conversation_id') or ''),str(config.page_id))
    print(json.dumps(result,ensure_ascii=False))
    return 0


if __name__=='__main__':
    try:
        raise SystemExit(main())
    except Exception:
        # Raw Graph errors may contain private URLs or access tokens.
        print(json.dumps({'ready':False,'status':'Facebook history refresh failed. Check connection and Page permissions.'}))
        raise SystemExit(1)
