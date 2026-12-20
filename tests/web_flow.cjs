// Uses only a loopback Uvicorn test instance, launched from test_frontend.py.
const {chromium}=require('playwright')
const assert=require('node:assert/strict')
const fs=require('node:fs')
const [origin,mode,prefix,m,t]=process.argv.slice(2)
const dir=process.env.ND_EVIDENCE
assert(/^http:\/\/127\.0\.0\.1:\d+$/.test(origin))
const errors=[]
const operations=new Set()
let browser
async function tab(width=1366){
  const p=await browser.newPage({baseURL:origin,viewport:{width,height:900}})
  p.setDefaultTimeout(6500)
  p.on('pageerror',e=>errors.push(e.message))
  p.on('console',msg=>{
    if(msg.type()==='error'){
      if(msg.text().startsWith('Failed to load resource')) {
        console.log('resource notice',msg.text(),msg.location().url.split('?')[0])
      }else errors.push(msg.text())
    }
  })
  p.on('dialog',d=>d.accept())
  p.on('response',r=>{
    const url=new URL(r.url())
    if(url.origin===origin && r.request().resourceType()==='fetch')
      operations.add(r.request().method()+' '+url.pathname+' '+r.status())
  })
  return p
}
const button=(p,name)=>p.getByRole('button',{name,exact:true})
async function click(p,name){
  await button(p,name).click()
  if(['取消标记','移除电影','删除片单','取消关注','删除评分','删除短评'].includes(name))
    await button(p,'确认').click()
}
const see=(p,text)=>p.locator('main').getByText(text,{exact:true}).filter({visible:true}).first().waitFor()
const fill=(p,name,value)=>p.locator('[name="'+name+'"]').fill(value)
async function ready(p){
  await p.locator('main[aria-busy=false]').waitFor()
  assert.equal(await p.getByText('重新加载',{exact:true}).count(),0,await p.locator('main').innerText())
  assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),'overflow '+p.url())
}
async function visit(p,path){
  await p.goto(path,{waitUntil:'domcontentloaded'})
  await ready(p)
}
async function shot(p,name){
  if(dir)await p.screenshot({path:dir+'/'+name+'.png',animations:'disabled',fullPage:true,timeout:14000})
}
async function read(){
  const p=await tab()
  await p.route('**/*',r=>r.request().method()==='GET' && r.request().url().startsWith(origin+'/')?r.continue():r.abort())
  for(const w of [1366,390]){
    await p.setViewportSize({width:w,height:880})
    await p.route('**/movies?*',async r=>{await new Promise(resolve=>setTimeout(resolve,500));await r.continue()})
    await p.goto('/',{waitUntil:'commit'})
    await p.locator('.skeleton .banner').waitFor()
    await shot(p,'loading-'+w)
    await ready(p)
    assert.equal(await p.locator('.skeleton').count(),0)
    await p.unroute('**/movies?*')
    console.log('PASS skeleton',w)
    assert(await p.locator('.card').count()>0)
    await p.waitForFunction(()=>[...document.querySelectorAll('.poster img')].every(im=>im.complete),null,{timeout:8000}).catch(()=>console.log('poster pending'))
    console.log('decoded posters',await p.locator('.poster img').evaluateAll(images=>images.filter(im=>im.naturalWidth>0).length))
    await shot(p,'home-'+w)
    console.log('home',w,'poster',await p.locator('.poster img').count())
    await visit(p,'/?q=肖申克');await see(p,'肖申克的救赎')
    await p.locator('.card').first().click()
    await ready(p)
    await see(p,'本站评分')
    await see(p,'豆瓣评分')
    assert.equal(await p.locator('.review').count(),5)
    await shot(p,'film-'+w)
    if(w===1366){await click(p,'展开简介');await click(p,'收起简介')}
    for(const hash of ['cast','media','collections','related','comments','overview']){
      await p.locator('.tabBar a[href="#'+hash+'"]').click()
      await p.locator('.tabBody.'+hash).waitFor()
    }
    await visit(p,'/charts')
    await shot(p,'charts-'+w)
    await p.route('**/local-posters/*.webp*',r=>r.abort())
    await visit(p,'/');await p.locator('.card').first().click();await ready(p)
    await p.locator('.summaryGrid .cover').first().waitFor({state:'visible'})
    assert(await p.locator('.cover').first().isVisible())
    await p.unroute('**/local-posters/*.webp*')
    await p.route('**/local-posters/987654321.webp',r=>r.fulfill({status:200,contentType:'image/png',body:''}))
    assert(await p.evaluate(async()=>{
      const {moviePoster}=await import('/static/js/ui.js')
      if(moviePoster({title:'外链不加载',poster_url:'https://fixture.doubanio.com/fallback'}).querySelector('img'))return false
      const frame=moviePoster({title:'图片失败测试',release_year:2000,poster_url:'/local-posters/987654321.webp'})
      const image=frame.querySelector('img')
      await new Promise(resolve=>image.addEventListener('error',resolve,{once:true}))
      return !frame.querySelector('img') && frame.textContent.includes('图片失败测试')
    }))
    console.log('READ',w,'home and film, five external reviews')
  }
}
async function publicAccess(owner,other,path,userPath,listPath,target){
  const guest=await tab(390)
  const privateReads=[]
  guest.on('request',r=>{
    const path=new URL(r.url()).pathname
    if(path==='/me'||path.startsWith('/me/')||/\/(status|rating)$/.test(path))privateReads.push(path)
  })
  await visit(guest,'/collections')
  await see(guest,'公开片单')
  await see(guest,'影友A')
  await guest.getByText('已修改片单',{exact:true}).click()
  await guest.waitForURL(origin+listPath)
  await ready(guest)
  await see(guest,'推荐语已修改')
  await see(guest,'本站 ★ 5.0 · 1 人')
  assert.equal(await guest.locator('main form,main button').count(),0)
  await guest.getByText('查看短评',{exact:true}).click()
  await guest.waitForURL('**/film/'+m+'#comments')
  await see(guest,'edited review')
  await guest.locator('.tabBar a[href="#collections"]').click()
  await see(guest,'已修改片单')
  await visit(guest,userPath)
  await see(guest,'公开动态')
  await see(guest,'评分 ★ 5')
  await see(guest,'edited review')
  assert.equal(await guest.locator('.stats,main form').count(),0)
  await visit(guest,'/activity')
  await see(guest,'公开动态')
  await see(guest,'edited review')
  await see(guest,'评分 ★ 5')
  await guest.locator('main').getByRole('link',{name:'短评',exact:true}).click()
  await guest.waitForURL('**/activity?kind=review')
  await ready(guest)
  await see(guest,'edited review')
  assert(!(await guest.locator('main').innerText()).includes('评分 ★'))
  await visit(guest,'/profile')
  await see(guest,'登录后即可查看个人中心')
  await visit(guest,'/records')
  await see(guest,'登录后即可查看观影记录')
  assert.deepEqual(privateReads,[])
  const movie='/movies/'+m
  const review='/reviews/'+await guest.evaluate(async url=>(await (await fetch(url)).json())[0].id,movie+'/reviews')
  const follow=userPath.replace('/people/','/users/')+'/follow'
  const requests=[
    ...['/me','/me/lists','/me/activity','/me/followers','/me/following','/me/statistics',
      '/me/records','/me/liked-reviews?movie_id='+m,movie+'/status',movie+'/rating'].map(url=>['GET',url]),
    ['POST','/lists',{title:'no'}],['PUT',target,{title:'no'}],['DELETE',target],
    ['POST',target+'/items',{movie_id:Number(m)}],['PATCH',target+'/items/'+m,{recommendation:'no'}],
    ['DELETE',target+'/items/'+m],['POST',movie+'/rating',{stars:2}],['PUT',movie+'/rating',{stars:2}],
    ['DELETE',movie+'/rating'],['PUT',movie+'/status',{status:'watching'}],['DELETE',movie+'/status'],
    ['POST',movie+'/reviews',{content:'no'}],['PATCH',review,{content:'no'}],['DELETE',review],
    ['POST',review+'/likes'],['DELETE',review+'/likes'],['POST',follow],['DELETE',follow],['POST','/auth/logout']
  ]
  const denied=await guest.evaluate(async requests=>{
    const codes=[]
    for(const [method,url,body] of requests){
      const r=await fetch(url,{method,headers:{'Content-Type':'application/json'},body:JSON.stringify(body)})
      codes.push(r.status)
    }
    return codes
  },requests)
  assert.deepEqual(denied,requests.map(()=>401))
  await guest.evaluate(()=>sessionStorage.setItem('nd-session','expired'))
  await visit(guest,'/activity')
  await see(guest,'公开动态')
  assert.equal(await guest.evaluate(()=>sessionStorage.getItem('nd-session')),null)
  await guest.close()
  await visit(other,'/collections?scope=public')
  await see(other,'已修改片单')
  await visit(other,'/activity?scope=public')
  await see(other,'edited review')
  await visit(other,listPath)
  assert.equal(await button(other,'删除片单').count(),0)
  assert.equal(await button(owner,'删除片单').count(),1)
  console.log('PASS public browsing, expired session, 10 private reads and 19 anonymous writes denied')
}
async function write(){
  assert(prefix.startsWith('api_fixture_'))
  const a=await tab(), b=await tab(390), path='/film/'+m
  const pass='test-only-'+prefix
  async function register(p,s,dup=false){
    await visit(p,'/register')
    await fill(p,'username',prefix+s)
    await fill(p,'nickname','影友'+s)
    await fill(p,'password',pass)
    await fill(p,'repeat',pass)
    await click(p,'注册')
    if(dup)await see(p,'用户名已被使用，请换一个')
    else await p.waitForURL('**/login')
  }
  async function signin(p,s){
    await visit(p,'/login')
    await fill(p,'username',prefix+s)
    await fill(p,'password',pass+'wrong')
    await click(p,'登录');await see(p,'用户名或密码错误')
    await fill(p,'password',pass)
    await click(p,'登录');await p.waitForURL(origin+'/')
    await p.locator('#account .account').waitFor()
    assert(!await p.evaluate(()=>localStorage.length))
  }
  await visit(a,'/')
  await see(a,prefix)
  await a.locator('header input[type=search]').fill('不存在'+prefix)
  await a.locator('header input[type=search]').press('Enter')
  await see(a,'没有匹配的电影')
  await visit(a,'/?q='+prefix)
  assert.equal(await a.locator('.card').count(),15)
  await a.getByText('下一页 »',{exact:true}).click()
  await a.waitForURL('**/*page=2*')
  await ready(a)
  assert.equal(await a.locator('.card').count(),1)
  await a.getByText('« 上一页',{exact:true}).click()
  await a.waitForURL('**/*page=1*')
  await ready(a)
  console.log('PASS pagination 15 + 1')
  await a.locator('.cats').getByText(prefix+'A',{exact:true}).click()
  await a.waitForURL('**/*tag_id='+t+'*')
  await ready(a)
  assert.equal(await a.locator('.card').count(),2)
  await visit(a,'/charts')
  await see(a,'暂无上榜电影，有本站评分后才会入榜。')
  await visit(a,'/profile');await see(a,'登录后即可查看个人中心')
  console.log('PASS guest search, empty, filter, chart, protected access')
  await register(a,'A');await register(b,'A',true);await register(b,'B')
  await signin(a,'A');await signin(b,'B')
  console.log('PASS register, duplicate, invalid password, two sessions')
  await visit(a,path)
  await click(a,'想看')
  await button(a,'取消标记').waitFor()
  await visit(a,'/records')
  await click(a,'看过');await see(a,'看过 · 1')
  await click(a,'取消标记');await see(a,'看过 · 0')
  await visit(a,path)
  await click(a,'3 星');await see(a,'★ 3.0')
  await click(a,'5 星');await see(a,'★ 5.0')
  await visit(a,'/charts?sort=count');await shot(a,'charts-populated');await see(a,'★ 5.0')
  await visit(a,path)
  const payload='<img src=x onerror=alert(1)> 是文本'
  await fill(a,'content',payload)
  await click(a,'发表短评');await see(a,payload)
  assert.equal(await a.locator('.review img').count(),0)
  await click(a,'编辑')
  await a.locator('.review textarea').fill('edited review')
  await click(a,'保存短评');await see(a,'edited review')
  console.log('PASS states, rating create/edit, chart, XSS plain text, review edit')
  await visit(b,path)
  await click(b,'有用 0')
  await button(b,'取消点赞 1').waitFor()
  await visit(b,path)
  await click(b,'取消点赞 1')
  await button(b,'有用 0').waitFor()
  await b.getByText('影友A',{exact:true}).click()
  await click(b,'关注')
  await b.locator('.identity').getByText(/粉丝 1/).waitFor()
  const userPath=new URL(b.url()).pathname
  await visit(b,'/activity');await see(b,'edited review');await see(b,'评分 ★ 5')
  await visit(a,'/profile');await a.locator('.stats').waitFor();assert((await a.locator('.stats').innerText()).includes('已评分 1'));await shot(a,'profile-desktop');await see(a,'edited review');await see(a,'影友B')
  console.log('PASS likes reload, unlike, follow, activity, profile')
  await visit(a,'/collections')
  await fill(a,'title','测试片单')
  await click(a,'创建片单')
  await a.waitForURL('**/collection/*')
  const listPath=new URL(a.url()).pathname
  await a.getByText('修改片单',{exact:true}).click()
  await fill(a,'title','已修改片单')
  await click(a,'保存片单')
  await see(a,'已修改片单')
  await a.locator('select').selectOption(m)
  await click(a,'添加电影');await see(a,'片单电影 · 1')
  await a.locator('select').selectOption(m)
  await click(a,'添加电影');await see(a,'这部电影已在片单中')
  await a.getByText('编辑推荐语',{exact:true}).click()
  await a.locator('.line textarea').fill('推荐语已修改')
  await click(a,'保存推荐语');await see(a,'推荐语已修改')
  for(const w of [1366,768,390]){
    await a.setViewportSize({width:w,height:880})
    await visit(a,listPath)
    await see(a,'推荐语已修改')
    await shot(a,'collection-'+w)
  }
  await visit(b,userPath)
  await b.getByText('已修改片单',{exact:true}).click()
  await see(b,'推荐语已修改')
  assert.equal(await button(b,'删除片单').count(),0)
  console.log('PASS list create/edit/add/duplicate, recommendation, owner UI')
  async function check(p,method,url,expected,body){
    const status=await p.evaluate(async({method,url,body})=>{
      const {api}=await import('/static/js/api.js')
      try {await api(url,method,body);return 200} catch(e){return e.code}
    },{method,url,body})
    assert.equal(status,expected,url)
  }
  const target=listPath.replace('/collection/','/lists/')
  await publicAccess(a,b,path,userPath,listPath,target)
  await check(b,'PUT',target,403,{title:'invalid'})
  await check(a,'POST','/movies/'+m+'/rating',409,{stars:2})
  await check(a,'PUT','/movies/'+m+'/rating',422,{stars:9})
  await check(a,'POST','/movies/-1/reviews',404,{content:'invalid'})
  await check(b,'DELETE','/lists/-1',404)
  console.log('PASS real HTTP 403/409/422/404/404')
  await click(a,'移除电影');await see(a,'片单电影 · 0')
  await click(a,'删除片单');await a.waitForURL('**/collections')
  await visit(b,userPath)
  await click(b,'取消关注');await button(b,'关注').waitFor()
  await visit(b,'/activity');await see(b,'这里还没有动态。可从电影短评进入影友主页并关注。')
  await visit(a,path)
  await click(a,'删除评分');await see(a,'★ 暂无评分')
  await click(a,'删除短评');await see(a,'FilmNote 用户短评 · 0')
  await visit(b,'/profile')
  await click(b,'退出')
  await b.waitForURL(origin+'/')
  await b.locator('#account a[href^="/login"]').waitFor()
  assert.equal(await b.evaluate(()=>sessionStorage.getItem('nd-session')),null)
  await visit(b,userPath);await see(b,'影友A')
  console.log('PASS deletes, unfollow, logout, public profile')
  await b.route('**/movies?*',r=>r.abort('failed'))
  await b.goto('/')
  await button(b,'重新加载').waitFor()
  assert((await b.locator('main').innerText()).includes('网络连接失败'))
  await b.unroute('**/movies?*')
  await click(b,'重新加载');await see(b,prefix)
  console.log('PASS failed request and retry')
  for(const w of [1366,768,390]){
    await a.setViewportSize({width:w,height:880})
    for(const url of ['/',path,'/charts','/profile','/activity','/collections','/records',userPath]){
      await visit(a,url)
      if(w===390 && ['/profile','/records',path].includes(url))await shot(a,url===path?'rating-controls':url.slice(1))
    }
    for(const url of ['/login','/register']){
      await b.setViewportSize({width:w,height:880})
      await visit(b,url)
    }
    console.log('PASS layout',w)
  }
}
;(async()=>{
 browser=await chromium.launch({headless:true,executablePath:process.env.ND_EDGE})
 console.log('Browser',browser.version(),mode)
 if(mode==='read')await read()
 else await write()
 assert.deepEqual(errors,[])
 console.log('JS errors',errors.length)
})().catch(e=>{console.error(e);process.exitCode=1}).finally(async()=>{
 console.log([...operations].sort().join('\n'))
 console.log('browser errors',errors)
 if(browser) {
   for(const context of browser.contexts())await context.close()
   await browser.close()
 }
})