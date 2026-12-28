import unittest, json, os
from datetime import date,datetime
from unittest.mock import patch
import delivery as d
import market_context as mc
import previous

DAY=date(2026,12,24)


class Context(unittest.TestCase):
    def test_quotes(self):
        text='Index Name,Index Date,Closing Index Value,Change(%)\nIndia VIX,24-12-2026,12.66,-3.19'
        self.assertEqual(mc.vix(text,DAY)['change_pct'],-3.19)
        with self.assertRaises(ValueError):
            mc.vix(text.replace('24-','23-'),DAY)
        q=dict(SYMBOL='NIFTY',INSTRUMENTTYPE='FUTIDX',TIMESTMP='24-Dec-2026 19:42',
               LASTPRICE=25000, PERCHANGE=-0.3, EXPIRYDATE='29-Dec-2026')
        now=datetime(2026,12,24,19,45,tzinfo=mc.IST)
        self.assertEqual(mc.gift({'giftnifty':q},DAY,now)['price'],25000)
        for t in ('23-Dec-2026 19:42','24-Dec-2026 21:40'):
            with self.assertRaises(ValueError):
                mc.gift({'giftnifty':dict(q,TIMESTMP=t)},DAY,now)

    def test_calendar(self):
        data={'FO':[dict(tradingDate='25-Dec-2026')]}
        self.assertEqual(mc.next_day(data,DAY),'2026-12-28')
        self.assertEqual(mc.next_day(data,DAY,'2026-12-26'),'2026-12-26')
        with self.assertRaises(ValueError):
            mc.next_day(data,date(2026,12,31))

    def test_table(self):
        def row(group,n):
            return '<tr><td>'+group+'</td>'+f'<td>{n}</td>'*14+'</tr>'
        rows=''.join(row(k,1) for k in ['Client','FII','DII','Pro'])+row('Total',4)
        page=rows+'<h2>Participant wise Open Interest - As on Dec 24,2026</h2>'+rows
        self.assertEqual(mc.table(page,DAY)['TOTAL']['opt_idx_cl'],4)
        self.assertIsNone(mc.table(page.replace('24,','23,'),DAY))
        self.assertIsNone(mc.table(page.replace(row('Total',4),row('Total',3)),DAY))

    def test_optional(self):
        with patch.object(mc,'get',side_effect=OSError),patch.object(mc,'disclosure',return_value=None):
            self.assertEqual(mc.collect(DAY),{'next_open_label':'—'})


class Recovery(unittest.TestCase):
    def setUp(self):
        self.state=dict(ids=[],day=DAY.isoformat(),pending=None,digest='a')
        self.saved=[]
        self.items=list(range(15))

    def run_items(self,post):
        d.deliver(self.items,self.state,post,lambda s:self.saved.append(json.dumps(s)),lambda delay:None)

    def test_rejection_and_restart(self):
        def send(i,item):
            if i==13:
                raise d.bot.Rejected('rate limit')
            return i+100
        with patch('builtins.print'):
            with self.assertRaises(d.bot.Rejected):
                self.run_items(send)
            self.state=json.loads(self.saved[-1])
            d.check(self.state,'a',DAY)
            sent=[]
            self.run_items(lambda i,item:sent.append(item) or i+100)
            self.run_items(lambda i,item:self.fail('duplicate'))
            self.assertEqual(sent,[13,14])
            with self.assertRaises(ValueError):
                d.check(self.state,'other',DAY)

    def test_lost_receipt(self):
        with self.assertRaises(TimeoutError):
            self.run_items(lambda i,item:(_ for _ in ()).throw(TimeoutError()))
        with self.assertRaises(RuntimeError):
            d.check(json.loads(self.saved[-1]),'a',DAY)

    def test_history(self):
        run={'id':42,'event':'schedule','head_branch':'main'}
        items=['oi-schedule-'+str(DAY),f'oi-start-{DAY}-42',f'oi-receipts-{DAY}-42']
        def api(path):
            if path.startswith('workflows'):
                return dict(total_count=1,workflow_runs=[run])
            return dict(total_count=len(items),artifacts=[dict(name=n,expired=False) for n in items])
        with patch.dict(os.environ,GITHUB_RUN_ID='43'),patch.object(previous,'api',api):
            self.assertEqual(previous.history(DAY),(42,42))
            items.pop()
            with self.assertRaises(RuntimeError):
                previous.history(DAY)

    def test_backup_requires_owner_and_live_mode(self):
        env=dict(GITHUB_EVENT_NAME='workflow_dispatch',GITHUB_ACTOR='owner',
                 GITHUB_REPOSITORY_OWNER='owner',DELIVERY_MODE='backup-live')
        self.assertTrue(d.trusted_trigger(env))
        self.assertTrue(d.trusted_trigger(dict(GITHUB_EVENT_NAME='schedule')))
        for changes in [dict(GITHUB_ACTOR='other'),dict(DELIVERY_MODE='draft'),
                        dict(DELIVERY_MODE='historical-test'),dict(GITHUB_EVENT_NAME='repository_dispatch')]:
            self.assertFalse(d.trusted_trigger(dict(env,**changes)))

    def test_both_schedulers_share_history(self):
        for one,two in [('workflow_dispatch','schedule'),('schedule','workflow_dispatch')]:
            runs=[dict(id=rid,event=event,head_branch='main') for rid,event in [(1,one),(2,two)]]
            def mock(path):
                if path.startswith('workflows'):
                    self.assertNotIn('event=',path)
                    return dict(total_count=2,workflow_runs=runs)
                rid=path.split('/')[1]
                names=[f'oi-start-{DAY}-{rid}',f'oi-receipts-{DAY}-{rid}']
                if rid=='1':
                    names.append('oi-schedule-'+str(DAY))
                return dict(total_count=len(names),artifacts=[dict(name=n,expired=False) for n in names])
            with patch.dict(os.environ,GITHUB_RUN_ID='3'),patch.object(previous,'api',mock):
                self.assertEqual(previous.history(DAY),(1,2))

    def test_group_migration(self):
        target=dict(id=-20,type='supergroup',title='Fii data')
        with patch.object(d.bot,'expected_identity',return_value=('-10',42)),patch.object(d.bot,'tg_call') as call:
            call.return_value=dict(result=target)
            self.assertEqual(d.migrated_group('test','-10',d.bot.Migrated(-20)),'-20')
            for changes in [dict(id=-21),dict(type='group'),dict(title='Other')]:
                call.return_value=dict(result=dict(target,**changes))
                with self.assertRaises(d.bot.Rejected):
                    d.migrated_group('test','-10',d.bot.Migrated(-20))

    def test_html(self):
        parts=[f'<b>{tag} {i}/4</b> F&O' for tag in ('Part','பகுதி','ഭാഗം') for i in range(1,5)]
        checked=d.prepare(parts)
        self.assertIn('12/12',checked[-1])
        self.assertIn('F&amp;O',checked[0])
        for suffix in ['<i>','x'*4100]:
            with self.assertRaises(ValueError):
                d.prepare(parts[:-1]+[parts[-1]+suffix])

