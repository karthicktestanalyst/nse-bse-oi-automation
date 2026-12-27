"""Use the session in India. Never send a fallback report."""
import datetime as dt
import json, os, sys, subprocess
import market_cash
import market_context
import publication
from pathlib import Path
import nse_participant_oi_report as oi

def status(message):
    print(message)
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a', encoding='utf8') as f:
            print(message + '\n', file=f)

def main():
    now = dt.datetime.now(dt.timezone(dt.timedelta(hours=5, minutes=30)))
    # The presence of verified exchange files decides whether a session took place.
    if (now.hour, now.minute) < (19, 45):
        status("Skipped. Before 19:45 IST.")
        return
    day = now.date()
    folder = Path('build')
    folder.mkdir(exist_ok=True)
    status(f"Checking {day:%d %b %Y} IST • fao_participant_oi_{day:%d%m%Y}.csv and {publication.filename(day)}")
    path = oi.download_nse_csv(day, folder)
    if not path:
        status("Waiting for the participant CSV. Holiday, unpublished data or network issue. No PDF.")
        return
    try:
        valid = oi.parse_nse_oi_csv(path)['report_date'] == day
    except (ValueError, IndexError, KeyError):
        valid = False
    if not valid:
        status("CSV incomplete or dated incorrectly. No PDF.")
        return
    book = publication.fetch(day, folder)
    if not book:
        status("Waiting for a complete, correctly dated FII workbook. No PDF.")
        return
    context = folder / day.strftime('context_%d%m%Y.json')
    try:
        cash = market_cash.fetch(day)
    except (ValueError, OSError, KeyError):
        status("Waiting for verified NSE cash figures. No PDF.")
        return
    cash.update(market_context.collect(day))
    context.write_text(json.dumps(cash), encoding='utf8')
    target = folder / ('Participant_OI_' + day.strftime('%d%m%Y') + '.pdf')
    subprocess.run([sys.executable, str(Path(oi.__file__)), '--auto-fetch',
        '--target-date',day.strftime('%d%m%Y'),'--out-dir',str(folder),
        '--bundle-dir', str(folder / 'reports'),
        '--fii-stats-curr',str(book),'--context-json',str(context),'--pdf-out',str(target),'--no-send'], check=True)
    if not target.read_bytes().startswith(b'%PDF-'):
        raise RuntimeError("PDF generation failed")
    status(f"Ready for {day.isoformat()}. Verified the dated CSV, FII workbook and cash figures. PDF created.")
    with open(os.environ['GITHUB_OUTPUT'],'a',encoding='utf8') as out:
        print('pdf='+target.as_posix(),file=out)
        print('day='+day.isoformat(),file=out)
if __name__ == '__main__':
    main()
