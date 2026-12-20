import {suggest} from './features.js?v=gov16'
import {page,me,params,main,$,notice,empty,login,btn,link} from './ui.js?v=gov16'
import {account,credentials} from './auth.js?v=gov16'
import {home,charts,detail} from './catalog.js?v=gov16'
import {pages} from './community.js?v=gov16'

const routes={...pages,home,charts,film:detail,login:credentials,register:credentials}
const privatePages=['profile','records']
window.addEventListener('pageshow',e=>{if(e.persisted) location.reload()})
async function run(){
  try{
    if(me?.error) throw me.error
    account()
    $('input[name=q]').value=params.get('q')||''
    const locked=privatePages.includes(page)&&!me
    const content=locked?empty('登录后即可查看'+document.title.split(' · ')[0],login()):await routes[page]()
    main.replaceChildren(...[content].flat(Infinity).filter(Boolean))
    document.querySelectorAll('form.search,form.find').forEach(suggest)
    if(page==='home'){
      const key='catalog:'+location.search
      main.addEventListener('click',e=>{
        if(e.target.closest('a[href^="/film/"]')){sessionStorage.setItem(key,String(scrollY));sessionStorage.setItem('catalogReturn',location.search)}
      })
      const saved=sessionStorage.getItem(key)
      sessionStorage.removeItem(key)
      if(saved!==null){requestAnimationFrame(()=>scrollTo(0,Number(saved)))}
      else if(location.hash)document.getElementById('library')?.scrollIntoView()
    }else if(location.hash) document.getElementById(location.hash.slice(1))?.scrollIntoView()
    const message=sessionStorage.getItem('nd-notice')
    if(message)notice(message)
    sessionStorage.removeItem('nd-notice')
  }catch(e){
    main.replaceChildren(empty(e.message,btn('重新加载',()=>location.reload()),link('回到首页','/','strong')))
  }finally{main.setAttribute('aria-busy','false')}
}
run()
