"""Use the session in India. Never send a fallback report."""
import datetime as dt
import os, sys, subprocess
from pathlib import Path
import nse_participant_oi_report as oi

def main():
    now = dt.datetime.now(dt.timezone(dt.timedelta(hours=5, minutes=30)))
    if now.weekday() >= 5 or now.hour < 18:
        print("Skipped. Weekend or before 18:00 IST.")
        return
    day = now.date()
    folder = Path('build')
    folder.mkdir(exist_ok=True)
    path = oi.download_nse_csv(day, folder)
    if not path:
        print("::warning::No verified NSE file. Holiday, unpublished data or network issue. No PDF.")
        return
    if oi.parse_nse_oi_csv(path)['report_date'] != day:
        print("::warning::NSE internal report date mismatch. No PDF.")
        return
    target = folder / ('Participant_OI_' + day.strftime('%d%m%Y') + '.pdf')
    subprocess.run([sys.executable, str(Path(oi.__file__)), '--auto-fetch',
        '--target-date',day.strftime('%d%m%Y'),'--out-dir',str(folder),
        '--pdf-out',str(target),'--no-send'], check=True)
    if not target.read_bytes().startswith(b'%PDF-'):
        raise RuntimeError("PDF generation failed")
    with open(os.environ['GITHUB_OUTPUT'],'a',encoding='utf8') as out:
        print('pdf='+target.as_posix(),file=out)
if __name__ == '__main__':
    main()
