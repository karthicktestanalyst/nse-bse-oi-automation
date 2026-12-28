"""Recover only a trusted, same-day scheduled archive from this workflow."""
import json, os, subprocess
from pathlib import Path
from datetime import datetime
from market_context import IST
import delivery


def output(key,value):
    with open(os.environ['GITHUB_OUTPUT'],'a',encoding='ascii') as f:
        print(f'{key}={value}',file=f)


def api(path):
    return json.loads(subprocess.check_output(['gh','api','repos/'+os.environ['GITHUB_REPOSITORY']+'/actions/'+path]))


def download(run,name):
    subprocess.run(['gh','run','download',str(run),'--repo',os.environ['GITHUB_REPOSITORY'],
                    '--name',name,'--dir','build'],check=True)


def history(day):
    # Every potential sender must be accounted for, even if its runner disappeared.
    rows=api(f'workflows/daily.yml/runs?branch=main&created={day}&per_page=100')
    if rows['total_count']>=100:
        raise RuntimeError('Incomplete workflow history')
    source=None
    receipt=None
    for run in sorted(rows['workflow_runs'],key=lambda x:x['id']):
        rid=run['id']
        if rid==int(os.environ['GITHUB_RUN_ID']):
            continue
        if run['event'] not in ('schedule','workflow_dispatch'):
            continue
        if run['head_branch']!='main':
            raise RuntimeError('Untrusted history')
        artifacts=api(f'runs/{rid}/artifacts?per_page=100')
        names={a['name'] for a in artifacts['artifacts'] if not a['expired']}
        if artifacts['total_count']!=len(names):
            raise RuntimeError('Incomplete artifact history')
        if 'oi-delivery-'+str(day) in names:
            raise RuntimeError('Legacy reservation exists. Refusing duplicate delivery.')
        if 'oi-schedule-'+str(day) in names:
            if source:
                raise RuntimeError('Ambiguous archive')
            source=rid
        mark=f'oi-start-{day}-{rid}'
        done=f'oi-receipts-{day}-{rid}'
        if mark not in names and done not in names:
            jobs=api(f'runs/{rid}/jobs?filter=all&per_page=100')
            if jobs['total_count']>=100 or any(
                step['name'].startswith(('Send pending messages','Send one standard PDF'))
                and step['conclusion']!='skipped'
                for job in jobs['jobs'] for step in job.get('steps',[])):
                raise RuntimeError('Prior send without journal. Inspect Telegram before proceeding.')
        if mark in names or done in names:
            if not source or not {mark,done}<=names:
                raise RuntimeError('Missing checkpoint. Inspect prior delivery before resuming.')
            receipt=rid
    return source,receipt


def main():
    day=datetime.now(IST).date()
    source,receipt=history(day)
    # Fail closed if the workflow list has not caught up with published artifacts.
    name='oi-schedule-'+str(day)
    matches=api('artifacts?name='+name+'&per_page=100')
    if matches['total_count']!=int(source is not None) or any(
            a['workflow_run']['id']!=source for a in matches['artifacts']):
        raise RuntimeError('Archive and run history disagree. Wait for the next check.')
    if not source:
        output('pending','yes')
        return
    if os.getenv('ENABLED')!='true' or os.getenv('GITHUB_RUN_ATTEMPT')!='1':
        print('Already archived. Delivery disabled or rerun.')
        return
    download(source,'oi-schedule-'+str(day))
    digest,_=delivery.load(Path('build/reports'),day)
    if receipt:
        download(receipt,f'oi-receipts-{day}-{receipt}')
        state=json.loads(delivery.STATE.read_text(encoding='ascii'))
        delivery.check(state,digest,day)
        if len(state['ids'])==15:
            print('All 15 items already confirmed.')
            return
    output('resume',day.isoformat())


if __name__=='__main__':
    main()
