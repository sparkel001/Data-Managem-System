const {chromium}=require('playwright'), assert=require('node:assert/strict')
const origin=process.argv[2],dir='tests/ux_evidence/'
assert(/^http:\/\/127\.0\.0\.1:\d+$/.test(origin))
;(async()=>{
 const browser=await chromium.launch({executablePath:process.env.ND_EDGE})
 try{
 console.log('Edge',browser.version())
 for(const width of [1366,390]){
 const page=await browser.newPage({baseURL:origin,viewport:{width,height:940}})
 const errors=[]
 page.setDefaultTimeout(6000)
 page.on('pageerror',e=>errors.push(e.message))
 await page.route('**/*',r=>{
   if(!r.request().url().startsWith(origin+'/')||r.request().method()!=='GET'){
     errors.push(r.request().method()+' '+r.request().url());return r.abort()
   }
   return r.continue()
 })
 async function check(name){
   await page.evaluate(()=>Promise.all([...document.querySelectorAll('.poster img')].map(i=>i.decode())))
   assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),name)
   await page.screenshot({path:dir+name+'-'+width+'.png',fullPage:name==='home'})
 }
 async function visit(path){
   await page.goto(path,{waitUntil:'networkidle'})
   await page.locator('main[aria-busy=false]').waitFor()
 }
 for(const [q,n] of [['',15],['哈里波特',7]]){
   await visit('/?q='+q)
   await check(q?'search':'home')
   const sizes=await page.locator('.shelf .poster img').evaluateAll(imgs=>imgs.map(i=>{
     const f=i.parentNode.getBoundingClientRect(),b=i.getBoundingClientRect()
     return [f.width,f.height,Math.abs(f.width-b.width)+Math.abs(f.height-b.height),getComputedStyle(i).objectFit,f.x]
   }))
   assert.equal(sizes.length,n)
   for(const [w,h,d,fit] of sizes)assert(w>0&&Math.abs(w*1.5-h)<1&&d<1&&fit==='cover'&&Math.abs(w-sizes[0][0])<1)
   const cols=new Set(sizes.map(a=>a[4])).size
   if(width===1366)assert.equal(cols,5)
   console.log(width,q||'home',sizes.length,cols,sizes[0])
 }
 await visit('/?q=肖申克')
 await page.locator('.card').first().click()
 await page.waitForLoadState('networkidle')
 const poster=page.locator('.summaryGrid>.poster')
 let start
 for(const [phase,toggle] of [['default',''],['expanded','展开简介'],['collapsed','收起简介']]){
   if(toggle)await page.getByRole('button',{name:toggle}).click()
   await page.evaluate(()=>window.scrollTo({top:0,behavior:'instant'}))
   await check(phase)
   const dims=await poster.evaluate(f=>{
     const i=f.querySelector('img'),b=f.getBoundingClientRect()
     return [b.left,b.top+scrollY,b.width,b.height,i.offsetHeight,i.naturalWidth,i.naturalHeight]
   })
   console.log(width,phase,dims,await page.locator('.synopsis').evaluate(e=>e.offsetHeight))
   assert(Math.abs(dims[3]-dims[4])<1&&Math.abs(dims[2]*dims[6]/dims[5]-dims[3])<1)
   start??=dims;assert.deepEqual(dims,start)
 }
 await visit('/login');await check('login')
 await visit('/register');await check('register')
 await page.fill('[name=username]','local_check');await page.fill('[name=nickname]','测试')
 for(const value of ['12345678','abcdefgh','abc12','']){
   await page.fill('[name=password]',value);await page.fill('[name=repeat]',value)
   await page.locator('main button[type=submit]').click()
   await page.waitForFunction(()=>document.querySelector('main [role=alert]').textContent.includes('密码需不少于8位，且同时包含字母和数字。'))
 }
 assert.deepEqual(errors,[])
 console.log('PASS',width)
 await page.close()
 }
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
