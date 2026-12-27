// Shared workbook specification. The hosted exporter uses built-in Node and Python only.
import fs from 'node:fs'
const inp=JSON.parse(fs.readFileSync(process.argv[2],'utf8')), urls=inp.urls
const [prior,current]=inp.dates
const names=['Summary','Score','Positions','Cash','Markets','Nifty','BankNifty','Sensex','BSE','FII','Checks']
const ws=Object.fromEntries(names.map(name=>[name,{name,cells:{},heights:{}}]))
const num='#,##0;(#,##0);0',real='#,##0.00;(#,##0.00);0.00',ratio='0.0000;(0.0000);0.0000',pct='0.00%;(0.00%);0.00%'
const tab=names.slice(5,5+inp.chains.length),groups=['FII','DII','Pro','Client'],col=i=>String.fromCharCode(65+i)
const cell=(s,k)=>s.cells[k]??={}
function range(s,ref,fn){
 const [start,end=start]=ref.split(':')
 for(let j=start.charCodeAt(0);j<=end.charCodeAt(0);j++)
   for(let i=Number(start.slice(1));i<=Number(end.slice(1));i++)fn(cell(s,String.fromCharCode(j)+i))
}
const put=(s,ref,value)=>{cell(s,ref).value=value}
const vrow=(s,n,values,c=1)=>values.forEach((v,j)=>{if(v!=null)put(s,col(c+j)+n,v)})
const fmt=(s,r,format)=>range(s,r,x=>x.format=format)
const input=(s,r,format=num)=>range(s,r,x=>Object.assign(x,{format,style:'input'}))
const val=(s,r,v,f)=>{put(s,r,v);input(s,r,f)}
const form=(s,r,formula,format=num)=>Object.assign(cell(s,r),{formula,format,style:formula.includes('!')?'ref':'formula'})
const head=(s,n,v)=>{vrow(s,n,v);range(s,'B'+n+':'+col(v.length)+n,x=>x.style='head');s.heights[n]=34}
const rowstyle=(s,n,end,style)=>range(s,'B'+n+':'+end+n,x=>x.style=style)
const sumstyle=(s,n,end)=>{rowstyle(s,n,end,'sum');s.heights[n]=23}
const sub=(s,n,v,end)=>{put(s,'B'+n,v);rowstyle(s,n,end,'sub');s.heights[n]=25}
const note=(s,n,v)=>{put(s,'B'+n,v);cell(s,'B'+n).style='note';s.heights[n]=22}
const link=(s,ref,url,label)=>{if(!/^https:\/\/[a-z.]+\//.test(url)||url.includes('"'))throw Error('Invalid source');form(s,ref,'HYPERLINK("'+url+'","'+label+'")',null);cell(s,ref).style='link'}
function init(s,title,widths,rows,freeze=0){
 Object.assign(s,{widths:[3,...widths],freeze,rows})
 put(s,'B2',title);rowstyle(s,2,col(widths.length),'title');s.heights[2]=31
 put(s,'B3',s.name+'    /    '+prior+'   →   '+current);cell(s,'B3').style='note'
}
const date=d=>Date.parse(d+'T00:00:00Z')/86400000+25569

const fields=['Future Index','Option Index Call','Option Index Put','Future Stock','Option Stock Call','Option Stock Put']
let s=ws.Positions
init(s,'Participant positions on two trading dates',[17,21,15,15,15,15,15,15,15,15,15],55,7)
sub(s,5,'1   Subtract shorts from longs in each period. Changes use current less prior, in contracts.','L')
head(s,7,['Group','Instrument','Prior Long','Prior Short','Prior Net','Latest Long','Latest Short','Latest Net','Δ Long','Δ Short','Δ Net'])
;[...groups,'TOTAL'].forEach((k,g)=>fields.forEach((l,j)=>{
 let r=8+6*g+j;let [a,b]=inp.oi.map(z=>z[k])
 vrow(s,r,[k,['Index futures','Index calls','Index puts','Stock futures','Stock calls','Stock puts'][j]])
 for(let [c,src] of [[3,a],[6,b]]){vrow(s,r,[src[l+' Long'],src[l+' Short']],c);input(s,col(c)+r+':'+col(c+1)+r)}
 for(let [c,left,right] of [['F','D','E'],['I','G','H'],['J','G','D'],['K','H','E'],['L','I','F']])
 form(s,c+r,'IF(COUNT('+left+r+','+right+r+')=2,'+left+r+'-'+right+r+',"n.a.")')

}))
sub(s,39,'2   Subtract the change in net puts from the change in net calls, then add the futures change.','L')
head(s,41,['Participant','Index futures','Calls','Puts','Options','Index F&O','Stock futures','Calls','Puts','Options','Stock F&O'])
for(let i=0;i<4;i++){
 let r=i+42,b=8+i*6;put(s,'B'+r,groups[i])
 for(let [j,k] of [2,3,4,7,8,9].entries()) form(s,col(k)+r,'L'+(b+j))
 for(let [c,x,y,op] of [['F','D','E','-'],['G','C','F','+'],['K','I','J','-'],['L','H','K','+']])form(s,c+r,'IF(COUNT('+x+r+','+y+r+')=2,'+x+r+op+y+r+',"n.a.")')
}
put(s,'B46','FII + Pro');for(let i=2;i<=11;i++){let k=col(i);form(s,k+'46','IF(COUNT('+k+'42,'+k+'44)=2,'+k+'42+'+k+'44,"n.a.")')}
sumstyle(s,46,'L');note(s,48,'TOTAL uses exchange totals. Enter both sides of a position, including zero. The Checks sheet shows small published differences.')
link(s,'B50',urls.oi_prev,'NSE participant OI, prior');link(s,'G50',urls.oi_curr,'NSE participant OI, latest')
s=ws.Cash
init(s,'Provisional institutional cash activity',[27,19,19,19,19,20],40)
sub(s,5,'1   Provisional share trading on latest in ₹ crore','G')
head(s,7,['Investor','Gross buy','Gross sell','Net','Reported net','Difference'])
inp.cash.forEach((pair,i)=>{let r=i+8;vrow(s,r,[groups[i],...pair.slice(0,2)]);input(s,'C'+r+':D'+r,real);val(s,'F'+r,pair[2],real)
 form(s,'E'+r,'IF(AND(COUNT(C'+r+':D'+r+')=2,MIN(C'+r+':D'+r+')>=0),ROUND(C'+r+'-D'+r+',2),"n.a.")',real)
 form(s,'G'+r,'IF(COUNT(E'+r+':F'+r+')=2,ROUND(E'+r+'-F'+r+',2),"n.a.")',real)})
put(s,'B10','Combined');for(let c of ['C','D','E','F','G'])form(s,c+'10','IF(COUNT('+c+'8:'+c+'9)=2,ROUND(SUM('+c+'8:'+c+'9),2),"n.a.")',real)
sumstyle(s,10,'G');link(s,'B11',urls.cash,'NSE combined cash activity');note(s,12,'Only E10 feeds the score. The live source can display a later session.')
sub(s,14,'2   Separate monthly context','G')
head(s,16,['Report date','Gross buy','Gross sell','Buy less sell','Published net','Difference'])
note(s,17,'Monthly NSDL data is separate from the provisional daily cash input and is not supplied by this feed.')
s=ws.FII
init(s,'Foreign institutions on NSE in ₹ crore',[29,17,17,17,17,17,17],25)
sub(s,5,'NSE FII derivatives statistics for the latest session','H')
head(s,7,['Instrument','Latest Buy','Latest Sell','Latest Net','Prior OI value','Latest OI value','OI change'])
inp.fii.forEach(([k,buy,sell,prior,curr],i)=>{let r=i+8;vrow(s,r,[k,buy,sell]);input(s,'C'+r+':D'+r,real);vrow(s,r,[prior,curr],5);input(s,'F'+r+':G'+r,real)
form(s,'E'+r,'IF(COUNT(C'+r+':D'+r+')=2,ROUND(C'+r+'-D'+r+',2),"n.a.")',real)
form(s,'H'+r,'IF(COUNT(F'+r+':G'+r+')=2,ROUND(G'+r+'-F'+r+',2),"n.a.")',real)})
note(s,15,'The exchange uses strike × quantity for traded options. It uses underlying close × quantity for option OI.')
note(s,16,'Net traded value and the change in outstanding value measure different things. Neither shows investor profit.')
link(s,'B18',urls.fii_prev,'FII statistics, prior');link(s,'F18',urls.fii_curr,'FII statistics, latest')
s=ws.BSE
init(s,'BSE index positions on latest session',[18,15,15,15,15,15,15,15,15,15,18],22)
if (inp.bse.FII) {
sub(s,5,'BSE Table 2 covers all index contracts. The previous table was unavailable.','L')
head(s,7,['Group','Fut long','Fut short','Net fut','Call long','Call short','Net calls','Put long','Put short','Net puts','Combined'])
;[...groups,'TOTAL'].forEach((k,i)=>{let obj=inp.bse[k],r=8+i;put(s,'B'+r,k)
for(let [a,b,c,long,short] of [['C','D','E','fut_idx_l','fut_idx_s'],['F','G','H','opt_idx_cl','opt_idx_cs'],['I','J','K','opt_idx_pl','opt_idx_ps']]){
 val(s,a+r,obj[long]);val(s,b+r,obj[short]);form(s,c+r,'IF(COUNT('+a+r+':'+b+r+')=2,'+a+r+'-'+b+r+',"n.a.")')}
 form(s,'L'+r,'IF(COUNT(E'+r+',H'+r+',K'+r+')=3,E'+r+'+H'+r+'-K'+r+',"n.a.")')
})
sumstyle(s,12,'L');note(s,14,'Combined = net futures + net calls − net puts. Source blanks follow the verified disclosure.')
} else note(s,7,'No date-matched disclosure supplied. No participant positions have been assumed.')
link(s,'B16',urls.bsepart,'BSE market disclosures, Table 2')
// Each tab holds all listed strikes, in ascending order, for one expiry.
if(tab.length<3) {
 init(ws.Sensex,'Sensex • no verified comparison',[30,24,24,24,24],10)
 note(ws.Sensex,5,'No matching BSE option chain was available for this session.')
}
let nr=[]
for (let [index,z] of inp.chains.entries()){
 s=ws[tab[index]]
 let last=z.rows.length+11;nr.push(last)
 init(s,z.name+' option chain for '+z.expiry,[16,17,17,17,17,15,15,15,15,15,15,15,15,22,22,19,19,19],last+6,11)
 let src=index===2?'bse':'fo'
 link(s,'B5',urls[src+'_prev'],'prior file');link(s,'D5',urls[src+'_curr'],'latest file');note(s,6,'Keep strikes in ascending order. Columns C to F hold units and G to J hold contracts. Zero means no open quantity for that side.')
 vrow(s,7,['Lot size',z.lot,'Close']);input(s,'C7');form(s,'E7','Markets!D'+(8+index),real)
 put(s,'F7','Wide band');form(s,'G7','Markets!$C$14',pct);put(s,'H7','Near band');form(s,'I7','Markets!$E$14',pct)
 put(s,'J7','Units valid');form(s,'K7','AND(COUNT(B12:F'+last+')='+(5*z.rows.length)+',MIN(C12:F'+last+')>=0,C7>0,E7>0,COUNT(C7,E7,G7,I7)=4,G7>=I7,I7>0)',null)
 put(s,'L7','₹ per crore');form(s,'M7','Markets!$G$14')
 sub(s,8,'Each row tests its own strike as the final settlement price. The lowest value in S gives max pain.','S')
 note(s,10,'K to N retain only growing positions on the correct side of spot. O and P multiply raw units by the strike. Q to S show payouts in ₹ crore.')
 head(s,11,['Strike','Prior Put units','Latest Put units','Prior Call units','Latest Call units','Put OI','Call OI','Put change','Call change','Put in band','Call in band','Near put','Call increase in band','Strike × put units','Strike × call units','Calls paid','Puts paid','Total payout'])
 z.rows.forEach((row,j)=>vrow(s,j+12,row));input(s,'B12:F'+last)
 let matrix=z.rows.map((row,j)=>{
   let r=12+j
   return ['ROUND(D'+r+'/$C$7,0)','ROUND(F'+r+'/$C$7,0)','ROUND((D'+r+'-C'+r+')/$C$7,0)','ROUND((F'+r+'-E'+r+')/$C$7,0)',
    'IF(AND(B'+r+'<$E$7,B'+r+'>=$E$7*(1-$G$7),I'+r+'>0),G'+r+',0)',
    'IF(AND(B'+r+'>$E$7,B'+r+'<=$E$7*(1+$G$7),J'+r+'>0),H'+r+',0)',
    'IF(AND(K'+r+'>0,B'+r+'>=$E$7*(1-$I$7)),G'+r+',0)',
    'IF(L'+r+'>0,J'+r+',0)','B'+r+'*D'+r,'B'+r+'*F'+r,
    '(B'+r+'*SUM(F$12:F'+r+')-SUM(P$12:P'+r+'))/$M$7',
    '(SUM(O'+r+':O$'+last+')-B'+r+'*SUM(D'+r+':D$'+last+'))/$M$7',
    'Q'+r+'+R'+r].map(x=>'=IF($K$7,'+x+',"n.a.")')
 })
 matrix.forEach((row,i)=>row.forEach((formula,j)=>form(s,col(j+6)+(i+12),formula.slice(1),j>=10?'#,##0.0000':num)))
 range(s,'S12:S'+last,x=>x.style='sum')
 if(!z.comparable){
    note(s,6,'The prior session had no comparable expiry. Changes and nearby levels are unavailable.')
    for(let r=12;r<=last;r++) for(let k of ['C','E','I','J','K','L','M','N']) s.cells[k+r]={value:'n.a.'}
    form(s,'K7','AND(COUNT(B12:B'+last+',D12:D'+last+',F12:F'+last+')='+(3*z.rows.length)+',C7>0)',null)
 }
 note(s,last+2,'Lower strikes pay calls. Higher strikes pay puts. Strike × units gives the amount needed for the weighted sums.')
}
s=ws.Markets
init(s,'Index prices, futures and live options',[25,16,16,16,16,16,16,16,16,16,16],57)
sub(s,53,'Session context • missing values do not affect the score','L')
head(s,54,['Index','Value','Change %','Time IST','Expiry','Source'])
for(const [n,title,q,url] of [[55,'India VIX',inp.vix,urls.india_indices],[56,'GIFT Nifty',inp.gift,urls.gift]]){
 put(s,'B'+n,title)
 if(q){
  val(s,'C'+n,q.price,real);val(s,'D'+n,q.change_pct/100,pct)
  put(s,'E'+n,q.timestamp?.slice(11,16)??'Close')
  if(q.expiry)put(s,'F'+n,q.expiry)
 }else put(s,'C'+n,'Unavailable')
 link(s,'G'+n,url,'NSE')
}
vrow(s,57,['Next session',inp.next_session]);link(s,'G57',urls.holidays,'Calendar')
sub(s,5,'1   Index closes and percentage changes','H')
head(s,7,['Index','prior','latest','Point change','Return','Published %','Live expiry'])
inp.chains.forEach((z,i)=>{let r=i+8;vrow(s,r,[tab[i],...z.spots]);input(s,'C'+r+':D'+r,real);val(s,'H'+r,date(z.expiry),'dd mmm yy')})
if(tab.length<3)put(s,'B10','Sensex unavailable')
for(let r=8;r<8+tab.length;r++){
 form(s,'E'+r,'IF(COUNT(C'+r+':D'+r+')=2,D'+r+'-C'+r+',"n.a.")',real)
 form(s,'F'+r,'IF(AND(COUNT(E'+r+')=1,C'+r+'>0),E'+r+'/C'+r+',"n.a.")',pct)
}
note(s,12,'A missing data source is excluded. PCR and max pain use the earliest expiry strictly after the trading session.')
vrow(s,14,['Main distance',0.02,'Near distance',0.01,'₹ per crore',10000000]);input(s,'C14',pct);input(s,'E14',pct);input(s,'G14')
sub(s,16,'2   Nearest expiry after latest. Compare the same expiry on prior.','L')
head(s,18,['Index','Put OI','Call OI','Near PCR','Top put','Top call','Near support','Support','Resistance','Largest call addition','Max pain','Lowest ₹ cr'])
tab.forEach((t,i)=>{
 let r=i+19,last=nr[i];put(s,'B'+r,t)
 let rng=k=>t+'!'+k+'12:'+k+last
 for(let [dst,src] of [['C','G'],['D','H']])form(s,dst+r,'IF('+t+'!K7,SUM('+rng(src)+'),"n.a.")')
 form(s,'E'+r,'IF(AND(COUNT(C'+r+':D'+r+')=2,D'+r+'>0),C'+r+'/D'+r+',"n.a.")',ratio)
 for(let [dst,src] of [['F','G'],['G','H'],['H','M'],['I','K'],['J','L'],['K','N']]){
 let mx='MAX('+rng(src)+')'
 form(s,dst+r,'IF(AND('+t+'!K7,'+mx+'>0),INDEX('+rng('B')+',MATCH('+mx+','+rng(src)+',0)),"n.a.")')
 }
 form(s,'L'+r,'IF('+t+'!K7,INDEX('+rng('B')+',MATCH(MIN('+rng('S')+'),'+rng('S')+',0)),"n.a.")')
})
head(s,23,['Index','Min payout ₹ cr','Support OI','Added puts','Resistance OI','Added calls','Most calls added','Call strike','All puts at peak','All calls at peak'])
tab.forEach((t,i)=>{
 let r=i+24,last=nr[i],ref=r-5;put(s,'B'+r,t)
 const rng=k=>t+'!'+k+'12:'+k+last
 form(s,'C'+r,'IF('+t+'!K7,MIN('+rng('S')+'),"n.a.")',real)
 for(let [dest,src,key]of [['D','G','I'],['E','I','I'],['F','H','J'],['G','J','J'],['H','J','K'],['J','G','F'],['K','H','G']])form(s,dest+r,'IF(COUNT('+key+ref+')=1,INDEX('+rng(src)+',MATCH('+key+ref+','+rng('B')+',0)),"n.a.")')
 form(s,'I'+r,'K'+ref)
})
note(s,27,'Top put and call use every strike. Support and resistance require rising OI. Call strike in column I identifies the largest increase inside the main band.')
sub(s,29,'3   Price change uses the front future. Add OI changes across all futures expiries.','H')
head(s,31,['Underlying','Expiry','Prior close','Close','Price change','OI Δ units','Lot size','OI Δ lots'])
const futRows=[]
for(let [i,z] of inp.chains.entries()) {
 if(z.futures.length>3)throw Error('Check futures layout')
 let ix=32+i*3
 futRows.push([ix,ix+z.futures.length-1])
 for(let [dt,p,c,qty,lot] of z.futures){
 let r=ix++;vrow(s,r,[tab[i],date(dt),p,c,null,qty,lot])
 input(s,'C'+r,'dd mmm yy');input(s,'D'+r+':E'+r,real);input(s,'G'+r+':H'+r)
 form(s,'F'+r,'IF(COUNT(D'+r+':E'+r+')=2,ROUND(E'+r+'-D'+r+',2),"n.a.")',real)
 form(s,'I'+r,'IF(AND(COUNT(G'+r+':H'+r+')=2,H'+r+'>0),ROUND(G'+r+'/H'+r+',0),"n.a.")')
}
}
head(s,42,['Index','Front price Δ','Total OI Δ','Price vote','PCR vote'])
tab.forEach((t,i)=>{let r=i+43,[v,last]=futRows[i];put(s,'B'+r,t);form(s,'C'+r,'F'+v,real)
 form(s,'D'+r,'IF(COUNT(I'+v+':I'+last+')='+(last-v+1)+',SUM(I'+v+':I'+(v+2)+'),"n.a.")')
 if(i<2)form(s,'E'+r,'IF(COUNT(C'+r+':D'+r+')=2,IF(D'+r+'=0,0,SIGN(C'+r+')),"n.a.")')
})
form(s,'F43','IF(COUNT(E19)=1,IF(E19>=1,1,IF(E19<=0.75,-1,0)),"n.a.")')
put(s,'B46','Three votes');form(s,'C46','IF(COUNT(E43:E44,F43)=3,SUM(E43:E44,F43),"n.a.")');sumstyle(s,46,'F')
note(s,47,'Use +1 at PCR ≥1 and −1 at PCR ≤0.75. Sensex is context only. The model awards one point if at least two net votes agree.')
;['fo_prev','fo_curr','bse_prev','bse_curr'].forEach((k,j)=>link(s,col(1+2*j)+'51',urls[k],['NSE FO prior','NSE FO latest','BSE FO prior','BSE FO latest'][j]))
s=ws.Score
init(s,'Session filters and eight-point score',[36,18,67],61)
sub(s,5,'1   Session settings','D')
head(s,7,['Setting','Value','How to use it'])
const weighted=(k,w)=>'IF(MOD(ABS('+k+'*'+w+'),1)=0.5,ROUND('+k+'*'+w+'/2,0)*2,ROUND('+k+'*'+w+',0))'
function rule(n,t,v,desc,f=num){
 put(s,'B'+n,t);if(typeof v==='string')form(s,'C'+n,v,f);else val(s,'C'+n,v,f)
 put(s,'D'+n,desc);cell(s,'D'+n).style='wrap';s.heights[n]=34
}
rule(8,'Session options weight',inp.base,inp.nf.regime_code.replaceAll('_',' '),pct)
rule(9,'Index limit',inp.nf.swing_thr,'Strictly beyond this limit earns two signed points.')
rule(10,'One-point limit','C9*40%','Forty percent of the main limit. Equality does not cross it.')
rule(11,'PCR change limit',inp.nf.pcr_thr,'Compare the unrounded difference in index put and call ratios.',ratio)
rule(12,'Days to monthly expiry','C15-C13','Flag the seven calendar days before the monthly expiry. The flag itself carries no points.')
val(s,'C13',date(current),'dd mmm yyyy');put(s,'B13','Reporting day')
val(s,'C15',date(inp.monthly),'dd mmm yyyy');put(s,'B15','Monthly expiry model');put(s,'D15','Last Tuesday approximation. Check exchange holiday changes.')
val(s,'C39',inp.stockWeight,pct);put(s,'B39','Stock weight');put(s,'D39','Monthly expiry uses 50%. Other sessions use 100%.')
rule(14,'Inside the rollover window','IF(AND(C12>0,C12<=7),"Yes","No")','Some traders may be moving positions into later contracts.',null)
sub(s,16,'2   Count changes, apply the filters and keep signs','D')
head(s,18,['Calculation','Result','Arithmetic'])
rule(19,'FII futures gross change','IF(COUNT(Positions!J8:K8)=2,ABS(Positions!J8)+ABS(Positions!K8),"n.a.")','Add the sizes of changes in long and short positions.')
rule(20,'FII futures net change','Positions!L8','Change in longs minus change in shorts.')
rule(21,'Futures churn','IF(OR(COUNT(C19:C20)<2,C19=0),"n.a.",1-ABS(C20)/C19)','One minus the size of the net change divided by gross change.',pct)
rule(22,'Futures weight','IF(COUNT(C19)=0,"n.a.",IF(AND(C19>=5000,C21>=70%),35%,100%))','Use 35% only at 5,000 or more gross contracts and at least 70% churn.',pct)
rule(23,'Adjusted FII futures','IF(COUNT(C20,C22)=2,'+weighted('C20','C22')+',"n.a.")','Apply the churn weight only to the FII futures point.')
rule(24,'Gross index option change','IF(COUNT(Positions!J33:J34)=2,ABS(Positions!J33)+ABS(Positions!J34),"n.a.")','Use the exchange TOTAL long columns for index calls and puts.')
rule(25,'FII + Pro option change','Positions!F46','Add the two groups’ changes in net calls less net puts.')
rule(26,'Options efficiency','IF(OR(COUNT(C24:C25)<2,C24=0),"n.a.",ABS(C25)/C24)','Size of the directional change divided by the gross OI change.',pct)
rule(27,'Final option weight','IF(OR(COUNT(C24,C25,C8)<3,C8<0,C8>1),"n.a.",IF(AND(C24>200000,C26<15%),MIN(C8,60%),C8))','Cap at 60% only above 200,000 gross contracts and below 15% efficiency.',pct)
rule(28,'Adjusted option change','IF(COUNT(C25,C27)=2,'+weighted('C25','C27')+',"n.a.")','Round to the nearest whole contract after applying the weight.')
rule(29,'FII + Pro futures','Positions!C46','The main index calculation uses the full futures change.')
rule(30,'Raw index change','Positions!G46','Add unadjusted futures and options.')
rule(31,'Adjusted index change','IF(COUNT(C28:C29)=2,C28+C29,"n.a.")','Add the full futures change to the weighted options change.')
rule(32,'Adjusted client change','IF(COUNT(C27,Positions!C45,Positions!F45)=3,Positions!C45+'+weighted('Positions!F45','C27')+',"n.a.")','Apply the same option weight to the client row.')
rule(33,'Index PCR on prior','IF(OR(COUNT(Positions!D33:D34)<2,Positions!D33=0),"n.a.",Positions!D34/Positions!D33)','Total put OI divided by total call OI for the full NSE index market.',ratio)
rule(34,'Index PCR on latest','IF(OR(COUNT(Positions!G33:G34)<2,Positions!G33=0),"n.a.",Positions!G34/Positions!G33)','Use published totals even when individual rows differ by one.',ratio)
rule(35,'Index PCR change','IF(COUNT(C33:C34)=2,C34-C33,"n.a.")','Subtract the previous ratio before rounding.',ratio)
rule(36,'Net cash in ₹ crore','Cash!E10','Combine institutional purchases less sales.',real)
rule(37,'FII + Pro stock change',''+weighted('Positions!L46','C39')+'','Single-stock futures plus net calls minus net puts, adjusted by C39.')
rule(38,'Futures and PCR votes','Markets!C46','Nifty futures vote + Bank Nifty futures vote + Nifty PCR vote.')
sub(s,40,'3   Seven factors contribute up to eight points','D')
head(s,42,['Factor','Points','Threshold applied to the signed change'])
let logic=[
['Index positions','IF(OR(COUNT(C31,C9,C10)<3,C9<=0),"n.a.",IF(ABS(C31)>C9,2*SIGN(C31),IF(ABS(C31)>C10,SIGN(C31),0)))','Apply the two limits in C9 and C10. A negative move loses points.'],
['FII futures','IF(COUNT(C23),IF(ABS(C23)>1000,SIGN(C23),0),"n.a.")','Beyond ±1,000 contracts earns one signed point.'],
['Index PCR','IF(OR(COUNT(C35,C11)<2,C11<=0),"n.a.",IF(ABS(C35)>C11,SIGN(C35),0))','The change must exceed the limit in C11 in either direction.'],
['Cash','IF(COUNT(C36),IF(ABS(C36)<500,0,IF(ABS(C36)>1500,SIGN(C36),0)),"n.a.")','Below ₹500 crore ignore cash. Only beyond ±₹1,500 crore scores.'],
['Stock F&O','IF(COUNT(C37),IF(ABS(C37)>30000,SIGN(C37),0),"n.a.")','Beyond ±30,000 contracts earns one signed point.'],
['Client positioning','IF(COUNT(C32,C9)=2,IF(ABS(C32)>C9,-SIGN(C32),0),"n.a.")','Reverse the sign when the change exceeds the full index limit.'],
['Index confirmation','IF(COUNT(C38),IF(ABS(C38)>=2,SIGN(C38),0),"n.a.")','At least two net votes in one direction earn a point.']]
logic.forEach((row,j)=>rule(43+j,...row))
rule(50,'Filtered score','IF(COUNT(C43:C49)=7,SUM(C43:C49),"n.a.")','The range is −8 through +8. Every factor must be available.')
sumstyle(s,50,'D')
rule(51,'Interpretation','IF(COUNT(C50)=0,"Input needed",IF(C50<=-5,"Strong bearish",IF(C50<=-3,"Cautious",IF(C50<0,"Mild negative",IF(C50=0,"Neutral",IF(C50<3,"Mild positive",IF(C50<5,"Mild bullish","Strong bullish")))))))','The score describes positioning. It is neither a return nor a probability.',null)
sub(s,53,'4   Additional ratios','D')
rule(55,'Stock PCR on prior','IF(OR(COUNT(Positions!D36:D37)<2,Positions!D36=0),"n.a.",Positions!D37/Positions!D36)','Use stock options only.',ratio)
rule(56,'Stock PCR on latest','IF(OR(COUNT(Positions!G36:G37)<2,Positions!G36=0),"n.a.",Positions!G37/Positions!G36)','This ratio gives context. It carries no separate point.',ratio)
rule(57,'Thin cash filter','IF(COUNT(C36),IF(ABS(C36)<500,"Active","Inactive"),"n.a.")','A near balance of buying and selling gets no weight.',null)
s=ws.Summary
init(s,'NSE and BSE open interest for the latest session',[27,23,18,18,16,17,18],34)
s.tabColor='#066F68'
sub(s,5,'Results compared with the prior session','H')
head(s,7,['Filtered score','Reading','Raw index Δ','Filtered Δ','Index PCR','Churn','Efficiency'])
;[50,51,30,31,34,21,26].forEach((id,j)=>form(s,col(j+1)+'8','Score!C'+id,[num,null,num,num,ratio,pct,pct][j]))
sumstyle(s,8,'H')
head(s,10,['Index positions','FII futures','PCR','Cash','Stocks','Clients','Confirmation'])
logic.forEach((_,j)=>form(s,col(j+1)+'11','Score!C'+(43+j)))
sub(s,13,'Live expiries and possible market-wide levels','H')
head(s,15,['Index','Close','Near PCR','Max pain','Near support','Main support','Resistance'])
tab.forEach((t,i)=>{let r=16+i;put(s,'B'+r,t);['D','E','L','H','I','J'].forEach((c,j)=>form(s,col(j+2)+r,'Markets!'+c+(j===0?8+i:19+i),[real,ratio,num,num,num,num][j]))})
note(s,19,'Estimated levels use rising OI within the distances on Markets. Public data do not identify DII strikes.')
sub(s,21,'How to follow the calculations','H')
;[['Positions','Read rows 8 to 37 across, then use rows 42 to 46 to combine futures and options.'],['Score','Follow column C from top to bottom. See the seven contributions in rows 43 to 49.'],['Markets','Check the prices, the two distance limits and the three confirmation votes.'],['Index tabs','Read columns B to J for units and contracts, K to N for levels, and O to S for payouts.'],['Cash, BSE and FII','Cash feeds the score. The other tables add context.'],['Checks','Review the exchange differences and long versus short totals before interpreting the result.']].forEach(([k,v],i)=>vrow(s,i+23,[k,v]))
note(s,30,'Practice on a copy. Change Markets C14 from 2% to 1% and compare support. Restore 2% to reproduce the session.')
note(s,32,inp.market_line+'   •   Next scheduled session '+inp.next_session)
note(s,31,'Blue numbers are inputs. Parentheses indicate negative amounts. A zero is a valid observation. Use this session’s contracts.')
if(tab.length<3)put(s,'B18','Sensex unavailable')
s=ws.Checks
init(s,'Reconcile published totals and individual positions',[24,16,16,16,16,16,16],34)
sub(s,5,'Participant sums less NSE published totals, in contracts','H')
head(s,7,['Instrument','Prior Long','Prior Short','Latest Long','Latest Short','Prior Net sum','Latest Net sum'])
fields.forEach((l,j)=>{put(s,'B'+(8+j),l)
 ;['D','E','G','H','F','I'].forEach((k,i)=>{let terms=[8,14,20,26].map(h=>'Positions!'+k+(h+j)).join(',');let expr=i<4?'-Positions!'+k+(32+j):'';form(s,col(i+2)+(8+j),'IF(COUNT('+terms+(i<4?',Positions!'+k+(32+j):'')+')='+(i<4?5:4)+',SUM('+terms+')'+expr+',"n.a.")',real)})})
note(s,15,'Zero means the reported total matches the components. Non-zero values are displayed without correction.')
sub(s,17,'Six components less each reported total across contracts','F')
head(s,19,['Participant','Prior Long','Prior Short','Latest Long','Latest Short'])
;[...groups,'TOTAL'].forEach((k,i)=>{let r=i+20;put(s,'B'+r,k);['D','E','G','H'].forEach((c,h)=>{let rng='Positions!'+c+(8+6*i)+':'+c+(13+6*i);let report=inp.oi[~~(h/2)][k]['Total '+(h%2?'Short':'Long')+' Contracts'];val(s,col(2+h)+(r+8),report);form(s,col(2+h)+r,'IF(COUNT('+rng+','+col(2+h)+(r+8)+')=7,SUM('+rng+')-'+col(2+h)+(r+8)+',"n.a.")',real)});put(s,'B'+(r+8),k)})
sub(s,25,'Source totals as reported by NSE. Small differences are retained.','F')
head(s,27,['Participant','Prior Long','Prior Short','Latest Long','Latest Short'])
for (let ref of ['C8:H13','C20:F24']) range(s,ref,c=>c.check=true)
export {ws,inp}
