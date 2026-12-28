"""Freeze a session bundle, send in order and checkpoint confirmed Telegram IDs."""
from datetime import date, datetime
import hashlib, json, os, re, time, zipfile
from pathlib import Path
import nse_participant_oi_report as bot
from market_context import IST

STATE = Path('build/receipts.json')
TITLES = ['Pre-trade report','Calculation guide','Excel calculator']


def prepare(messages):
    if len(messages)!=12:
        raise ValueError('Expected 12 messages')
    result=[]
    for i,text in enumerate(messages):
        tag=['Part','பகுதி','ഭാഗം'][i//4]
        old=f'{tag} {i%4+1}/4'
        new=f'{tag} {i+1}/12'
        if old not in text and new not in text:
            raise ValueError(f'Unexpected language or part {i+1}')
        text=text.replace(old,new,1)
        text=re.sub(r'&(?!(?:amp|lt|gt|quot|#[0-9]+);)','&amp;',text)
        stack=[]
        for token in re.findall(r'<[^>]*>|[<>]',text):
            if re.fullmatch(r'<(b|i|u|s|code|pre)>',token):
                stack.append(token[1:-1])
            elif not stack or token!='</'+stack.pop()+'>':
                raise ValueError(f'Invalid HTML in part {i+1}: {token[:25]}')
        if stack or len(text)>4096:
            raise ValueError(f'Incomplete or oversized part {i+1}')
        result.append(text)
    return result


def files(root,day):
    stamp=day.strftime('%d%m%Y')
    return [root/f'PreTrade_{stamp}_Trilingual.pdf',root/f'Calculation_Guide_{stamp}_Trilingual.pdf',
            root/f'Participant_OI_Calculator_{stamp}.xlsx']


def checksum(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def save(root,day,messages):
    data=dict(day=day.isoformat(),messages=prepare(messages),
              files={p.name:checksum(p) for p in files(root,day)})
    (root/'messages.json').write_text(json.dumps(data,ensure_ascii=False),encoding='utf8')
    load(root,day)


def load(root,day):
    manifest=root/'messages.json'
    data=json.loads(manifest.read_text(encoding='utf8'))
    docs=files(root,day)
    if data['day']!=day.isoformat() or data['files']!={p.name:checksum(p) for p in docs}:
        raise ValueError('Report date or file digest mismatch')
    if prepare(data['messages'])!=data['messages'] or not zipfile.is_zipfile(docs[2]):
        raise ValueError('Invalid package')
    for p,n in zip(docs,(15,21)):
        if len(re.findall(rb'/Type\s*/Page\b',p.read_bytes()))!=n:
            raise ValueError('Unexpected page count')
    return checksum(manifest),data['messages']+docs


def write(state,path=STATE):
    tmp=path.with_suffix('.tmp')
    tmp.write_text(json.dumps(state),encoding='ascii')
    tmp.replace(path)


def check(state,digest,day):
    ids=state['ids']
    if (state['day']!=day.isoformat() or state['digest']!=digest or not isinstance(ids,list)
            or len(ids)>15 or len(set(ids))!=len(ids) or any(type(v)!=int or v<=0 for v in ids)):
        raise ValueError('Invalid delivery history')
    if state['pending'] is not None:
        raise RuntimeError(f"Unconfirmed item {state['pending']}. Inspect Telegram before recovery.")


def deliver(items,state,post,checkpoint,pause=time.sleep):
    if len(items)!=15 or state['pending'] is not None:
        raise ValueError('Unsafe resume')
    for i in range(len(state['ids']),15):
        state['pending']=i+1
        checkpoint(state)
        try:
            mid=post(i,items[i])
        except bot.Rejected:
            state['pending']=None
            checkpoint(state)
            raise
        if type(mid)!=int or mid<=0 or mid in state['ids']:
            raise RuntimeError('Invalid message receipt')
        state['ids'].append(mid)
        state['pending']=None
        checkpoint(state)
        print(f'Confirmed item {i+1}/15, message ID {mid}',flush=True)
        if i<14:
            pause(3.2)


def trusted_trigger(env):
    event=env.get('GITHUB_EVENT_NAME')
    return event=='schedule' or (
        event=='workflow_dispatch' and env.get('DELIVERY_MODE')=='backup-live'
        and bool(env.get('GITHUB_ACTOR'))
        and env['GITHUB_ACTOR']==env.get('GITHUB_REPOSITORY_OWNER'))


def migrated_group(key,original,error):
    if original!=bot.expected_identity()[0] or error.target==original:
        raise bot.Rejected('Unexpected migration chain')
    group=bot.tg_call(key,'getChat',dict(chat_id=error.target))['result']
    if (str(group.get('id'))!=error.target or group.get('type')!='supergroup'
            or group.get('title','').strip().casefold()!='fii data'):
        raise bot.Rejected('Unexpected migration destination')
    print('Verified Telegram migration to Fii data supergroup')
    return error.target


def main():
    day=datetime.now(IST).date()
    if (not trusted_trigger(os.environ) or os.getenv('GITHUB_REF')!='refs/heads/main'
            or os.getenv('ENABLED')!='true' or os.getenv('GITHUB_RUN_ATTEMPT')!='1'
            or os.getenv('DAY')!=day.isoformat()):
        raise RuntimeError('Live delivery is disabled or stale')
    digest,items=load(Path('build/reports'),day)
    state=json.loads(STATE.read_text(encoding='ascii'))
    check(state,digest,day)
    key=bot.bot_token()
    chat=bot.expected_identity()[0]
    try:
        bot.verify_fii_bot(key,chat)
    except bot.Migrated as error:
        chat=migrated_group(key,chat,error)

    def request(i,item):
        if datetime.now(IST).date()!=day:
            raise RuntimeError('Session changed')
        if i<12:
            receipt=bot.tg_call(key,'sendMessage',dict(chat_id=chat,text=item,parse_mode='HTML'))['result']
        else:
            receipt=bot.tg_upload_document(key,chat,item,f'{day} • {TITLES[i-12]}')['result']
            if receipt.get('document',{}).get('file_name')!=item.name:
                raise RuntimeError('Unexpected document receipt')
        bot.verify_fii_receipt(receipt,chat)
        return receipt['message_id']

    def post(i,item):
        nonlocal chat
        try:
            return request(i,item)
        except bot.Migrated as error:
            # Telegram rejected the original request. Only follow its authenticated target once.
            chat=migrated_group(key,chat,error)
            return request(i,item)

    try:
        deliver(items,state,post,write)
    finally:
        with open(os.environ['GITHUB_STEP_SUMMARY'],'a',encoding='utf8') as summary:
            print(f"Confirmed {len(state['ids'])}/15 for {day}\n",file=summary)
            for i,mid in enumerate(state['ids']):
                print(f"- {('Part '+str(i+1)) if i<12 else TITLES[i-12]} — {mid}",file=summary)


if __name__=='__main__':
    main()

