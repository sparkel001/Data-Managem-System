const {chromium}=require('playwright'),fs=require('node:fs'),assert=require('node:assert/strict')
const base=process.argv[2],out='tests/hd_evidence/'
assert(/^http:\/\/127\.0\.0\.1:\d+$/.test(base))
const hd=JSON.parse(fs.readFileSync('data/external_datasets/hd_posters/detail/index.json'))
;(async()=>{
 const browser=await chromium.launch({executablePath:process.env.ND_EDGE})
 try {
 const p=await browser.newPage({baseURL:base})
 const external=[],errors=[]
 p.on('pageerror',e=>errors.push(e.message))
 await p.route('**/*',r=>r.request().url().startsWith(base+'/')?r.continue():(external.push(r.request().url()),r.abort()))
 async function visit(path){
  await p.goto(path,{waitUntil:'networkidle'})
  await p.locator('main[aria-busy=false]').waitFor()
  assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),path)
  assert(await p.locator('.brand img').evaluate(i=>i.naturalWidth>0&&i.src.endsWith('filmnote.svg')))
 }
 const shot=n=>p.screenshot({path:out+n+'.png',animations:'disabled'})
 const movies=[]
 for(let i=0;i<3;i++)movies.push(...await (await p.request.get('/movies?limit=100&offset='+i*100)).json())
 assert.equal(movies.length,250)
 const miss=movies.find(m=>!hd[m.poster_url?.split('/').pop().split('.')[0]]&&m.title==='冰雪奇缘')
 for(const width of [1366,390]){
  await p.setViewportSize({width,height:width===390?844:960})
  await visit('/')
  assert(await p.evaluate(async()=>{let i=new Image();i.src=document.querySelector('link[rel=icon]').href;await i.decode();return i.src.includes('mark.svg')}))
  assert.deepEqual(await p.locator('.card img').evaluateAll(ns=>ns.map(i=>i.naturalWidth)),Array(15).fill(270))
  await p.screenshot({path:out+'home-'+width+'.png',fullPage:true})
  for(const name of ['login','register']){
    await visit('/'+name)
    assert(await p.locator('.loginLogo').evaluate(i=>i.naturalWidth>0))
    await shot(name+'-'+width)
  }
  for(const title of ['星际穿越','肖申克的救赎','霸王别姬','冰雪奇缘']){
    const m=movies.find(m=>m.title===title)
    const detail=await (await p.request.get('/movies/'+m.id)).json()
    const sid=detail.source_id
    await visit('/film/'+m.id)
    const w=await p.locator('.summaryGrid img').first().evaluate(i=>i.naturalWidth)
    assert.equal(w,hd[sid]?.width||270)
    assert.equal(await p.locator('.outside .review').count(),5)
    if(title==='星际穿越'||title==='冰雪奇缘')await shot((title==='星际穿越'?'detail':'fallback')+'-'+width)
    console.log(width,title,w)
  }
 }
 assert.deepEqual(external,[]);assert.deepEqual(errors,[])
 console.log('PASS',browser.version(),'logos favicon 15 thumbs local only and 5 reviews')
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1})