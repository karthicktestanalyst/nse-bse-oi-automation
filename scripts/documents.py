from datetime import date
from report_data import contracts, GROUPS
from html import escape
def f(n):
    if n is None: return '—'
    return f'{n:,}'.replace('-', '−')

def signed(n):
    return f'{n:+,}'.replace('-', '−') if n else '0'

def sub(a,b):
    return f'{f(a)} − ({f(b)}) = {f(a-b)}'

def render(d, guide=False):
    pages = 7 if guide else 5
    a,b = [date.fromisoformat(x) for x in d['dates']]
    old, new = [x.strftime('%d %b') for x in (a,b)]
    curr = b.strftime('%d %b %Y')
    nf=d['nf']
    pts=nf['pts_detail']
    score=nf['nf_score']
    groups=GROUPS
    ch=d['chains']
    n=ch[0]
    spot=n['spots'][1]
    lot=n['lot']
    pcr=d['pcr']
    ag=d['summary']['FII + Pro']
    cl=d['summary']['Client']
    mov=d['moves']
    cash=round(sum(row[2] for row in d['cash']),2)
    gross=sum(abs(i) for i in mov['FII'][0][6:8])
    grossopt=sum(abs(i[6]) for i in mov['TOTAL'][1:3])
    weight=nf['w_opt']
    ft=nf['eff_fii_fut']
    eff=nf['eff_idx_swing']
    threshold=nf['swing_thr']
    days=(date.fromisoformat(d['monthly'])-b).days
    votes=[(1 if x['futures'][0][2]>x['futures'][0][1] else -1 if x['futures'][0][2]<x['futures'][0][1] else 0) if x['doi'] else 0 for x in ch[:2]]
    votes.append(1 if n['pcr']>=1 else -1 if n['pcr']<=.75 else 0)
    def group_rows(inst):
        offset=0 if inst=='Index' else 5
        return [[k,*map(signed,row[offset:offset+5])] for k,row in d['summary'].items()]
    def cashrows():
        return [[k,*[f'{v:,.2f}' for v in row]] for k,row in zip(groups,d['cash'])]+[['Σ',*[f'{sum(col):,.2f}' for col in zip(*d['cash'])]]]
    def levels():
        return [[z['name'],f"{z['spots'][1]:,.2f}",*[f(z['levels'][key][0]) for key in ('near','support','resist')],f(z['winner'][0])] for z in ch]
    def points():
        data=[('Index',f(eff),f'&gt;{threshold*.4:,.0f} • 1　 &gt;{threshold:,} • 2'),
              ('Fut • FII',f(ft),'&gt;1,000'),
              ('PCR',f'{pcr[1]-pcr[0]:+.5f}',f"&gt;{nf['pcr_thr']:.3f}"),
              ('Cash',f'{cash:+,.2f}','&gt;1,500'),('Stock',f(nf['eff_stk_comb']),'&gt;30,000'),
              ('Client',f(nf['eff_cl_swing']),f'&gt;{threshold:,}'),('Bhav',f(sum(votes)),'≥2')]
        table('Score/Input/Absolute threshold/Points',[[*x,signed(pt)] for x,pt in zip(data,pts.values())])
    def total():
        box('　'.join(signed(x) for x in pts.values())+f'　 =　{signed(score)} / 8')
    def datecols():return old+' / '+new
    p=['''<!doctype html><meta charset=utf-8><style>
    @page{size:A4;margin:0}*{box-sizing:border-box}body{margin:0;color:#16334a;font-family:"Segoe UI","Nirmala UI",sans-serif}
    section{--s:1;height:296.8mm;padding:36px 43px 32px;display:flex;flex-direction:column;break-after:page;font-size:calc(17px * var(--s));line-height:1.48}
    header,footer{display:flex;justify-content:space-between;font:bold 13px "Segoe UI";color:#10685f;padding:10px 0;border-top:3px solid #148479}
    main{flex:1;display:flex;flex-direction:column;justify-content:space-evenly;gap:.56em;padding:.8em 0}
    h1,h3,p{margin:0}h1{font-size:1.75em;line-height:1.32}h3,a{color:#096a63}a{margin-left:9px}
    table{border-collapse:collapse;width:100%;font-size:.91em;font-variant-numeric:tabular-nums}td,th{text-align:right;padding:.32em .45em;border-bottom:1px solid #dbe5eb}td:first-child,th:first-child{text-align:left}th{background:#153952;color:white}tr:nth-child(odd){background:#eff5f7}
    aside{background:#e2f4ef;padding:.65em .85em;border-left:4px solid #148479;font-weight:600}footer{border-top:1px solid #94b8b5}section:last-child{break-after:auto}body{font-variant-numeric:tabular-nums}section{align-items:stretch}main>*{flex-shrink:0}h1{font-weight:700;letter-spacing:-.01em}table{font-size:.88em}td{white-space:nowrap}tr:last-child td{border-bottom:2px solid #9bbebc}footer a{text-decoration:none}.hero{background:#12384d;color:white;padding:.92em 1.2em;border-radius:.45em;display:flex;align-items:center;justify-content:space-between;gap:1em}.hero b{font-size:1.25em;line-height:1.42}.hero strong{font-size:2.35em;white-space:nowrap;color:#ffda9b}.hero small{display:block;margin-top:7px;color:#c8ebe8}h3{font-size:1.14em}section:lang(ta),section:lang(ml){font-size:calc(16px * var(--s));line-height:1.55}section:lang(ta) h1,section:lang(ml) h1{font-size:1.52em}.help{color:#456174;font-size:.92em}p b{color:#075e60}header,footer{flex-shrink:0}a{text-underline-offset:3px}main{gap:.48em}section{height:296.5mm}section:nth-child(odd) header{border-color:#116e76}</style>''']
    def tr(x):return x.split('|')[i] if '|' in x else x
    def start(n,title):
     nonlocal num
     num=n
     tabs=''.join(f'<a href="#p{a}_{n}">{v}</a>' for a,v in enumerate(['English','தமிழ்','മലയാളം']))
     p.append(f'<section id="p{i}_{n}" lang="{["en","ta","ml"][i]}"><header>NSE &amp; BSE　 /　 F&amp;O　 •　 {curr}　 /　 {n:02} <div>{tabs}</div></header><main><h1>{tr(title)}</h1>')
    def end(tab,keys):
     if num==1:
      label=tr('Next scheduled session|அடுத்த வர்த்தக நாள்|അടുത്ത വ്യാപാര ദിവസം')
      p.append(f'<aside>{d["market_line"]}<br>{label}　{d["next_session"]}</aside>')
      keys+=' india_indices gift holidays'
     links=''.join(f'<a href="{d["urls"][k]}">{k.replace("_prev"," −1").replace("_curr","")}</a>' for k in keys.split() if k in d["urls"])
     p.append(f'</main><footer><span>Excel　 {tab}</span><span>{links}</span>{i*pages+num:02} / {pages*3:02}</footer></section>')
    def tx(x,t='p'):p.append('<'+t+'>'+tr(x)+'</'+t+'>')
    def box(x):tx(x,'aside')
    def h(x):tx(x,'h3')
    def table(head,rows):
     p.append('<table><tr>'+''.join('<th>'+tr(x)+'</th>' for x in head.split('/'))+'</tr>'+''.join('<tr>'+''.join('<td>'+str(a)+'</td>' for a in r)+'</tr>' for r in rows)+'</table>')

    def missing():
     if len(ch)<3:
      tx('Sensex omitted. A matching live BSE comparison was unavailable.|பொருந்தும் BSE தரவு இல்லாததால் சென்செக்ஸ் சேர்க்கப்படவில்லை.|താരതമ്യത്തിനുള്ള BSE ഡാറ്റ ലഭ്യമല്ലാത്തതിനാൽ സെൻസെക്സ് ഒഴിവാക്കി.','small')
    def explain():
     tx('One contract has a buyer and a seller. OI cannot identify the seller or any DII strike.|ஒவ்வோர் ஒப்பந்தத்திற்கும் வாங்குபவரும் விற்பவரும் உண்டு. OI மூலம் விற்பவர் அல்லது DII ஸ்ட்ரைக்கை அறிய முடியாது.|ഓരോ കരാറിനും വാങ്ങുന്നയാളും വിൽക്കുന്നയാളുമുണ്ട്. OI ഉപയോഗിച്ച് വിൽപ്പനക്കാരനെയോ DII സ്ട്രൈക്കിനെയോ തിരിച്ചറിയാനാവില്ല.')
    def hero():
     p.append(f'<div class="hero"><div><b>{bias}</b><small>{old} → {curr}　 •　 {nf["regime_code"].replace("_"," ")}</small></div><strong>{signed(score)} / 8</strong></div>')
    def bse():
     if d['bse']:
      table('BSE/Fut/CE/PE/Net',[bserow(g) for g in groups])
     else:
      tx('No verified same-day BSE Table 2. Participant positions are omitted.|அதே தேதியின் BSE அட்டவணை 2 உறுதி செய்யப்படாததால் பங்கேற்பாளர் விவரம் சேர்க்கப்படவில்லை.|അതേ ദിവസത്തെ BSE പട്ടിക 2 സ്ഥിരീകരിക്കാത്തതിനാൽ പങ്കാളികളുടെ നില ഒഴിവാക്കി.','small')
    def bserow(g):
     o=d['bse'][g]
     v=[(o[k+'l'],o[k+'s']) for k in ['fut_idx_','opt_idx_c','opt_idx_p']]
     return [g,*[sub(*a) for a in v],f(sum((a-b)*m for (a,b),m in zip(v,[1,1,-1])))]

    num=0
    for i,lang in enumerate(('en','ta','ml')):
     bias=nf['nf_bias_'+lang].split(' ',1)[1].split(' / ')[0]
     if guide:
      start(1,'Rebuild the score step by step|மதிப்பெண்ணைக் கணக்கிடலாம்|സ്കോർ കണക്കാക്കാം')
      hero()
      tx('Start with the two NSE files linked below. OI counts open contracts once. Each contract has a long and a short side. Net = long − short. Δ means the current value minus its previous value.|கீழுள்ள இரு NSE கோப்புகளைத் திறக்கவும். OI என்பது முடிக்காத ஒப்பந்தங்களின் எண்ணிக்கை. ஒவ்வொன்றுக்கும் Long, Short உண்டு. நிகரம் = Long − Short. Δ = இன்று − முந்தைய நாள்.|താഴെയുള്ള രണ്ട് NSE ഫയലുകൾ തുറക്കുക. OI എന്നാൽ തുറന്നിരിക്കുന്ന കരാറുകളുടെ എണ്ണം. ഓരോ കരാറിനും Long, Short ഉണ്ട്. അറ്റം = Long − Short. Δ = ഇന്ന് − മുൻ വ്യാപാരദിനം.')
      h('01　FII index futures • Positions row 8|01　FII குறியீட்டு ஃபியூச்சர்ஸ் • வரி 8|01　FII സൂചികാ ഫ്യൂച്ചേഴ്സ് • വരി 8')
      v=mov['FII'][0]
      table('Excel/Calculation/Net • Δ',[[label,f'{f(v[x])} − ({f(v[y])})',f(v[z])] for label,x,y,z in [('F8 • '+old,0,1,2),('I8 • '+new,3,4,5),('J8 • Δ Long',3,0,6),('K8 • Δ Short',4,1,7),('L8 • I8 − F8',5,2,8)]])
      tx('Check the result by subtracting the change in shorts from the change in longs. Subtracting a negative adds it back.|Long மாற்றத்திலிருந்து Short மாற்றத்தைக் கழிக்கவும். எதிர்மறையைக் கழித்தால் கூட்ட வேண்டும்.|Long മാറ്റത്തിൽ നിന്ന് Short മാറ്റം കുറയ്ക്കുക. നെഗറ്റീവ് സംഖ്യ കുറയ്ക്കുമ്പോൾ അത് കൂട്ടണം.')
      box('L8 = J8 − K8　 •　 '+sub(v[6],v[7]))
      h('02　Repeat for all four groups|02　நான்கு பிரிவுக்கும் இதே கணக்கு|02　നാലു വിഭാഗത്തിനും ഇതേ കണക്ക്')
      def nets(k):
       rows=[]
       for g in groups:
        a,b=[o[g] for o in d['oi']]
        vals=[(o[k+' Long'],o[k+' Short']) for o in [a,b]]
        rows.append([g,*[sub(*v) for v in vals],f(sum((v[0]-v[1])*m for v,m in zip(vals,[-1,1])))])
       return rows
      table('NSE/'+datecols()+'/Δ',nets('Future Index'))
      tx('FII = foreign institutions • DII = domestic institutions • Pro = broker’s own trades • Client = client accounts.|FII வெளிநாட்டு நிறுவனங்கள் • DII உள்நாட்டு நிறுவனங்கள் • Pro தரகர் சொந்தக் கணக்கு • Client வாடிக்கையாளர்கள்.|FII വിദേശ സ്ഥാപനങ്ങൾ • DII ആഭ്യന്തര സ്ഥാപനങ്ങൾ • Pro ബ്രോക്കറുടെ സ്വന്തം ഇടപാടുകൾ • Client ഉപഭോക്താക്കൾ.')
      end('Positions 8–37','oi_prev oi_curr')
      start(2,'Calls, puts and direction|கால், புட் மற்றும் திசை|കോൾ, പുട്ട്, ദിശ')
      tx('CE is a call, the right to buy. PE is a put, the right to sell. The model subtracts put changes because long puts benefit from a fall. Each row uses long − short, then new − old.|CE வாங்கும் உரிமை. PE விற்கும் உரிமை. விலை குறைந்தால் Long PE பயனடைவதால் PE மாற்றத்தைக் கழிக்கிறோம். முதலில் Long − Short, பின் இன்று − நேற்று.|CE വാങ്ങാനുള്ള അവകാശം. PE വിൽക്കാനുള്ള അവകാശം. വില താഴുമ്പോൾ Long PE നേട്ടം തരുന്നതിനാൽ PE മാറ്റം കുറയ്ക്കുന്നു. ആദ്യം Long − Short, പിന്നെ ഇന്ന് − ഇന്നലെ.')
      for typ in ['Call','Put']:
       table('Index '+typ+'/'+datecols()+'/Δ',nets('Option Index '+typ))
      h('03　Combine FII and Pro changes|03　FII, Pro மாற்றங்களைச் சேர்க்கவும்|03　FII, Pro മാറ്റങ്ങൾ കൂട്ടുക')
      def summary(inst):
       rows=[]
       for j,g in enumerate(groups):
        a,b,c=[int(nets(k)[j][-1].replace(',','').replace('−','-')) for k in ['Future '+inst,'Option '+inst+' Call','Option '+inst+' Put']]
        rows.append([g,*map(f,[a,b,c,b-c,a+b-c])])
       table(inst+'/Δ Fut/Δ CE/Δ PE/CE − PE/Fut + Opt',rows)
      summary('Index')
      box('<br>'.join(k+'　'+sub(x[1],x[2]) for k,x in d['summary'].items() if k in ('FII','Pro'))+f'<br>FII + Pro　{f(ag[0])} + ({f(ag[3])}) = {f(ag[4])}')
      tx('Only FII + Pro enter this combined figure. Keep Client separate for the opposite signal on page 7 of this language. The model counts contracts equally, ignoring option sensitivity.|இதில் FII + Pro மட்டுமே. Client மாற்றம் தனியாக எதிர்திசை மதிப்பெண்ணுக்குப் பயன்படும். ஒவ்வோர் ஒப்பந்தத்துக்கும் சம எடை.|ഇവിടെ FII + Pro മാത്രം. Client മാറ്റം വിപരീത സൂചനയ്ക്ക് വേറിട്ട് എടുക്കുക. ഓരോ കരാറിനും ഒരേ ഭാരം.')
      end('Positions 42–46','oi_prev oi_curr')
      start(3,'Stocks and cash flows|பங்குகளும் பணப்புழக்கமும்|ഓഹരികളും പണമൊഴുക്കും')
      tx('Use the same six subtractions per group in the Stock columns. The workbook shows both days for every contract type.|Stock பத்திகளிலும் அதே முறையில் கழிக்கவும். இரு நாட்களின் முழுக் கணக்கும் Excel இல் உள்ளது.|Stock കോളങ്ങളിലും അതേ രീതിയിൽ കുറയ്ക്കുക. രണ്ട് ദിവസത്തെയും കണക്കുകൾ Excel ൽ കാണാം.')
      summary('Stock')
      box('<br>'.join(f'{k}　{f(x[5])} + ({f(x[8])}) = {f(x[9])}' for k,x in d['summary'].items() if k in ('FII','Pro','FII + Pro')))
      h('04　Cash • ₹ crore|04　ரொக்கச் சந்தை • ₹ கோடி|04　ക്യാഷ് വിപണി • ₹ കോടി')
      table('Cash/Buy/Sell/Buy − Sell',cashrows())
      tx('Below ₹500 crore ignore the combined net. Award one signed point only if its size exceeds ₹1,500 crore.|₹500 கோடிக்குக் குறைந்த நிகரத் தொகையைத் தவிர்க்கவும். ₹1,500 கோடியைத் தாண்டினால் மட்டும் ஒரு புள்ளி.|₹500 കോടിയിൽ താഴെയുള്ള അറ്റത്തുക ഒഴിവാക്കുക. ₹1,500 കോടി കടന്നാൽ മാത്രം ഒരു പോയിന്റ്.')
      h('05　FII derivatives • ₹ crore|05　FII டெரிவேட்டிவ்கள் • ₹ கோடி|05　FII ഡെറിവേറ്റീവുകൾ • ₹ കോടി')
      table('FII/Buy − Sell/Δ OI',[[k,*[f'{x:.2f} − {y:.2f} = {x-y:.2f}' for x,y in [(a,b),(e,c)]]] for k,a,b,c,e in d['fii']])
      tx('Trading value measures transactions. OI value measures open positions at the close. A difference in value is not profit.|வர்த்தக மதிப்பு பரிவர்த்தனைகளைக் காட்டும். OI மதிப்பு நிலுவையை அளக்கும். மதிப்பு மாற்றம் லாபம் அல்ல.|വ്യാപാര മൂല്യം ഇടപാടുകളും OI മൂല്യം തുറന്ന കരാറുകളും കാണിക്കുന്നു. മൂല്യത്തിലെ മാറ്റം ലാഭമല്ല.')
      box(f'Cash　{d["cash"][0][2]:+,.2f} + ({d["cash"][1][2]:+,.2f}) = {cash:+,.2f} Cr')
      end('Cash 8–35 • FII 8–13','cash nsdl fii_prev fii_curr')
      start(4,'Prices, contracts and PCR|விலை, ஒப்பந்தங்கள் மற்றும் PCR|വില, കരാറുകൾ, PCR')
      tx('Change = close − prior close. Divide by prior close and multiply by 100 for the percentage.|மாற்றம் = இன்று − நேற்று. நேற்றைய விலையால் வகுத்து 100 ஆல் பெருக்கவும்.|മാറ്റം = ഇന്ന് − ഇന്നലെ. ഇന്നലത്തെ വില കൊണ്ട് ഹരിച്ച് 100 കൊണ്ട് ഗുണിക്കുക.')
      table('Spot/Close − Prior/Δ ÷ Prior × 100',[[k,f'{b:,.2f} − {a:,.2f} = {b-a:,.2f}',f'{(b-a)/a*100:.2f}%'] for k,(a,b) in [(c['name'],c['spots']) for c in d['chains']]])
      missing()
      h('06　Futures • Δ OI ÷ lot|06　ஃபியூச்சர்ஸ் • Δ OI ÷ லாட்|06　ഫ്യൂച്ചേഴ്സ് • Δ OI ÷ ലോട്ട്')
      table('Δ OI/Expiry/Units ÷ lot/Contracts',[[z['name'],e,f'{f(u)} ÷ {l}',signed(contracts(u,l))] for z in ch for e,_,_,u,l in z['futures']])
      tx('　•　'.join(z['name']+' '+signed(z['doi']) for z in ch))
      h('07　Put OI ÷ call OI|07　புட் OI ÷ கால் OI|07　പുട്ട് OI ÷ കോൾ OI')
      tx('Count TOTAL long OI once. Select IDO options where XpryDt is after TradDt. Use the earliest live expiry for each index.|TOTAL Long மட்டும் எடுக்கவும். IDO இல் XpryDt > TradDt என வடிகட்டி முதல் காலாவதியைத் தேர்ந்தெடுக்கவும்.|TOTAL Long മാത്രം എടുക്കുക. IDO ൽ XpryDt > TradDt ആയി തിരഞ്ഞെടുത്ത് ആദ്യ കാലാവധി ഉപയോഗിക്കുക.')
      def ratio(a,b):return f'{a:,} ÷ {b:,} = {a/b:.4f}'
      table('PCR/'+datecols(),[[k,*[ratio(o['TOTAL']['Option '+k+' Put Long'],o['TOTAL']['Option '+k+' Call Long']) for o in d['oi']]] for k in ['Index','Stock']])
      box(f'Δ PCR　{pcr[1]:.6f} − {pcr[0]:.6f} ≈ {pcr[1]-pcr[0]:+.5f}')
      table('Near/Expiry/Lot/Σ PE ÷ Σ CE',[[z['name'],z['expiry'],z['lot'],ratio(z['puts'],z['calls'])] for z in ch])
      end('Markets • Positions 32–37','fo_curr bse_curr gift india_indices')
      start(5,'Where might sellers be active?|விற்பனையாளர்கள் செயல்படும் சாத்திய நிலைகள்|വിൽപ്പനക്കാർ സജീവമാകാവുന്ന നിലകൾ')
      tx('Divide OpnIntrst by NewBrdLotQty. For change, subtract yesterday’s units first. Keep rising OI only. Below spot rank puts by current OI for support. Above spot rank calls for resistance.|OpnIntrst ஐ NewBrdLotQty ஆல் வகுக்கவும். மாற்றத்துக்கு முதலில் நேற்றைய அளவைக் கழிக்கவும். OI உயர்ந்தவற்றில் விலைக்குக் கீழே அதிக PE ஆதரவு, மேலே அதிக CE எதிர்ப்பு.|OpnIntrst നെ NewBrdLotQty കൊണ്ട് ഹരിക്കുക. മാറ്റത്തിന് ആദ്യം ഇന്നലത്തെ അളവ് കുറയ്ക്കുക. OI കൂടിയവയിൽ വിലയ്ക്കു താഴെയുള്ള വലിയ PE പിന്തുണയും മുകളിലെ വലിയ CE പ്രതിരോധവും സൂചിപ്പിക്കുന്നു.')
      examples=[]
      for label,side in [('support',2),('added',4),('resist',4)]:
       strike=n['levels'][label][0]
       if strike is None: continue
       row=next(t for t in n['rows'] if t[0]==strike)
       y,x=row[side],row[side-1]
       examples.append([f(strike)+(' PE' if side==2 else ' CE'),f'{y:,} ÷ {lot} = {contracts(y,lot):,}',f'({y:,} − {x:,}) ÷ {lot} = {contracts(y-x,lot):,}'])
      if examples:table('Nifty/OI/Δ OI',examples)
      h('08　Choose a search range|08　தேடல் வரம்பைத் தேர்வு செய்யவும்|08　പരിധി തിരഞ്ഞെടുക്കുക')
      box(f'{spot:,.2f} × 0.98 = {spot*.98:,.2f}　 •　 × 1.02 = {spot*1.02:,.2f}<br>{spot:,.2f} × 0.99 = {spot*.99:,.2f}')
      table('Index/Spot/PE 1%/PE 2%/CE 2%/Max pain',levels())
      explain()
      h('09　DII • NSE index shorts')
      tx('　 •　 '.join(k+'　'+sub(mov['DII'][j][4],mov['DII'][j][1]) for k,j in [('PE',2),('CE',1)]))
      tx('BSE • Net futures + net calls − net puts|BSE • நிகர Fut + CE − PE|BSE • അറ്റം Fut + CE − PE')
      bse()
      end('Markets C14 • Nifty G:N','bsepart oi_curr fo_curr')
      start(6,'Max pain, one strike at a time|மேக்ஸ் பெயின் கணக்கிடுவது எப்படி?|മാക്സ് പെയിൻ കണക്കാക്കാം')
      box('Max pain is the tested expiry price with the smallest combined payout to option holders. It ignores premiums and does not predict the closing price.|காலாவதியில் ஆப்ஷன் வாங்கியவர்களுக்கு மொத்தமாக மிகக் குறைந்த தொகை கிடைக்கும் சோதனை விலையே மேக்ஸ் பெயின். பிரீமியம் இதில் இல்லை. இது விலை கணிப்பு அல்ல.|കാലാവധിയിൽ ഓപ്ഷൻ വാങ്ങിയവർക്ക് ആകെ ഏറ്റവും കുറഞ്ഞ തുക ലഭിക്കുന്ന പരീക്ഷണ വിലയാണ് മാക്സ് പെയിൻ. പ്രീമിയം ഉൾപ്പെടില്ല. ഇത് വില പ്രവചനമല്ല.')
      tx('Let S be a possible settlement price and K the contract strike. Use raw units, which already include lot size. MAX takes the larger number.|S சோதனை விலை, K ஒப்பந்த விலை. அசல் அளவில் லாட் ஏற்கெனவே உள்ளது. MAX பெரிய எண்ணை எடுக்கும்.|S പരീക്ഷണ വില, K കരാർ വില. അസൽ യൂണിറ്റിൽ ലോട്ട് ഉൾപ്പെട്ടിട്ടുണ്ട്. MAX വലിയ സംഖ്യ എടുക്കും.')
      strike,call,put,pay,idx=n['winner']
      h(f'10　S = {strike:,}　 •　 Nifty row {idx}')
      examples=[]
      for q in [max(0,idx-13),min(idx-11,len(n['rows'])-1)]:
       k,_,pu,_,ce=n['rows'][q]
       for side,diff,qty in [('CE',strike-k,ce),('PE',k-strike,pu)]:
        examples.append([f'{side} {k:,}',f'MAX(0, {f(diff)}) = {max(0,diff):,}',f'{max(0,diff):,} × {qty:,} = {max(0,diff)*qty:,}'])
      table('K/₹ per unit/₹ × units',examples)
      tx('Repeat at every K. Add all calls and puts separately, then divide by 10,000,000 to convert rupees into crore. Repeat for every S and take the smallest total.|ஒவ்வொரு K க்கும் கணக்கிட்டு CE, PE தொகைகளைத் தனியே கூட்டவும். கோடிக்கு மாற்ற 10,000,000 ஆல் வகுக்கவும். ஒவ்வொரு S க்கும் செய்து குறைந்த மொத்தத்தை எடுக்கவும்.|ഓരോ K യിലും കണക്കാക്കി CE, PE വേറിട്ട് കൂട്ടുക. കോടിയാക്കാൻ 10,000,000 കൊണ്ട് ഹരിക്കുക. ഓരോ S നും ആവർത്തിച്ച് ഏറ്റവും ചെറിയ ആകെ തുക തിരഞ്ഞെടുക്കുക.')
      box(f'₹{call:,} + ₹{put:,} = ₹{pay:,}<br>{pay:,} ÷ 10,000,000 = {pay/1e7:,.6f} Cr')
      rows=[]
      for c in d['chains']:
       w=c['winner'][-1]
       for x,a1,b1,amt,nr in c['trials']:
        if abs(nr-w)<=1:rows.append([c['name']+' '+str(nr),f(x),f'{a1/1e7:,.3f}',f'{b1/1e7:,.3f}',f'{amt/1e7:,.3f}'+(' ✓' if nr==w else '')])

      table('Excel/S/Q • CE/R • PE/S • ₹ Cr',rows)
      tx('The minimum in column S selects the strike in B.|S பத்தியில் குறைந்த மதிப்பு உள்ள வரியின் B விலையைப் பார்க்கவும்.|S കോളത്തിൽ കുറഞ്ഞ തുകയുള്ള വരിയിലെ B നോക്കുക.')
      tx(f"Σ = {sum(len(z['rows']) for z in ch)}　 •　 Nifty　MIN(S12:S{len(n['rows'])+11})")
      end('Nifty • BankNifty • Sensex Q:S','fo_curr bse_curr')
      start(7,'From raw changes to the score|மாற்றங்களிலிருந்து மதிப்பெண் வரை|മാറ്റങ്ങളിൽ നിന്ന് സ്കോറിലേക്ക്')
      tx(nf['regime_'+lang]+f'　 •　 {d["base"]:.2f} → {weight:.2f}<br>'+tr('Monthly expiry model|மாதாந்திர காலாவதி கணிப்பு|മാസ കാലാവധി കണക്ക്')+f'　{d["monthly"]}　 •　 {days}d　 •　 Stock × {d["stockWeight"]:.2f}')
      table('Expiry T/T + 1/Thu • Sensex/Other',[['0.35','0.50','0.85','1.00']])
      h('11　Noise filters|11　தவறான சைகைகளைக் குறைத்தல்|11　അനാവശ്യ സൂചനകൾ കുറയ്ക്കൽ')
      x,y=mov['FII'][0][6:8]
      tx(f'FII　∣{f(x)}∣ + ∣{f(y)}∣ = {gross:,}　 •　 Δ = {f(x-y)}<br>Churn　'+(f'(1 − {abs(x-y):,} ÷ {gross:,}) × 100 = ' if gross else '')+f'{nf["fii_churn_pct"]:.2f}%<br>Gross　{abs(mov["TOTAL"][1][6]):,} + {abs(mov["TOTAL"][2][6]):,} = {grossopt:,}<br>Efficiency　'+(f'{abs(ag[3]):,} ÷ {grossopt:,} × 100 = ' if grossopt else '')+f'{nf["opt_eff_pct"]:.2f}%')
      tx('Gross ≥5,000 and churn ≥70% reduce FII futures to 35%. Gross options &gt;200,000 and efficiency &lt;15% cap option weight at 60%.|மொத்தம் ≥5,000 மற்றும் சுழற்சி ≥70% எனில் FII எடை 35%. ஆப்ஷன் மாற்றம் &gt;200,000 மற்றும் திறன் &lt;15% எனில் எடை அதிகபட்சம் 60%.|മൊത്തം ≥5,000, ചലനം ≥70% എങ്കിൽ FII ഭാരം 35%. ഓപ്ഷൻ മാറ്റം &gt;200,000, കാര്യക്ഷമത &lt;15% എങ്കിൽ പരമാവധി 60%.')
      box(f'Index　{f(ag[3])} × {weight:.2f} → {f(eff-ag[0])}　 + ({f(ag[0])}) = {f(eff)}<br>Client　{f(cl[0])} + ROUND({f(cl[3])} × {weight:.2f}) = {f(nf["eff_cl_swing"])}<br>FII　{f(x-y)} × {0.35 if nf["high_rollover_churn"] else 1:.2f} → {f(ft)}')
      h('12　Bhavcopy')
      tx('<br>'.join(f"{z['name']}　{z['futures'][0][2]:,.2f} − {z['futures'][0][1]:,.2f} = {z['futures'][0][2]-z['futures'][0][1]:+.2f}　→ {signed(votes[j])}" for j,z in enumerate(ch[:2]))+f'<br>Nifty PCR　{n["pcr"]:.4f} → {signed(votes[2])}　 (≤0.75 → −1, ≥1 → +1)　 Σ = {signed(sum(votes))}')
      tx('Follow the sign above each threshold. Reverse Client. Use the larger index band once.|வரம்பைத் தாண்டினால் அதே குறி. Client மட்டும் எதிர்க்குறி. Index இல் பெரிய வரம்பு மட்டும்.|പരിധി കടന്നാൽ അതേ ചിഹ്നം. Client മാത്രം വിപരീതം. Index ൽ വലിയ പരിധി മാത്രം.')
      points()
      total()
      end('Score C8:C50','oi_prev oi_curr fo_curr')
     else:
         start(1,'Before the open|சந்தை திறக்கும் முன்|വിപണി തുറക്കും മുൻപ്')
         hero()
         tx('　 •　 '.join(f'{z["name"]} {z["change"]:+.2f}%' for z in ch))
         tx('FII and broker positions after the expiry adjustment|காலாவதி சரிசெய்த பின் FII மற்றும் தரகர் நிலை மாற்றம்|കാലാവധി ക്രമീകരിച്ച ശേഷം FII, ബ്രോക്കർ നിലകളുടെ മാറ്റം')
         box(f'FII + Pro　{signed(ag[4])} → {signed(eff)}　 •　 PCR　{pcr[0]:.3f} → {pcr[1]:.3f}<br>FII {d["cash"][0][2]:+,.2f}　 DII {d["cash"][1][2]:+,.2f}　 Σ ₹{cash:+,.2f} Cr')
         tx('A negative shift can reflect a hedge against a fall. A positive shift can reflect more upside exposure. Both can change at the open.|எதிர்மறை மாற்றம் சரிவிலிருந்து பாதுகாப்பைக் குறிக்கலாம். நேர்மறை மாற்றம் ஏற்றத்திற்கான நிலையாக இருக்கலாம். திறப்பில் மாறலாம்.|നെഗറ്റീവ് മാറ്റം ഇടിവിൽ നിന്നുള്ള സംരക്ഷണമാകാം. പോസിറ്റീവ് മാറ്റം ഉയർച്ച പ്രതീക്ഷിക്കുന്ന നിലയാകാം. തുറക്കുമ്പോൾ മാറാം.')
         h('Levels to compare with live prices|நேரடி விலையுடன் ஒப்பிடுங்கள்|തത്സമയ വിലയുമായി താരതമ്യം ചെയ്യുക')
         table('Index/Close/Support 1%|ஆதரவு 1%|പിന്തുണ 1%/Support 2%|ஆதரவு 2%|പിന്തുണ 2%/Resistance|எதிர்ப்பு|പ്രതിരോധം/Max pain',levels())
         missing()
         tx('Support may slow a fall. Resistance may slow a rise. The two ranges screen growing positions below and above the close. A dash means no qualifying level.|சரிவைத் தணிக்கக்கூடிய இடம் ஆதரவு. ஏற்றத்தைத் தடுக்கக்கூடிய இடம் எதிர்ப்பு. முடிவு விலையின் கீழும் மேலும் அதிகரித்த நிலைகளைப் பார்க்கிறோம். கோடு எனில் தகுந்த நிலை இல்லை.|ഇടിവ് മന്ദമാകാവുന്നിടം പിന്തുണ. ഉയർച്ച തടയാവുന്നിടം പ്രതിരോധം. ക്ലോസിന് താഴെയും മുകളിലും കൂടിയ നിലകളാണ് പരിഗണിക്കുന്നത്. വര എന്നാൽ യോഗ്യമായ നിലയില്ല.')
         h('Nifty scenarios|நிஃப்டி சாத்தியங்கள்|നിഫ്റ്റി സാഹചര്യങ്ങൾ')
         lv=n['levels']
         if lv['near'][0] and lv['support'][0]:
          tx(f"<b>{f(lv['near'][0])}</b>　"+tr('If price breaks below and fails to recover, watch the wider support.|உடைந்த பின் மீளவில்லை எனில் அடுத்த ஆதரவைக் கவனிக்கவும்.|താഴേക്ക് കടന്ന് തിരികെ എത്തുന്നില്ലെങ്കിൽ അടുത്ത പിന്തുണ ശ്രദ്ധിക്കുക.')+f"　{f(lv['support'][0])}")
         if lv['added'][0]:
          tx(f"<b>{f(lv['added'][0])}</b>　"+tr('Largest nearby increase in calls|அருகில் அதிகம் கூடிய கால்|സമീപത്ത് ഏറ്റവുമധികം കോൾ വർധന')+f"　{signed(lv['added'][2])} CE")
         if lv['resist'][0]:
          tx(f"<b>{f(lv['resist'][0])}</b>　"+tr('A sustained move above this level with stronger banks weakens the bearish case.|இதற்கு மேல் விலை நிலைத்து வங்கிகளும் உயர்ந்தால் இறக்கச் சாய்வு குறையும்.|വില ഇതിനു മുകളിൽ നിലനിന്ന് ബാങ്കുകളും ഉയർന്നാൽ ഇടിവിനുള്ള സാധ്യത കുറയും.'))
         box('Check live OI, price and your loss limit. The score measures positions, not the probability of a move.|நேரடி OI, விலை, இழப்பு வரம்பைச் சரிபார்க்கவும். மதிப்பெண் சந்தை நிலைகளை மட்டுமே அளக்கும்.|തത്സമയ OI, വില, നഷ്ടപരിധി പരിശോധിക്കുക. സ്കോർ നിലകളെ മാത്രം അളക്കുന്നു.')
         end('Summary B8:H18','oi_curr fo_curr bse_curr cash')
         start(2,'Who changed their positions?|யார் நிலைகளை மாற்றினர்?|ആരുടെ നിലകളാണ് മാറിയത്?')
         h('Index futures • contracts|குறியீட்டு ஃபியூச்சர்ஸ் • ஒப்பந்தங்கள்|സൂചികാ ഫ്യൂച്ചേഴ്സ് • കരാറുകൾ')
         tx('Net equals long minus short. A negative net means more short contracts. Change compares the latest net with the prior session.|நிகரம் = Long − Short. எதிர்மறை எனில் Short அதிகம். முந்தைய நிகரத்திலிருந்து மாற்றம் கணக்கிடப்படுகிறது.|അറ്റം = Long − Short. നെഗറ്റീവ് എന്നാൽ Short കൂടുതൽ. കഴിഞ്ഞ ദിവസത്തെ അറ്റവുമായി താരതമ്യം ചെയ്യുക.')
         table('NSE/Long/Short/'+old+' net/'+new+' net/Δ',[[k,*map(f,[x[3],x[4],x[2],x[5],x[8]])] for k in groups for x in [mov[k][0]]])
         v=mov['FII'][0]
         box(f'FII　Δ Long {signed(v[6])}　 •　 Δ Short {signed(v[7])}　 →　 Δ Net {signed(v[8])}')
         h('Index calls and puts|குறியீட்டு கால், புட்|സൂചികാ കോൾ, പുട്ട്')
         table('Group/Δ Fut/Δ CE/Δ PE/CE − PE/Index',group_rows('Index'))
         tx('A call gives the right to buy. A put gives the right to sell. Subtract the change in net puts from net call change, then add futures.|கால் வாங்கும் உரிமை. புட் விற்கும் உரிமை. நிகர கால் மாற்றத்திலிருந்து புட் மாற்றத்தைக் கழித்து ஃபியூச்சர்ஸ் சேர்க்கவும்.|കോൾ വാങ്ങാനുള്ള അവകാശം. പുട്ട് വിൽക്കാനുള്ള അവകാശം. കോൾ മാറ്റത്തിൽ നിന്ന് പുട്ട് മാറ്റം കുറച്ച് ഫ്യൂച്ചേഴ്സ് കൂട്ടുക.')
         h('Provisional cash • ₹ crore|ரொக்கச் சந்தை • ₹ கோடி|ക്യാഷ് വിപണി • ₹ കോടി')
         table('Group/Buy/Sell/Net',cashrows())
         tx('FII = foreign institutions • DII = domestic institutions • Pro = brokers’ own trades • Client = customer accounts.|FII வெளிநாட்டு நிறுவனங்கள் • DII உள்நாட்டு நிறுவனங்கள் • Pro தரகரின் சொந்தக் கணக்கு • Client வாடிக்கையாளர்.|FII വിദേശ സ്ഥാപനങ്ങൾ • DII ആഭ്യന്തര സ്ഥാപനങ്ങൾ • Pro ബ്രോക്കറുടെ സ്വന്തം ഇടപാടുകൾ • Client ഉപഭോക്താക്കൾ.')
         if not d['reconciled']:
          tx('Reported totals differ from some component sums. See Checks in Excel.|சில கூட்டுத்தொகைகள் மாறுகின்றன. Excel Checks பார்க்கவும்.|ചില ആകെ തുകകൾ വ്യത്യസ്തമാണ്. Excel Checks കാണുക.','small')
         end('Positions • Cash','oi_prev oi_curr cash')
         start(3,'How the score was calculated|மதிப்பெண் கணக்கிட்ட விதம்|സ്കോർ എങ്ങനെ കണക്കാക്കി')
         hero()
         tx('Use absolute size for the threshold. Keep the sign for points. Reverse the client sign. The index can add two points.|வரம்புக்கு குறியற்ற மதிப்பைப் பார்க்கவும். புள்ளிக்கு அதே குறி. Client மட்டும் எதிர்க்குறி. குறியீட்டிற்கு இரண்டு புள்ளிகள் வரை.|പരിധിക്ക് കേവല മൂല്യം നോക്കുക. പോയിന്റിന് അതേ ചിഹ്നം. Client മാത്രം വിപരീതം. സൂചികയ്ക്ക് രണ്ടു പോയിന്റ് വരെ.')
         points()
         total()
         h(nf['regime_'+lang])
         box(f'{f(ag[0])} + ROUND({f(ag[3])} × {weight:.2f}) = {f(eff)}')
         table('Filter/Value/Rule/Weight',[
          ['FII churn',f'{nf["fii_churn_pct"]:.2f}%','≥70% • ≥5,000','0.35' if nf['high_rollover_churn'] else '1.00'],
          ['Options',f'{nf["opt_eff_pct"]:.2f}%','&lt;15% • &gt;200,000',f'{weight:.2f}'],
          ['Rollover',str(days)+' d','1–7 d',d['monthly']],
          ['Thin cash',f'{cash:+,.2f}','∣Net∣ &lt; 500',signed(pts['cash'])+' pt']])
         tx('Churn measures how much buying and selling offset. Low efficiency means large option changes produced a small directional shift. Cash below ₹500 crore earns zero.|சுழற்சி என்பது நிலை மாற்றங்கள் ஒன்றையொன்று ஈடுசெய்யும் அளவு. குறைந்த திறன் என்பது அதிக ஒப்பந்த மாற்றத்திலும் சிறிய திசை மாற்றம். ₹500 கோடிக்குக் கீழ் புள்ளி இல்லை.|മാറ്റങ്ങൾ എത്രത്തോളം പരസ്പരം നികത്തുന്നു എന്നതാണ് ചലനം. കുറഞ്ഞ കാര്യക്ഷമത എന്നാൽ വലിയ മാറ്റത്തിലും ചെറിയ ദിശാമാറ്റം. ₹500 കോടിക്ക് താഴെ പോയിന്റില്ല.')
         tx('Nifty Fut　'+signed(votes[0])+'　 Bank Fut　'+signed(votes[1])+'　 PCR　'+signed(votes[2])+'　 →　 Σ '+signed(sum(votes))+'　 →　 '+signed(pts['bhav'])+' pt')
         end('Score C8:C50','oi_prev oi_curr fo_curr')
         start(4,'Markets and institutional flows|சந்தைகளும் நிறுவனப் பரிவர்த்தனைகளும்|വിപണിയും സ്ഥാപനങ്ങളുടെ ഇടപാടുകളും')
         table('Index/Close/Day %/Expiry/PCR/Max pain',[[z['name'],f"{z['spots'][1]:,.2f}",f"{z['change']:+.2f}%",z['expiry'],f"{z['pcr']:.4f}",f(z['winner'][0])] for z in ch])
         missing()
         table('Futures/Close/Price Δ/OI Δ/Signal',[[z['name'],f"{z['futures'][0][2]:,.2f}",f"{z['futures'][0][2]-z['futures'][0][1]:+.2f}",signed(z['doi']),z['flow']] for z in ch])
         tx('Price change uses the nearest futures contract. OI change adds all futures expiries. Near PCR divides open puts by open calls.|விலை மாற்றம் அருகிலுள்ள ஃபியூச்சர்ஸிலிருந்து. OI மாற்றம் அனைத்து காலாவதிகளின் மொத்தம். PCR = புட் OI ÷ கால் OI.|വിലമാറ്റം അടുത്ത ഫ്യൂച്ചേഴ്സിൽ നിന്ന്. എല്ലാ കാലാവധികളുടെയും OI മാറ്റം കൂട്ടുന്നു. PCR = പുട്ട് OI ÷ കോൾ OI.')
         h('Stock derivatives • contracts|பங்கு ஒப்பந்தங்கள்|ഓഹരി കരാറുകൾ')
         table('Group/Δ Fut/Δ CE/Δ PE/CE − PE/Stock',group_rows('Stock'))
         h('FII activity • ₹ crore|FII வர்த்தகம் • ₹ கோடி|FII ഇടപാടുകൾ • ₹ കോടി')
         table('NSE/Buy/Sell/Net/OI value/Δ OI',[[k,*[f'{v:,.2f}' for v in [buy,sell,buy-sell,now,now-prior]]] for k,buy,sell,prior,now in d['fii']])
         tx('Option trading values use strike times quantity. Do not read turnover as premiums or profits.|ஆப்ஷன் வர்த்தக மதிப்பு = ஸ்ட்ரைக் × அளவு. இது பிரீமியம் அல்லது லாபம் அல்ல.|ഓപ്ഷൻ വ്യാപാര മൂല്യം = സ്ട്രൈക്ക് × അളവ്. ഇത് പ്രീമിയമോ ലാഭമോ അല്ല.')
         end('Markets • FII','fo_prev fo_curr bse_curr fii_prev fii_curr')
         start(5,'Reading the option chain|ஆப்ஷன் நிலைகளைப் புரிந்துகொள்வது|ഓപ്ഷൻ നിലകൾ വായിക്കാം')
         tx('Compare the same expiry across both dates. First check where all open contracts concentrate, then look for growing positions close to the index.|இரு நாட்களிலும் ஒரே காலாவதியை ஒப்பிடவும். மொத்த OI அதிகமுள்ள இடத்தையும் விலைக்கு அருகில் வளர்ந்த நிலையையும் தனித்தனியே பார்க்கவும்.|രണ്ടു ദിവസവും ഒരേ കാലാവധി താരതമ്യം ചെയ്യുക. ആകെ OI കൂടുതലുള്ളിടവും സമീപത്ത് കൂടുന്ന നിലകളും വേർതിരിച്ചു നോക്കുക.')
         table('Index/Top PE/OI/Top CE/OI',[[z['name'],f(z['top'][0]),f(contracts(max(row[2] for row in z['rows']),z['lot'])),f(z['top'][1]),f(contracts(max(row[4] for row in z['rows']),z['lot']))] for z in ch])
         h('Rising OI within 2%|2% வரம்பில் உயரும் OI|2% പരിധിയിലെ OI വർധന')
         table('Index/Side/Strike/OI/Δ OI',[[z['name'],typ,*map(f,z['levels'][key])] for z in ch for typ,key in [('PE','support'),('CE','resist'),('Δ CE','added')]])
         tx('PE ranks put OI below spot. CE ranks call OI above it. Δ CE ranks fresh call increases. A dash means there was no comparable level.|PE விலைக்குக் கீழே உள்ள புட் OI. CE மேலே உள்ள கால் OI. Δ CE அதிக கால் உயர்வு. கோடு எனில் ஒப்பீடு இல்லை.|PE വിലയ്ക്ക് താഴെയുള്ള പുട്ട് OI. CE മുകളിലെ കോൾ OI. Δ CE ഏറ്റവും വലിയ കോൾ വർധന. വര എന്നാൽ താരതമ്യം ലഭ്യമല്ല.')
         box(tr('Max pain minimizes total option payout at expiry. It is not a price forecast.|காலாவதியில் மிகக் குறைந்த மொத்தத் தொகை தருவது மேக்ஸ் பெயின். இது விலைக் கணிப்பு அல்ல.|കാലാവധിയിൽ ആകെ നൽകേണ്ട തുക ഏറ്റവും കുറഞ്ഞ നിലയാണ് മാക്സ് പെയിൻ. ഇത് വില പ്രവചനമല്ല.')+f"<br>Nifty　{f(n['winner'][0])}　 •　 ₹{n['winner'][3]/1e7:,.3f} Cr")
         h('DII • NSE index shorts')
         tx('PE　'+sub(mov['DII'][2][4],mov['DII'][2][1])+'　 •　 CE　'+sub(mov['DII'][1][4],mov['DII'][1][1]))
         explain()
         bse()
         end('Nifty • BankNifty • Sensex • BSE','fo_curr bse_curr bsepart')
    p.append('''<script>
    for (const page of document.querySelectorAll('section')) {
      let scale = 1;
      const bottom = () => page.querySelector('footer').getBoundingClientRect().bottom;
      const fits = () => bottom() <= page.getBoundingClientRect().bottom-30 && page.scrollWidth <= page.clientWidth+1 && [...page.querySelectorAll('table')].every(t=>t.offsetWidth<=page.querySelector('main').clientWidth+1);
      while (!fits() && scale > .72) {
        scale -= .01;
        page.style.setProperty('--s',scale);
      }
      if (!fits()) page.style.height='340mm';
    }
    </script>''')
    return ''.join(p)
