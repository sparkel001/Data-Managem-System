const {chromium}=require('playwright'),assert=require('node:assert/strict')
const base=process.argv[2]
const ready=async p=>{await p.locator('main[aria-busy=false]').waitFor();assert.equal(await p.getByText('重新加载',{exact:true}).count(),0)}
const qs=['哈利波特','哈利·波特','哈利 波特','哈里波特','哈哈波特','肖申克的救赎','肖申克','不存在的电影名称','周星驰','宫崎骏','诺兰','Tom Hanks','张艺谋','克里斯托弗·诺兰','Harry Potter','Interstellar','星际效应']
async function searches(p){
 for(const q of qs){
 await p.goto(base+'/');await ready(p)
 const i=p.locator('header input[type=search]');await i.fill(q)
 const req=p.waitForResponse(r=>r.url().includes('/movies?')&&r.url().includes('page_size=15'))
 await i.press('Enter')
 const data=await (await req).json();await ready(p)
 const titles=await p.locator('.card h3').allTextContents()
 assert.deepEqual(titles,data.items.map(m=>m.title))
 console.log(q,data.total,titles.join('|'))
 }
}

;(async()=>{
 const b=await chromium.launch({executablePath:process.env.ND_EDGE})
 try{
 for(const width of [1366,1920,390]){
 const p=await b.newPage({baseURL:base,viewport:{width,height:960}})
 p.setDefaultTimeout(5500)
 const errors=[]
 p.on('pageerror',e=>errors.push(e.message))
 p.on('response',r=>{if(r.status()>=400)errors.push(r.url())})
 const go=async path=>{await p.goto(path);await ready(p)}
 const shot=async name=>{
 await p.evaluate(()=>Promise.all([...document.querySelectorAll('main img')].map(i=>i.decode())))
 assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),name)
 if(width!==1920)await p.screenshot({path:'tests/governance_evidence/'+name+width+'.png',fullPage:name==='similar'})
 }
 if(width===1366)await searches(p)
 await go('/')
 assert.equal(await p.locator('.card').count(),15)
 assert(await p.locator('.card img').evaluateAll(list=>list.every(i=>getComputedStyle(i).objectFit==='cover'&&Math.abs(i.width*1.5-i.height)<2)))
 for(const cls of ['.search','.find']){
 const i=p.locator(cls+' input[type=search]'),rows=p.locator(cls+' .suggestions a')
 await i.fill('哈利波特');await rows.first().waitFor()
 assert.equal(await rows.count(),6)
 if(cls==='.find')await shot('suggest')
 const href=await rows.first().getAttribute('href')
 if(cls==='.find')await rows.first().click()
 else{await i.press('ArrowDown');await i.press('Enter')}
 await p.waitForURL(base+href);await ready(p)
 await go('/')
 }
 await p.locator('.advanced summary').click()
 await p.fill('[name=year_min]','1990');await p.fill('[name=score_min]','9')
 await p.selectOption('select[name=sort]','high')
 await p.getByText('应用筛选',{exact:true}).click();await p.waitForURL(/sort=high/);await ready(p)
 const url=p.url()
 await shot('filter')
 const list=await (await p.request.get('/movies?page=1&score_min=9&year_min=1990&sort=high')).json()
 assert.deepEqual(await p.locator('.card h3').allTextContents(),list.items.map(i=>i.title))
 assert(list.items.every((x,i)=>x.release_year>=1990&&+x.source_score>=9&&(!i||+x.source_score<=+list.items[i-1].source_score)))
 await p.locator('.card').first().click();await ready(p)
 await p.locator('.back').click();await ready(p)
 assert.equal(p.url().split('#')[0],url.split('#')[0])
 await go('/?q=肖申克');await p.locator('.card').first().click();await ready(p)
 await shot('similar')
 const ids=await p.locator('.recommendations .line').evaluateAll(a=>a.map(x=>x.href))
 assert(ids.length>0&&ids.length<=6&&!ids.includes(p.url())&&new Set(ids).size===ids.length)
 const rect=()=>p.locator('.summaryGrid>.poster').evaluate(i=>[i.offsetTop,i.offsetWidth,i.offsetHeight])
 const before=await rect()
 for(const label of ['展开简介','收起简介']){await p.getByText(label,{exact:true}).click();assert.deepEqual(before,await rect())}
 await go('/register')
 assert.equal(await p.inputValue('[name=username]'),'')
 await p.fill('[name=password]','abc12345');await p.fill('[name=repeat]','abc12345')
 assert.equal(await p.locator('.met').count(),4)
 await p.locator('.passfield button').first().click();assert.equal(await p.getAttribute('[name=password]','type'),'text')
 await p.locator('.passfield button').first().click();await shot('register')
 assert.deepEqual(errors,[])
 console.log('PASS',width,ids.length,before)
 await p.close()
 }
 }finally{await b.close()}
})()