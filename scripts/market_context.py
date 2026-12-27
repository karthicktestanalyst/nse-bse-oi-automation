"""Optional exchange context. Never substitute a different session's quote."""
import csv, json, math, os, re, subprocess, tempfile, urllib.request
from datetime import datetime, timedelta, timezone, date
from concurrent.futures import ThreadPoolExecutor
from html import unescape
from nse_participant_oi_report import find_chromium_browser

IST = timezone(timedelta(hours=5, minutes=30))
GIFT = 'https://www.nseindia.com/api/marketStatus'
HOL = 'https://www.nseindia.com/api/holiday-master?type=trading'
BSE = 'https://www.bseindia.com/markets/derivatives/derireports/derimarketdisclosures_pg'
INDEX = 'https://nsearchives.nseindia.com/content/indices/ind_close_all_{:%d%m%Y}.csv'


def get(url):
    req = urllib.request.Request(url, headers={'User-Agent':'Mozilla/5.0','Referer':'https://www.nseindia.com/'})
    with urllib.request.urlopen(req, timeout=12) as r:
        return r.read().decode('utf-8-sig')


def quote(price, change):
    p, c = float(price), float(change)
    if not (p > 0 and math.isfinite(p) and math.isfinite(c)):
        raise ValueError('Invalid market value')
    return dict(price=p, change_pct=c)


def vix(text, day):
    row, = [r for r in csv.DictReader(text.splitlines()) if r['Index Name'].strip().upper()=='INDIA VIX'
            and r['Index Date'].strip()==day.strftime('%d-%m-%Y')]
    return quote(row['Closing Index Value'], row['Change(%)'])


def gift(data, day, now):
    q = data['giftnifty']
    stamp = datetime.strptime(q['TIMESTMP'], '%d-%b-%Y %H:%M').replace(tzinfo=IST)
    if (q['SYMBOL']!='NIFTY' or q['INSTRUMENTTYPE']!='FUTIDX' or stamp.date()!=day
            or stamp.hour<15 or stamp>now or datetime.strptime(q['EXPIRYDATE'],'%d-%b-%Y').date()<day):
        raise ValueError('Wrong GIFT session')
    return dict(quote(q['LASTPRICE'],q['PERCHANGE']), timestamp=stamp.isoformat(), expiry=q['EXPIRYDATE'])


def next_day(data, day, specials=''):
    closed = {datetime.strptime(row['tradingDate'],'%d-%b-%Y').date() for row in data['FO']}
    opened = {date.fromisoformat(s.strip()) for s in specials.split(',') if s.strip()}
    for n in range(1,16):
        d = day+timedelta(days=n)
        if d in opened:
            return d.isoformat()
        if d.year not in {h.year for h in closed}:
            raise ValueError('Calendar year not covered')
        if d.weekday()<5 and d not in closed:
            return d.isoformat()
    raise ValueError('Calendar incomplete')


def table(html, day):
    html = re.sub(r'<!--.*?-->|<(script|style)\b.*?</\1>', '', html, flags=re.S|re.I)
    def clean(t):
        return ' '.join(unescape(re.sub('<[^>]+>', ' ', t)).split())
    text = clean(html)
    heading = re.search(r'participant\s*[- ]?wise open interest\s*[-–:]?\s*as on\s*:?\s*([A-Za-z]{3,9}\s+\d{1,2},?\s*\d{4}|\d{1,2}[- ]\w+[- ,]+\d{4})',text,re.I)
    if not heading:
        return None
    target = re.sub('[^a-z0-9]','',heading[1].lower())
    if target not in {day.strftime(fmt).lower().replace(' 0',' ').replace(' ','') for fmt in
                      ('%b %d %Y','%B %d %Y',' %d %b %Y',' %d %B %Y')} | {
                      day.strftime(fmt).lower() for fmt in ('%b%d%Y','%B%d%Y','%d%b%Y','%d%B%Y')}:
        return None
    fields='fut_idx_l fut_idx_s fut_stk_l fut_stk_s opt_idx_cl opt_idx_pl opt_idx_cs opt_idx_ps opt_stk_cl opt_stk_pl opt_stk_cs opt_stk_ps total_l total_s'.split()
    groups={'client':'Client','fii':'FII','dii':'DII','pro':'Pro','total':'TOTAL'}
    rows={}
    for match in re.finditer(r'<tr\b[^>]*>(.*?)</tr>',html,re.S|re.I):
        row=match[1]
        cells=[clean(x) for x in re.findall(r'<t[dh]\b[^>]*>(.*?)</t[dh]>',row,re.I|re.S)]
        if not cells or cells[0].lower() not in groups or len(cells)!=15:
            continue
        # Only read rows following the dated OI heading, never the earlier volume table.
        if heading.end()>len(clean(html[:match.start()])):
            continue
        key=groups[cells[0].lower()]
        if key in rows:
            return None
        rows[key]=[int(x.replace(',','')) if x not in ('','-','–') else 0 for x in cells[1:]]
        if key=='TOTAL':
            break
    if set(rows)!=set(groups.values()) or not any(rows['TOTAL']):
        return None
    for j,total in enumerate(rows['TOTAL']):
        if total!=sum(rows[k][j] for k in ('FII','DII','Pro','Client')):
            return None
    if any(min(v)<0 for v in rows.values()) or any(rows['TOTAL'][i]!=rows['TOTAL'][j] for i,j in [(0,1),(2,3),(4,6),(5,7),(8,10),(9,11),(12,13)]):
        return None
    return dict({k:dict(zip(fields,v)) for k,v in rows.items()},date=day.isoformat())


def disclosure(day):
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        run=subprocess.run([find_chromium_browser(),'--headless=new','--disable-gpu','--no-first-run',
            '--user-data-dir='+tmp,'--virtual-time-budget=12000','--dump-dom',BSE],
            capture_output=True,timeout=30,check=True)
        return table(run.stdout.decode('utf8','replace'),day)


def collect(day, historical=False):
    jobs={'india_vix':lambda:vix(get(INDEX.format(day)),day),
          'next_session':lambda:next_day(json.loads(get(HOL)),day,os.getenv('SPECIAL_SESSIONS','')),
          'bse_table_2':lambda:disclosure(day)}
    if not historical:
        jobs['gift_nifty']=lambda:gift(json.loads(get(GIFT)),day,datetime.now(IST))
    result={}
    with ThreadPoolExecutor(4) as pool:
        tasks={name:pool.submit(fn) for name,fn in jobs.items()}
        for name,task in tasks.items():
            try:
                value=task.result()
                if value:
                    result[name]=value
            except (ValueError,KeyError,TypeError,IndexError,OSError,subprocess.SubprocessError,RuntimeError):
                pass
            print(name, 'verified' if name in result else 'unavailable')
    result['next_open_label']=result.get('next_session','—')
    return result


def line(ctx):
    v,g=ctx.get('india_vix'),ctx.get('gift_nifty')
    a=f"{v['price']:.2f} ({v['change_pct']:+.2f}%)" if v else '—'
    b=f"{g['price']:,.2f} ({g['change_pct']:+.2f}%) {g['timestamp'][11:16]} IST" if g else '—'
    return f"India VIX {a}   •   GIFT Nifty {b}"

