"""Private local Community AI facts, analyzed by Atlas CRM without a network upload."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import shutil
import subprocess


def read_contacts(project: Path) -> tuple[list[dict], dict, int]:
    from ..community_ai.conversation_history import history_snapshot
    root = project / 'reply_intelligence' / 'journeys'
    if not root.is_dir():
        raise ValueError('Community AI journey folder is unavailable')
    contacts, histories, skipped = [], {}, 0
    seen = set()
    files = sorted(root.glob('*_journey.json'))
    for path in files[:1000]:
        try:
            if path.is_symlink() or path.stat().st_size > 2_000_000:
                raise ValueError('Oversized or linked journey')
            data = json.loads(path.read_text(encoding='utf-8'))
            conversation = data.get('conversation', {})
            understanding = data.get('understanding', {})
            metadata = data.get('context', {}).get('metadata', {})
            history = metadata.get('messenger_history', [])
            cid = str(conversation.get('conversation_id') or '')
            if not cid or cid in seen or not isinstance(history, list):
                raise ValueError('Missing identity or history')
            events = [m for m in history if isinstance(m, dict)]
            incoming = [m for m in events if m.get('role') == 'customer']
            # Only real Graph/Page history counts as sent. Rule draft history does not.
            outgoing = [m for m in events if m.get('role') == 'page'
                        and 'replied to your automated welcome message' not in str(m.get('message','')).lower()]
            def at(message):
                value = datetime.fromisoformat(str(message.get('created_time','')).replace('Z','+00:00'))
                if value.tzinfo is None: raise ValueError('Missing timezone')
                return value
            latest = max(incoming, key=at) if incoming else None
            last_page = max(outgoing, key=at) if outgoing else None
            last_at = latest.get('created_time') if latest else understanding.get('latest_timestamp')
            unanswered = ((at(latest) > at(last_page)) if at(latest) != at(last_page) else None) if latest and last_page else True if latest else None
            text = str(latest.get('message','') if latest else understanding.get('latest_message',''))[:2000]
            name = str(conversation.get('user_name') or 'Unnamed contact')[:180]
            progress=metadata.get('conversation_progress',{})
            questions=progress.get('open_questions',[]) if isinstance(progress,dict) else []
            contacts.append({'id':cid,'channel':'Messenger','recipient':name,'page':str(conversation.get('page_name') or 'Facebook Page')[:180],
                'stage':str(data.get('journey',{}).get('current_stage') or 'unknown'), 'incoming':text,
                'lastIncomingAt':str(last_at or ''),'unanswered':unanswered,
                'suppressed':data.get('trust',{}).get('allowed_to_continue') is False or metadata.get('do_not_contact') is True,
                'scenario':str(metadata.get('active_scenario') or ''),
                'journey_action':str(metadata.get('last_next_best_action',{}).get('action') or ''),
                'lastPageReply':str(last_page.get('message','') if last_page else '')[:2000],
                'interests':[str(i)[:180] for i in data.get('user_profile',{}).get('discovered_interests',[])[:8]],
                'openQuestions':[str(q.get('prompt',''))[:400] for q in questions[:8] if isinstance(q,dict) and q.get('status')=='open'],
                'ruleDraft':str('\n'.join(data.get('reply',{}).get('last_reply',[])))[:2000],
                'messageCount':len(events)})
            # Project normalized stored messages back to the shared display-only viewer.
            page_ids={str(m.get('sender_id')) for m in outgoing}
            page_id=next(iter(page_ids),'page')
            customer_id=str(latest.get('sender_id') or 'customer') if latest else 'customer'
            raw=[{'id':m.get('id'),'created_time':m.get('created_time'),
                  'from':{'id':m.get('sender_id'),'name':m.get('sender_name','Unknown')},'message':m.get('message','')} for m in events]
            histories[cid]={**history_snapshot(raw,page_id=page_id,recipient_id=customer_id),
                'ready':True,'conversation_id':cid,'recipient':name,'page':str(conversation.get('page_name') or 'Facebook Page'),
                'status':'Local saved conversation snapshot. Not a live Facebook refresh.'}
            seen.add(cid)
        except (OSError,ValueError,TypeError,KeyError,AttributeError):
            skipped += 1
    return contacts, histories, skipped + max(0,len(files)-1000)


def whatsapp_contacts(snapshot: dict) -> list[dict]:
    """Enquiry events are not full chats, customer qualification, or send permission."""
    latest = {}
    for event in snapshot.get('items',[]):
        identity = str(event.get('customerId') or '')
        if not identity:
            continue
        if identity not in latest or str(event.get('messageAt','')) > str(latest[identity].get('messageAt','')):
            latest[identity] = event
    return [{'id':'wa:'+identity,'channel':'WhatsApp','recipient':str(e.get('displayName') or 'WhatsApp enquiry')[:180],
             'page':'Atlas CRM','stage':'unknown','incoming':'Saved WhatsApp enquiry · '+str(e.get('maskedPhone') or ''),
             'lastIncomingAt':str(e.get('messageAt') or ''),'unanswered':None,'suppressed':False,
             'scenario':'','journey_action':'Review the customer record in Atlas CRM',
             'interests':[],'openQuestions':[],'lastPageReply':'','ruleDraft':'','messageCount':0} for identity,e in latest.items()]


def build_dashboard(project: Path, atlas: Path, *, capacity: int = 10, whatsapp: dict | None = None) -> tuple[dict,dict]:
    messenger_available=(project/'reply_intelligence/journeys').is_dir()
    contacts, histories, skipped = read_contacts(project) if messenger_available else ([],{},0)
    whatsapp = whatsapp or {}
    wa = whatsapp_contacts(whatsapp)
    skipped += max(0,len(contacts)+len(wa)-1000)
    contacts = (contacts+wa)[:1000]
    node = shutil.which('node')
    script = atlas / 'scripts' / 'follow-up-report.mjs'
    if not node or not script.is_file():
        raise ValueError('Atlas follow-up analysis is unavailable locally')
    facts=[{k:r[k] for k in ('id','stage','lastIncomingAt','unanswered','suppressed')} for r in contacts]
    result = subprocess.run([node,str(script)],input=json.dumps({'records':facts,'options':{'capacity':capacity}}),
        capture_output=True,text=True,encoding='utf-8',timeout=15,check=True,
        creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    report=json.loads(result.stdout)
    if report.get('version') != 1 or len(report.get('rows',[])) != len(contacts):
        raise ValueError('Invalid Atlas analysis response')
    by_id={r['id']:r for r in contacts}
    rows=[{**by_id[r['id']],**r} for r in report['rows']]
    channels={name:sum(1 for r in rows if r['channel']==name) for name in ('Messenger','WhatsApp')}
    now=datetime.now(timezone.utc)
    recent=0
    for r in rows:
        try:
            at=datetime.fromisoformat(r['lastIncomingAt'].replace('Z','+00:00'))
            if at.tzinfo and 0 <= (now-at).total_seconds() < 72*3600: recent+=1
        except ValueError: pass
    return {**report,'rows':rows,'channels':channels,'whatsAppConnected':whatsapp.get('connected') is True,
        'whatsAppLimited':whatsapp.get('limited') is True,'ready':True,'skipped':skipped,'total':len(rows),
        'recentContacts':recent,'coverage':[
            {'name':'Messenger','count':channels['Messenger'],'status':'Saved journeys · not a fresh Page download' if messenger_available else 'Not connected · Community AI folder unavailable'},
            {'name':'WhatsApp','count':channels['WhatsApp'],'status':'Cached enquiry events · full chat/API pending'},
            {'name':'Sales outcomes','count':None,'status':'Not connected · no conversion or revenue claim'},
            {'name':'Ad attribution','count':None,'status':'Not joined to these conversations'}],
        'asOf':datetime.now(timezone(timedelta(hours=6))).strftime('%d %b %Y · %I:%M %p Bangladesh'),
        'status':'Atlas analysis · saved Messenger journeys and cached WhatsApp enquiries. Channels are not identity-merged; sales outcomes are not connected.'},histories
