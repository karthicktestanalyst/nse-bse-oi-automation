"""Check prior run markers before reserving a day. Never read Telegram credentials."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import json, os, urllib.request

def reserve(day, rows, today):
    if day != today.isoformat():
        raise ValueError("Refusing a stale report")
    return not any(row['name'] == 'oi-delivery-' + day for row in rows)

if __name__ == '__main__':
    day = os.environ['DAY']
    today = datetime.now(timezone(timedelta(hours=5, minutes=30))).date()
    url = ("https://api.github.com/repos/" + os.environ['GITHUB_REPOSITORY']
           + "/actions/artifacts?name=oi-delivery-" + day)
    request = urllib.request.Request(url, headers={'Authorization': 'Bearer ' + os.environ['GH_TOKEN']})
    with urllib.request.urlopen(request, timeout=20) as response:
        rows = json.load(response)['artifacts']
    if reserve(day, rows, today):
        Path('build/reservation.txt').write_text(day, encoding='ascii')
        with open(os.environ['GITHUB_OUTPUT'], 'a', encoding='ascii') as out:
            print('ready=yes', file=out)
    else:
        print("Delivery already reserved for this IST date. Skipping.")
