"""Prepare a local journal before the workflow creates an immutable start marker."""
from datetime import datetime
from pathlib import Path
import json, os
import delivery
from market_context import IST


def reserve(day, rows, today):
    if day != today.isoformat():
        raise ValueError("Refusing a stale report")
    return not any(row['name'] == 'oi-delivery-' + day for row in rows)


if __name__ == '__main__':
    day=datetime.now(IST).date()
    reserve(os.environ['DAY'],[],day)
    digest,_=delivery.load(Path('build/reports'),day)
    if delivery.STATE.exists():
        state=json.loads(delivery.STATE.read_text(encoding='ascii'))
        delivery.check(state,digest,day)
    else:
        state=dict(day=day.isoformat(),digest=digest,ids=[],pending=None)
        delivery.write(state)
    if len(state['ids'])<15:
        Path('build/reservation.txt').write_text(digest,encoding='ascii')
        with open(os.environ['GITHUB_OUTPUT'],'a',encoding='ascii') as out:
            print('ready=yes',file=out)
