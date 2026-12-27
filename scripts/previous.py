"""Stop later scheduled checks once the day's scheduled PDF is archived."""
from datetime import datetime, timedelta, timezone
import json
import os
import urllib.request

day = datetime.now(timezone(timedelta(hours=5, minutes=30))).date()
name = 'oi-schedule-' + day.isoformat()
url = 'https://api.github.com/repos/' + os.environ['GITHUB_REPOSITORY'] + '/actions/artifacts?name=' + name
req = urllib.request.Request(url, headers={'Authorization': 'Bearer ' + os.environ['GH_TOKEN']})
with urllib.request.urlopen(req, timeout=20) as response:
    results = json.load(response)['artifacts']
if any(row['name'] == name and not row['expired'] for row in results):
    print('Already archived for this session. No work needed.')
else:
    with open(os.environ['GITHUB_OUTPUT'], 'a', encoding='ascii') as output:
        print('pending=yes', file=output)
