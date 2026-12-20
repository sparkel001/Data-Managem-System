import {api, token, loginURL} from './api.js'
export const page=document.body.dataset.page, id=Number(document.body.dataset.id)
export const params=new URLSearchParams(location.search)
export const me=token()?await api('/me').catch(e=>({error:e})):null
export const statuses={want_to_watch:'想看', watching:'在看', watched:'看过'}
export const date=t=>t?new Date(t).toLocaleDateString('zh-CN'):''
export const time=t=>new Date(t).toLocaleString('zh-CN',{hour12:false})
export const main=document.querySelector('main')
export const $=s=>document.querySelector(s)
export const offset=Math.min(100000000,Math.max(0,parseInt(params.get('offset'))||0))
export const size=12
export function h(tag, attrs={}, ...children) {
  const n=document.createElement(tag)
  for(const [k,v] of Object.entries(attrs)){
    if(v==null || v===false) continue
    if(typeof v==='function') n.addEventListener(k,v)
    else n.setAttribute(k,v)
  }
  n.append(...children.flat(Infinity).filter(c=>c!=null && c!==false))
  return n
}
export const box=(cls,...kids)=>h('div',{class:cls},...kids)
export const row=(...kids)=>box('row',...kids.flat(Infinity).map(c=>['number','string'].includes(typeof c)?h('span',{},c):c))
export const small=t=>h('span',{class:'muted'},t)
export const link=(text,href,cls='')=>h('a',{href,class:cls},text)
export const filmLink=m=>link(m.title,'/film/'+m.id,'strong')
export const userLink=u=>link(u.nickname,'/people/'+u.id,'strong')
export const empty=(text,...more)=>box('empty',h('p',{},text),...more)
export const title=(t,tip)=>box('title',h('h1',{},t),tip&&small(tip))
export const heading=(t,...extras)=>box('row between heading',h('h2',{},t),...extras)
export const login=()=>link('登录后参与',''+loginURL(),'btn')
export function notice(message,bad=false) {
  const el=$('#notice')
  el.textContent=message
  el.className=bad?'error':''
  clearTimeout(notice.timer)
  notice.timer=setTimeout(()=>el.textContent='',4000)
}
let busy=false
export async function guard(node,task) {
  if(busy) return
  busy=true
  const buttons=node.tagName==='FORM'?[...node.querySelectorAll('button')]:[node]
  buttons.forEach(b=>b.disabled=true)
  node.setAttribute('aria-busy','true')
  const error=node.querySelector('[role=alert]')
  if(error) error.textContent=''
  try { await task() } catch(e) {
    if(error) error.textContent=e.message
    else notice(e.message,true)
    if(e.message.includes('网络')||e.code>=500){const retry=btn('重新加载',()=>location.reload());$('#notice').append(retry)}
  } finally {
    busy=false
    buttons.forEach(b=>b.disabled=false)
    node.removeAttribute('aria-busy')
  }
}
export function btn(label,fn,cls='light',attrs={}) {
  return h('button',{type:'button',class:cls,...attrs,click:e=>guard(e.currentTarget,fn)},label)
}
export function form(label,fields,fn,cls='form') {
  const el=h('form',{class:cls,method:'post',submit:e=>{
    e.preventDefault()
    guard(el,()=>fn(Object.fromEntries(new FormData(el)),el))
  }},fields,h('p',{role:'alert'}),h('button',{class:'btn',type:'submit'},label))
  return el
}
export function input(name,placeholder,opts={}) {
  return h('input',{name,placeholder,'aria-label':placeholder,required:true,...opts})
}
export const area=(name,label,value='',required=false)=>h('textarea',{name,placeholder:label,
  'aria-label':label,maxlength:2000,required},value||'')
export function moviePoster(m,detail=false) {
  const frame=box('poster',box('cover tone'+(Number(m.id||0)%6),h('b',{},m.title),h('span',{},m.release_year)))
  // A saved remote reference is never fetched. Resolve the movie key locally.
  const url=/^[1-9]\d*$/.test(m.source_id) && m.poster_url
    ? '/local-posters/'+m.source_id+'.webp' : m.poster_url
  if(/^\/local-posters\/[1-9]\d*\.webp$/.test(url)) {
    const img=h('img',{alt:m.title+' 海报',referrerpolicy:'no-referrer',error:()=>{
      if(img.src.endsWith('?size=detail'))img.src=url
      else img.remove()
    }})
    img.addEventListener('load',()=>frame.classList.remove('loading'))
    img.addEventListener('error',()=>frame.classList.remove('loading'))
    frame.classList.add('loading')
    img.src=detail?url+"?size=detail":url
    frame.append(img)
  }
  return frame
}
export const film=m=>api('/movies/'+m)
export const person=u=>api('/users/'+u)
export function query(changes) {
  const p=new URLSearchParams(params)
  p.delete('offset')
  for(const [k,v] of Object.entries(changes)){
    p.delete(k)
    if(v!=null) for(const item of [v].flat()) p.append(k,item)
  }
  return location.pathname+'?'+p
}
export function pager(more,hash='') {
  return box('row pager',offset?link('← 上一页',query({offset:Math.max(0,offset-size)})+hash,'light'):null,
    small('第 '+(Math.floor(offset/size)+1)+' 页'),more?link('下一页 →',query({offset:offset+size})+hash,'light'):null)
}
export function tabs(options,key,current) {
  return row(...Object.entries(options).map(([k,v])=>link(v,query({[key]:k}),current===k?'chip selected':'chip')))
}
export function stateButtons(m,current,refresh) {
  const path='/movies/'+m+'/status'
  return row(...Object.entries(statuses).map(([k,label])=>btn(label,async()=>{
    if(current===k) return
    await api(path,'PUT',{status:k}); await refresh(); notice('已标记为「'+label+'」')
  },k===current?'selected chip':'chip',{'aria-pressed':String(k===current)})),
    current&&btn('取消标记',async()=>{
      if(!await confirmAction('取消这部电影的观影标记？'))return
      await api(path,'DELETE'); await refresh(); notice('标记已取消')
    },'text'))
}
export function go(path,message) {
  if(message) sessionStorage.setItem('nd-notice',message)
  location.assign(path)
}

export function confirmAction(message) {
  const dialog=h('dialog',{'aria-label':'确认操作'},
    h('p',{},message),
    h('form',{method:'dialog',class:'row'},
      h('button',{class:'light',value:'cancel',autofocus:true},'取消'),
      h('button',{class:'light danger',value:'ok'},'确认')))
  document.body.append(dialog)
  return new Promise(resolve=>{
    dialog.addEventListener('close',()=>{dialog.remove();resolve(dialog.returnValue==='ok')},{once:true})
    dialog.showModal()
  })
}

// Localize native validation bubbles without changing server constraints.
document.addEventListener('invalid',event=>{
  const field=event.target
  if(!field.setCustomValidity)return
  field.setCustomValidity(field.validity.valueMissing?'请填写此项':
    field.name==='username'?'用户名不能包含空格':'请检查输入的内容和格式')
},true)
for(const type of ['input','change']){
  document.addEventListener(type,event=>event.target.setCustomValidity?.(''),true)
}
