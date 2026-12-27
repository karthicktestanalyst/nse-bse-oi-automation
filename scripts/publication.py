"""Check the NSE workbook itself, irrespective of the server's file name."""
import math
import os
from pathlib import Path
import tempfile
from urllib.request import Request, urlopen

MONTHS = 'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split()
HOSTS = ('nsearchives.nseindia.in', 'nsearchives.nseindia.com')
REQUIRED = {f'{name} {kind}' for name in ('INDEX', 'NIFTY', 'BANKNIFTY', 'STOCK')
            for kind in ('FUTURES', 'OPTIONS')}
LIMIT = 4 * 1024 * 1024


def stamp(day):
    return f'{day.day:02d}-{MONTHS[day.month - 1]}-{day.year:04d}'


def filename(day):
    return f'fii_stats_{stamp(day)}.xls'


def check_rows(rows, day):
    expected = 'FII DERIVATIVES STATISTICS FOR ' + stamp(day)
    if not rows or not rows[0] or ' '.join(str(rows[0][0]).split()).upper() != expected.upper():
        raise ValueError('Workbook heading does not match the requested session')
    seen = set()
    for row in rows:
        name = ' '.join(str(row[0]).upper().split()) if row else ''
        if name not in REQUIRED:
            continue
        if name in seen or len(row) < 7:
            raise ValueError('Duplicate or incomplete derivatives row')
        for i, raw in enumerate(row[1:7]):
            number = float(raw)
            if not math.isfinite(number) or number < 0 or (i % 2 == 0 and not number.is_integer()):
                raise ValueError('Invalid contracts or rupee amount')
        seen.add(name)
    if seen != REQUIRED:
        raise ValueError('Missing required derivatives rows')


def check_file(path, day):
    from option3_analytics import _read_xls_rows
    size = path.stat().st_size
    if not 512 <= size <= LIMIT or size % 512:
        raise ValueError('Incomplete Excel file')
    check_rows(_read_xls_rows(path), day)


def fetch(day, folder):
    dest = Path(folder) / filename(day)
    dest.parent.mkdir(parents=True, exist_ok=True)
    for host in HOSTS:
        url = f'https://{host}/content/fo/{dest.name}'
        try:
            req = Request(url, headers={'User-Agent': 'Mozilla/5.0',
                'Referer': 'https://www.nseindia.com/all-reports-derivatives'})
            with urlopen(req, timeout=15) as resp:
                if resp.status != 200 or resp.geturl() not in {
                    f'https://{h}/content/fo/{dest.name}' for h in HOSTS}:
                    raise ValueError('Unverified response')
                data = resp.read(LIMIT + 1)
                if len(data) > LIMIT or int(resp.headers.get('Content-Length', len(data))) != len(data):
                    raise ValueError('Incomplete download')
            with tempfile.TemporaryDirectory(dir=folder) as tmp:
                candidate = Path(tmp) / dest.name
                candidate.write_bytes(data)
                check_file(candidate, day)
                os.replace(candidate, dest)
            print(f'Validated {dest.name} from {host}: internal date and 8 data rows verified.')
            return dest
        except Exception as exc:
            print(f'{host}/{dest.name} unavailable or invalid ({type(exc).__name__}).')
    return None
