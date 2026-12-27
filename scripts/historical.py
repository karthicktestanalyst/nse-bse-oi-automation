"""Manual regression test for the reference date. No Telegram calls or delivery outputs."""
from datetime import date
from pathlib import Path
import json
import subprocess
import sys
import market_context
import nse_participant_oi_report as oi

folder = Path('build')
folder.mkdir(exist_ok=True)
today, prior = date(2026, 12, 24), date(2026, 12, 23)
for day in (today, prior):
    path = oi.download_nse_csv(day, folder)
    if not path or oi.parse_nse_oi_csv(path)['report_date'] != day:
        raise RuntimeError(f'Unable to verify NSE archive for {day}')
context = folder / 'test-context.json'
context.write_text(json.dumps(dict(fii_cash_net=-1855.15, dii_cash_net=2211.20,
    fii_cash_buy=7177.25, fii_cash_sell=9032.40, dii_cash_buy=14492.91,
    dii_cash_sell=12281.71, **market_context.collect(today, historical=True))), encoding='utf8')
result = subprocess.run([sys.executable, oi.__file__, '--no-send', '--auto-fetch',
    '--target-date', '24122026', '--out-dir', str(folder), '--context-json', str(context),
    '--bundle-dir', str(folder / 'reports'),
    '--pdf-out', str(folder / 'test-24122026.pdf')], check=True, stdout=subprocess.PIPE,
    text=True, encoding='utf8')
print(result.stdout)
for expected in ('8Pt=-5/8', 'Eff -250,007', 'PART_12_LEN:', 'PDF_GENERATED:'):
    if expected not in result.stdout:
        raise RuntimeError('Missing expected check ' + expected)

import delivery
digest,items=delivery.load(folder/'reports',today)
state=dict(day=today.isoformat(),digest=digest,ids=[],pending=None)
from contextlib import redirect_stdout
from io import StringIO
with redirect_stdout(StringIO()):
    delivery.deliver(items,state,lambda i,item: i+1,lambda record: None,lambda delay: None)
if state['ids']!=list(range(1,16)):
    raise RuntimeError('Unexpected simulated delivery order')
print('Simulated 12 HTML parts and three documents without Telegram access.')
