"""A single verified, date-specific input for the reading guide and calculator."""
import datetime as dt
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
import json
import option3_analytics as op
import publication

GROUPS = ['FII','DII','Pro','Client']
FIELDS = ['Future Index','Option Index Call','Option Index Put',
          'Future Stock','Option Stock Call','Option Stock Put']
BASE = {'MONTHLY_EXPIRY_T0':.35,'NIFTY_EXPIRY_T0':.35,'POST_EXPIRY_T1':.50,
        'SENSEX_EXPIRY_THU':.85,'CLEAN_NON_EXPIRY':1.0}


def contracts(units, lot):
    return int((Decimal(units) / lot).to_integral_value(rounding=ROUND_HALF_UP))


def make_chain(symbol, bh, current, prior):
    expiry = bh['near_exp']
    def options(source):
        return [a for a in source if a['TckrSymb']==symbol and a['FinInstrmTp']=='IDO'
                and a['XpryDt']==expiry and a['XpryDt']>a['TradDt']]
    now, old = options(current), options(prior)
    lots = {int(a['NewBrdLotQty']) for a in now+old}
    if not now or len(lots)!=1 or min(lots)<=0:
        raise ValueError('Missing chain or incompatible lots for '+symbol)
    lot = lots.pop()
    def index(rows):
        out = {}
        for a in rows:
            k = float(a['StrkPric'])
            key = (int(k) if k.is_integer() else k, a['OptnTp'])
            out[key] = out.get(key,0) + int(float(a['OpnIntrst']))
        return out
    today, yesterday = index(now), index(old)
    rows = [[k]+[source.get((k,t),0) for t in ['PE','CE'] for source in [yesterday,today]]
            for k in sorted({x for x,t in today})]
    future = sorted([[a['XpryDt'],float(a['PrvsClsgPric']),float(a['ClsPric']),
                      int(float(a['ChngInOpnIntrst'])),int(a['NewBrdLotQty'])]
                     for a in current if a['TckrSymb']==symbol and a['FinInstrmTp']=='IDF'])
    spot = bh['spot']
    comparable = bool(old)
    levels = {}
    for key,side,band,delta in [('near',2,.01,False),('support',2,.02,False),
                                 ('resist',4,.02,False),('added',4,.02,True)]:
        candidates=[]
        for row in rows:
            k=row[0]
            if not (spot*(1-band)<=k<spot if side==2 else spot<k<=spot*(1+band)):
                continue
            oi=contracts(row[side],lot)
            change=contracts(row[side]-row[side-1],lot)
            if comparable and change>0 and oi>0:
                candidates.append([k,oi,change])
        levels[key]=max(candidates,key=lambda x:x[2 if delta else 1],default=[None]*3)
    trials=[]
    for i,(k,*_) in enumerate(rows,12):
        calls=sum((k-x)*c for x,_,p,_,c in rows if x<k)
        puts=sum((x-k)*p for x,_,p,_,c in rows if x>k)
        trials.append([k,calls,puts,calls+puts,i])
    winner=min(trials,key=lambda x:x[3])
    pe,ce=[sum(contracts(row[j],lot) for row in rows) for j in (2,4)]
    if not ce or not future or not spot:
        raise ValueError('Incomplete contract set for '+symbol)
    return dict(name=symbol,spots=[round(spot-bh['spot_chg'],4),spot],expiry=expiry,lot=lot,
        rows=rows,futures=future,levels=levels,comparable=comparable,puts=pe,calls=ce,
        pcr=pe/ce,trials=trials,winner=winner,change=bh['spot_pct'],flow=bh['flow_en'],
        doi=bh['fut_doi'],top=[max(rows,key=lambda row:contracts(row[j],lot))[0] for j in (2,4)])


def assemble(curr,prev,an,nf,ctx,extra,files):
    dates=[prev['report_date'],curr['report_date']]
    day=dates[1]
    urls={'cash':'https://www.nseindia.com/api/fiidiiTradeReact',
          'bsepart':'https://www.bseindia.com/markets/derivatives/derireports/derimarketdisclosures_pg'}
    for tag,date in zip(['prev','curr'],dates):
        urls['oi_'+tag]=f'https://nsearchives.nseindia.com/content/nsccl/fao_participant_oi_{date:%d%m%Y}.csv'
        urls['fo_'+tag]=op.NSE_BHAV_URL.format(yyyymmdd=date.strftime('%Y%m%d'))
        urls['bse_'+tag]=op.BSE_BHAV_URL.format(yyyymmdd=date.strftime('%Y%m%d'))
        urls['fii_'+tag]='https://nsearchives.nseindia.in/content/fo/'+publication.filename(date)
    import market_context as mc
    urls.update(gift=mc.GIFT, india_indices=mc.INDEX.format(day), holidays=mc.HOL)
    chains=[]
    for ex,names in [('nse',['NIFTY','BANKNIFTY']),('bse',['SENSEX'])]:
        pair=[files.get(ex+'_bhav_'+t) for t in ('prev','curr')]
        if not all(pair):
            if ex=='bse': continue
            raise ValueError('Missing NSE file')
        try:
            prior,current=[op.read_udiff_rows(f) for f in pair]
            if any({a['TradDt'].strip() for a in rows}!={date.isoformat()} for rows,date in zip((prior,current),dates)):
                raise ValueError('Bhavcopy session mismatch')
            for name in names:
                chains.append(make_chain(name,extra['bhav'][name],current,prior))
        except (KeyError,ValueError,IndexError):
            if ex!='bse':raise
            print('Sensex excluded because the matching live comparison was unavailable.')
    fii=[]
    for sym in ['NIFTY','BANKNIFTY','STOCK']:
        for typ in ['FUTURES','OPTIONS']:
            name=sym+' '+typ
            z=extra['fii'][name]
            fii.append([name,z['buy_cr'],z['sell_cr'],round(z['oi_cr']-z['d_oi_cr'],2),z['oi_cr']])
    data=[prev['data'],curr['data']]
    moves={}
    for g in GROUPS+['TOTAL']:
        moves[g]=[]
        for field in FIELDS:
            a,b,x,y=[o[g][field+' '+side] for o in data for side in ('Long','Short')]
            moves[g].append([a,b,a-b,x,y,x-y,x-a,y-b,(x-y)-(a-b)])
    def changes(g,offset):
        a,b,c=[row[8] for row in moves[g][offset:offset+3]]
        return [a,b,c,b-c,a+b-c]
    summary={g:changes(g,0)+changes(g,3) for g in GROUPS}
    summary['FII + Pro']=[a+b for a,b in zip(summary['FII'],summary['Pro'])]
    monthly=op._last_tuesday(day.year,day.month)
    if monthly<day:
        monthly=op._last_tuesday(day.year+int(day.month==12),day.month%12+1)
    cash=[[ctx[n+'_cash_'+f] for f in ('buy','sell','net')] for n in ['fii','dii']]
    bse=ctx.get('bse_table_2') or {}
    if str(bse.get('date','')) not in (day.isoformat(),day.strftime('%d-%b-%Y')): bse={}
    return dict(dates=list(map(str,dates)),urls=urls,oi=data,cash=cash,fii=fii,chains=chains,
        moves=moves,summary=summary,monthly=str(monthly),base=BASE[nf['regime_code']],
        stockWeight=.5 if nf['regime_code']=='MONTHLY_EXPIRY_T0' else 1,
        nf=nf,pcr=[an['pcr_prev'],an['pcr_curr']],bse=bse,
        market_line=mc.line(ctx), next_session=ctx.get('next_session','—'),
        vix=ctx.get('india_vix'), gift=ctx.get('gift_nifty'),
        reconciled=all(an[x]['clean'] for x in ['rec_curr','rec_prev']))

