// Cache the known calculator formula subset for readers without Excel.
// All formulas come from calculator.mjs. Feed text is never executed.
import {ws,inp} from './calculator.mjs'
import fs from 'node:fs'
const op={'=':1,'<':1,'>':1,'<=':1,'>=':1,'+':2,'-':2,'*':3,'/':3}
function binary(k,a,b){
 switch(k){
  case '=':return a===b
  case '<':return a<b
  case '>':return a>b
  case '<=':return a<=b
  case '>=':return a>=b
  case '+':return a+b
  case '-':return a-b
  case '*':return a*b
  case '/':return a/b
 }
 throw Error('Invalid operator')
}
function call(k,a){
 const [x,y]=a
 const nums=()=>a.flat().filter(Number.isFinite)
 switch(k){
  case 'IF':return x?y:a[2]
  case 'COUNT':return nums().length
  case 'MIN':return Math.min(...nums())
  case 'MAX':return Math.max(...nums())
  case 'SUM':return nums().reduce((r,s)=>r+s,0)
  case 'SIGN':return Math.sign(x)
  case 'OR':return a.some(Boolean)
  case 'AND':return a.every(Boolean)
  case 'ABS':return Math.abs(x)
  case 'ROUND':return Math.sign(x)*Math.round(Math.abs(x)*10**y)/10**y
  case 'MOD':return x%y
  case 'INDEX':return x[y-1]
  case 'MATCH':return y.indexOf(x)+1
  case 'HYPERLINK':return y
 }
 throw Error('Unsupported calculator function '+k)
}
const active=new Set()
function read(s,address){
 const cell=s.cells[address]
 if(!cell)return null
 if(!cell.formula||cell.value!==undefined)return cell.value
 if(active.has(cell))throw Error('Circular reference')
 active.add(cell)
 const tokens=cell.formula.replaceAll('$','').match(/"[^"]*"|(?:[a-zA-Z]+!)?[A-Z]\d+(?::[A-Z]\d+)?|[A-Z]+|\d+(?:\.\d+)?|<=|>=|[+\-*/%=(),<>]/g)
 let pos=0
 const accept=x=>tokens[pos]===x?(pos++,true):false
 function need(x){if(!accept(x))throw Error('Missing '+x+' in '+s.name+' '+address)}
 function parse(min=1){
  let item=tokens[pos++],value
  if(item==='('){value=parse();need(')')}
  else if(item==='-')value=-parse(4)
  else if(item.startsWith('"'))value=item.slice(1,-1)
  else if(/^\d/.test(item))value=Number(item)
  else if(accept('(')){
   const args=[parse()]
   while(accept(','))args.push(parse())
   need(')')
   value=call(item,args)
  }else{
   const [sheet,ref]=item.includes('!')?item.split('!'):[s.name,item]
   if(ref.includes(':')){
    const [start,end]=ref.split(':')
    value=[]
    for(let n=Number(start.slice(1));n<=Number(end.slice(1));n++)
     for(let j=start.charCodeAt(0);j<=end.charCodeAt(0);j++)
      value.push(read(ws[sheet],String.fromCharCode(j)+n))
   }else value=read(ws[sheet],ref)
  }
  if(accept('%'))value/=100
  while((op[tokens[pos]]||0)>=min){
    const k=tokens[pos++]
    value=binary(k,value,parse(op[k]+1))
  }
  return value
 }
 const result=parse()
 if(pos!==tokens.length||result==null||(typeof result==='number'&&!Number.isFinite(result)))throw Error('Invalid calculated value in '+s.name+' '+address)
 cell.value=result
 active.delete(cell)
 return result
}
for(const sheet of Object.values(ws)) for(const key of Object.keys(sheet.cells))read(sheet,key)
function verify(s,k,num){
 const value=read(ws[s],k)
 if(num==null?(value!=='n.a.'):!Number.isFinite(value)||Math.abs(num-value)>0.000001)
   throw Error([s,k,'expected',num,'computed',value].join(' '))
}
verify('Score','C50',inp.nf.nf_score)
verify('Score','C31',inp.nf.eff_idx_swing)
verify('Score','C23',inp.nf.eff_fii_fut)
verify('Score','C32',inp.nf.eff_cl_swing)
verify('Score','C37',inp.nf.eff_stk_comb)
Object.values(inp.nf.pts_detail).forEach((v,i)=>verify('Score','C'+(43+i),v))
for(const [i,z] of inp.chains.entries()){
 const name=['Nifty','BankNifty','Sensex'][i]
 verify('Markets','L'+(19+i),z.winner[0])
 verify('Markets','E'+(19+i),z.pcr)
 for(const [j,key] of ['near','support','resist','added'].entries())
  verify('Markets','HIJK'[j]+(19+i),z.levels[key][0])
 for(const [k,call,put,amount,n] of z.trials)verify(name,'S'+n,amount/1e7)
}
fs.writeFileSync(process.argv[3],JSON.stringify(ws))
console.log('Verified seven score contributions and',inp.chains.reduce((sum,z)=>sum+z.rows.length,0),'payouts')

