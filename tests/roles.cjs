// This check runs only against the temporary loopback service started by final_check.py.
const {chromium}=require('playwright')
const assert=require('node:assert/strict')
const fs=require('node:fs')
const {base,password,demoPassword,demoId,ordinaryId,listId,reviewId,movieId}=JSON.parse(fs.readFileSync(0,'utf8'))
assert(/^http:\/\/127\.0\.0\.1:\d+$/.test(base))
let browser
const errors=[]
async function page(width){
  const p=await browser.newPage({baseURL:base,viewport:{width,height:900}})
  p.on('pageerror',e=>errors.push(e.message))
  p.setDefaultTimeout(15000)
  return p
}
async function view(p,path,...terms){
  await p.goto(path,{waitUntil:'domcontentloaded'})
  await p.locator('main[aria-busy=false]').waitFor()
  const s=await p.locator('main').innerText()
  assert(!s.includes('重新加载'),path+' '+s.slice(0,120))
  for(const t of terms)assert(s.includes(t),path+' '+t)
  assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),path)
}
async function request(p,path,expected,method='GET',body){
  const r=await p.evaluate(async({path,method,body})=>{
    const token=sessionStorage.getItem('nd-session')
    const headers={'Content-Type':'application/json'}
    if(token)headers.Authorization='Bearer '+token
    const res=await fetch(path,{method,headers,body:JSON.stringify(body)})
    return [res.status,res.status===204?null:await res.json(),res.headers.get('cache-control')]
  },{path,method,body})
  assert.equal(r[0],expected,method+' '+path)
  if(expected===200&&path.startsWith('/me'))assert(r[2]?.includes('no-store'))
  return r[1]
}
async function login(p,name,pass){
  await view(p,'/login','欢迎回来')
  await p.fill('main input[name=username]',name)
  await p.fill('main input[name=password]',pass)
  await p.locator('main button[type=submit]').click()
  await p.waitForURL(base+'/')
  await p.locator('#account .account').waitFor()
}
;(async()=>{
  browser=await chromium.launch({executablePath:process.env.ND_EDGE,headless:true})
  const g=await page(390), d=await page(1366), u=await page(1366)
  const calls=[]
  g.on('request',r=>{if(/^\/me(?:$|\/)/.test(new URL(r.url()).pathname))calls.push(r.url())})
  await view(g,'/collections','公开片单','演示')
  await view(g,'/activity?kind=rating','公开动态','评分 ★')
  await view(g,'/activity?kind=review','发表短评','【演示】')
  await view(g,'/people/'+demoId,'林小满（演示）','公开片单','公开动态')
  await view(g,'/collection/'+listId,'查看短评','本站 ★')
  assert.equal(await g.locator('main form,main button').count(),0)
  await view(g,'/film/'+movieId+'#comments','用户短评','独立验收用例')
  await view(g,'/profile','登录后即可查看个人中心')
  await view(g,'/records','登录后即可查看观影记录')
  assert.deepEqual(calls,[])
  const movie='/movies/'+movieId
  for(const path of ['/me','/me/activity','/me/records','/me/lists','/me/followers','/me/following',
    '/me/statistics','/me/liked-reviews?movie_id='+movieId,movie+'/status',movie+'/rating'])
    await request(g,path,401)
  await request(g,'/lists',401,'POST',{title:'unauthorized'})
  await request(g,movie+'/status',401,'PUT',{status:'watching'})
  await request(g,'/reviews/'+reviewId,401,'DELETE')
  await request(g,movie+'/rating',401,'POST',{stars:3})
  const who=await request(g,'/users/'+demoId,200)
  assert.deepEqual(Object.keys(who).sort(),['created_at','id','nickname'])
  console.log('PASS guest: public pages, no automatic private requests, 10 private reads and 4 writes blocked')
  await login(d,'demo_lin',demoPassword)
  await login(u,'checkone',password)
  for(const [p,own,other] of [[d,demoId,ordinaryId],[u,ordinaryId,demoId]]){
    assert.equal((await request(p,'/me',200)).id,own)
    const rows=await request(p,'/me/records?user_id='+other,200)
    assert(rows.statuses.length && rows.lists.length && rows.reviews.length)
    assert(rows.lists.every(l=>l.user_id===own)&&rows.reviews.every(r=>r.user_id===own))
    const stats=await request(p,'/me/statistics?user_id='+other,200)
    assert.equal(stats.rated,rows.ratings.length)
    assert.equal(stats.watched+stats.wanted+stats.watching,rows.statuses.length)
    if(p===u)assert.equal(rows.statuses.length,1)
    await view(p,'/records','看过')
    await view(p,'/profile','观影统计','我的评分')
    const bars=await p.locator('.watchChart progress').evaluateAll(els=>els.map(e=>[e.value,e.max]))
    assert.deepEqual(bars,[stats.watched,stats.watching,stats.wanted].map(n=>[n,rows.statuses.length]))
    await p.setViewportSize({width:375,height:850})
    await view(p,'/profile','观影统计','共标记 '+rows.statuses.length+' 部')
    await p.setViewportSize({width:1366,height:900})
    await view(p,'/collections','我的片单','创建片单')
    await view(p,'/collections?scope=public','公开片单')
    await view(p,'/activity?scope=public','公开动态')
  }
  await view(d,'/activity','关注动态','评分 ★')
  const demoRows=await request(d,'/me/records',200)
  await request(d,'/lists/'+listId,403,'PUT',{title:'forbidden'})
  await request(d,'/reviews/'+reviewId,403,'DELETE')
  await request(u,'/lists/'+demoRows.lists[0].id,403,'DELETE')
  await request(u,'/reviews/'+demoRows.reviews[0].id,403,'PATCH',{content:'forbidden'})
  for(const p of [d,u]){
    await request(p,'/auth/logout',204,'POST')
    await request(p,'/me',401)
  }
  assert.deepEqual(errors,[])
  console.log('PASS Edge demo and ordinary: isolated records, statistics, 4 ownership denials, logout and no JS errors')
})().catch(e=>{console.error(e);process.exitCode=1}).finally(async()=>{if(browser)await browser.close()})
