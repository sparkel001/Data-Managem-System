// Only loopback GETs. Verify all posters in Edge against the frozen local source.
const {chromium}=require('playwright')
const assert=require('node:assert/strict')
const fs=require('node:fs')
const [base]=process.argv.slice(2)
assert(/^http:\/\/127\.0\.0\.1:\d+$/.test(base))
const read=name=>JSON.parse(fs.readFileSync('data/external_datasets/merged/'+name+'.json','utf8'))
const manifest=read('posters'), facts=read('movies')
const out='data/external_datasets/phase9'
;(async()=>{
 const b=await chromium.launch({executablePath:process.env.ND_EDGE,headless:true})
 try{
  const page=await b.newPage({baseURL:base,viewport:{width:1366,height:900}})
  page.setDefaultTimeout(14000)
  const blocked=[],errors=[]
  page.on('pageerror',e=>errors.push(e.message))
  await page.route('**/*',r=>{
   if(r.request().url().startsWith(base+'/')&&r.request().method()==='GET')return r.continue()
   blocked.push(new URL(r.request().url()).host);return r.abort()
  })
  const get=async path=>{
   const r=await page.request.get(path)
   assert.equal(r.status(),200,path)
   return r.json()
  }
  async function visit(path){
   await page.goto(path)
   await page.locator('main[aria-busy=false]').waitFor()
   assert.equal(await page.getByText('重新加载',{exact:true}).count(),0)
   assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),path)
   await page.evaluate(()=>Promise.all([...document.querySelectorAll('.poster img')].map(i=>i.decode())))
  }
  const photo=name=>page.screenshot({path:out+'/'+name+'.png',fullPage:true,animations:'disabled'})
  await visit('/')
  const list=[]
  for(let offset=0;offset<=300;offset+=100)list.push(...await get('/movies?limit=100&offset='+offset))
  assert.equal(new Set(list.map(m=>m.id)).size,250)
  assert.equal(list.length,250)
  const movies=await page.evaluate(async ids=>{
   const rows=[]
   for(let start=0;start<ids.length;start+=6){
    rows.push(...await Promise.all(ids.slice(start,start+6).map(async id=>{
     const r=await fetch('/movies/'+id)
     if(!r.ok)throw Error(String(r.status))
     const m=await r.json(),s=m.source_stats
     return [m.source_id,s.capture_precision,s.capture_date,s.source_score,s.vote_count,m.external_reviews.length,
       m.local_stats.rating_count,m.credits.some(c=>c.credit_role==='director'),m.credits.some(c=>c.credit_role==='actor'),!!m.synopsis,m.tags.length]
    })))
   }
   return rows
  },list.map(m=>m.id))
  for(const [sid,prec,date,score,votes,n,local,director,actor,syn,tags] of movies){
   assert(director&&actor&&syn&&tags>0&&!local,sid)
   const h=facts.find(f=>f.source_id===sid).historical
   if(sid==='1292052')assert(prec==='instant'&&n===Number(process.argv[3]??5)&&votes===3372489)
   else assert(prec==='date'&&date===h.snapshot_date&&score===Number(h.score)&&votes===h.votes&&n===0,sid)
  }
  const decoded=await page.evaluate(async manifest=>{
   const ids=Object.keys(manifest)
   for(const id of ids){
    const r=await fetch('/local-posters/'+id+'.webp')
    if(!r.ok||r.headers.get('content-type')!=='image/webp')throw Error('poster '+id+' '+r.status)
    const blob=await r.blob()
    const bitmap=await createImageBitmap(blob)
    if(bitmap.width!==270||bitmap.height<340)throw Error('size '+id)
    bitmap.close()
    const hash=await crypto.subtle.digest('SHA-256',await blob.arrayBuffer())
    if([...new Uint8Array(hash)].map(v=>v.toString(16).padStart(2,'0')).join('')!==manifest[id].sha256)throw Error('hash '+id)
   }
   return ids.length
  },manifest)
  console.log('Edge',b.version(),'GET 250 details + decoded WebP and SHA256',decoded)
  for(const path of ['/local-posters/0.webp','/local-posters/123456789012345678901.webp','/local-posters/%2e%2e%2fdata.webp']){
    assert.equal((await page.request.get(path)).status(),404)
  }
  const film=await get('/movies/'+list.find(m=>m.title==='星际穿越').id)
  assert(film.region && film.runtime)
  assert((await get('/movies?q=Tom%20Hanks')).some(x=>x.title==='阿甘正传'))
  console.log('PASS archive region, runtime and foreign credit')
  const filter='/?match=all&'+film.tags.slice(0,2).map(t=>'tag_id='+t.id).join('&')
  assert(film.tags.length>=2)
  assert((await get('/movies'+filter.slice(1)+'&limit=100')).some(m=>m.id===film.id))
  for(const width of [1366,390]){
   await page.setViewportSize({width,height:900})
   await visit('/')
   assert.equal(await page.locator('.card').count(),15)
   assert.equal(await page.locator('.card img').count(),15)
   await photo('live-home-'+width)
   await visit('/?page=2');assert.equal(await page.locator('.card').count(),15)
   await visit('/?page=17');assert.equal(await page.locator('.card').count(),10)
   await visit(filter);assert(await page.locator('.card').count()>0)
   await visit('/?q=星际穿越');assert.equal(await page.locator('.card').count(),1)
   await visit('/film/'+film.id)
   const body=await page.locator('main').innerText()
   assert(body.includes('历史评分 · 2026-05-14')&&body.includes(film.source_stats.vote_count.toLocaleString()))
   assert.equal(await page.locator('a[href$="/subject/1889243/comments/"]').count(),1)
   assert(await page.locator('.poster img').count()>0)
   await photo('live-detail-'+width)
   console.log('PASS',width,'pages 15/15/10, multi-tag, title, external date, original review link, poster')
  }
  assert.deepEqual(errors,[]);assert.deepEqual(blocked,[])
  console.log('PASS no offsite requests, no JS exceptions')
 }finally{await b.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
