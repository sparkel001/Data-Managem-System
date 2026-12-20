import {api} from './api.js'
import {row,box,h,small,link,moviePoster,params,heading} from './ui.js?v=gov16'

export const filters={year_min:'起始年份',year_max:'截止年份',score_min:'最低分',score_max:'最高分'}
export const choices={default:'默认排序',high:'评分从高到低',low:'评分从低到高',new:'上映从新到旧',old:'上映从旧到新',votes:'评价人数最多',title:'电影名称'}
export const active=Object.keys({...filters,sort:1}).filter(k=>params.get(k))
export function advanced(url){
 const form=h('form',{class:'row ranges',action:'/#library'},
   [...params].filter(([k])=>['q','tag_id','match'].includes(k)).map(([name,value])=>h('input',{type:'hidden',name,value})),
   Object.entries(filters).map(([name,label])=>h('label',{},label,h('input',{name,type:'number',value:params.get(name)||'',
   min:name.startsWith('year')?1:0,max:name.startsWith('year')?9999:10,step:name.startsWith('year')?1:0.1}))),
   h('label',{},'排序',h('select',{name:'sort'},Object.entries(choices).map(([value,t])=>h('option',{value,selected:value===params.get('sort')},t)))),
   h('button',{class:'btn'},'应用筛选'),link('清除全部','/#library','light'))
 form.addEventListener('submit',e=>{
   for(const key of ['year','score']){
    const a=form.elements[key+'_min'],b=form.elements[key+'_max']
    if(a.value&&b.value&&+a.value>+b.value){e.preventDefault();b.setCustomValidity('上限不能小于下限');b.reportValidity();return}
   }
   for(const el of form.querySelectorAll('input[type=number]'))el.disabled=!el.value
 })
 return h('details',{class:'advanced',open:active.length>0},
  h('summary',{},'筛选与排序 ',active.map(k=>link((filters[k]?filters[k]+params.get(k):choices[params.get(k)])+' ×',url({[k]:null}),'chip'))),
  small('演示片使用模拟评分，真实片使用历史评分。多选类型默认满足任一，可切换为全部满足。'),form)
}
function item(m){
 return link([moviePoster(m),box('grow',h('b',{},m.title),h('div',{},small([m.release_year,m.source_score&&'★ '+m.source_score,m.reason].filter(Boolean).join(' · '))))],'/film/'+m.id,'line')
}
export function suggest(form){
 const input=form.querySelector('input[type=search]')
 const menu=box('suggestions')
 menu.hidden=true
 menu.setAttribute('aria-live','polite')
 function message(value){
   menu.hidden=false
   menu.replaceChildren(h('p',{class:'searchMessage',role:'status'},value))
   input.setAttribute('aria-expanded','true')
 }
 form.append(menu)
 let serial=0,timer,at=-1
 function close(){
   clearTimeout(timer);serial++;at=-1;menu.hidden=true;menu.replaceChildren()
   input.setAttribute('aria-expanded','false')
 }
 input.addEventListener('input',e=>{
   close()
   const q=input.value.trim(),ticket=serial
   if(!q||e.isComposing)return
   message('正在搜索…')
   timer=setTimeout(async()=>{
     try{
       const query=new URLSearchParams({page_size:6,q})
       for(const field of form.querySelectorAll('input[type=hidden]'))query.append(field.name,field.value)
       const {items}=await api('/movies?'+query)
       if(serial!==ticket||document.activeElement!==input)return
       if(!items.length){message('没有匹配的电影，试试其他片名或影人。');return}
       menu.replaceChildren(...items.map(item));menu.hidden=false
       input.setAttribute('aria-expanded','true')
     }catch{if(ticket===serial)message('搜索建议加载失败，请按回车重新搜索。')}
   },300)
 })
 input.addEventListener('keydown',e=>{
   if(e.isComposing)return
   if(e.key==='Escape')close()
   if(menu.hidden)return
   const links=[...menu.querySelectorAll('a')]
   if(!links.length)return
   if(e.key==='Enter'&&at>=0){e.preventDefault();links[at].click()}
   if(['ArrowUp','ArrowDown'].includes(e.key)){
     e.preventDefault()
     at=(at<0?(e.key==='ArrowUp'?links.length-1:0):(at+(e.key==='ArrowUp'?-1:1)+links.length)%links.length)
     links.forEach((a,i)=>a.classList.toggle('chosen',at===i))
     links[at].scrollIntoView({block:'nearest'})
   }
 })
 document.addEventListener('pointerdown',e=>{if(!form.contains(e.target))close()})
 form.addEventListener('focusout',e=>{if(!form.contains(e.relatedTarget))close()})
}
export function recommendations(rows){
 return box('sheet recommendations',heading('你可能也喜欢'),rows.length?rows.map(item):small('暂无相关电影'))
}
export async function statistics(){
 const s=await api('/me/statistics')
 function bars(rows){
   const max=Math.max(1,...(rows||[]).map(t=>t.n))
   return rows?.length?rows.map(t=>box('metric',t.name,h('meter',{min:0,max,value:t.n,'aria-label':t.name+' '+t.n+' 部',title:t.name+' · '+t.n+' 部'}),String(t.n))):small('暂无记录')
 }
 const total=s.watched+s.watching+s.wanted
 const breakdown=[['看过',s.watched],['在看',s.watching],['想看',s.wanted]]
 return box('sheet stats',heading('观影统计'),
  total>0&&box('watchChart',row(h('b',{},'共标记 '+total+' 部'),...breakdown.map(([name,n])=>small(name+' '+Math.round(n*100/total)+'%'))),
    h('div',{class:'watchTrack'},breakdown.map(([name,n])=>h('div',{},
      small(name+' · '+n+' 部'),h('progress',{max:total,value:n,'aria-label':name+' '+n+' 部'}))))),

  box('row',Object.entries({watched:'看过',wanted:'想看',watching:'在看',rated:'已评分',reviewed:'短评',lists:'片单',mean:'均分'}).map(([k,v])=>h('span',{},v+' ',h('b',{},s[k]??'暂无')))),
  box('statgrid',box('',h('h3',{},'评分分布'),bars([5,4,3,2,1].map(i=>({name:i+' 星',n:s.stars?.[i]||0})))),
    box('',h('h3',{},'已看类型偏好'),bars(s.genres),small('每部影片可计入多个类型')),
    box('',h('h3',{},'标记月份'),bars(s.months?.slice().reverse()),small('按当前状态最后更新时间统计，非实际观影日期'))),
  h('h3',{},'我的高分电影'),s.favorites?.map(m=>link(m.title+' ★ '+m.stars,'/film/'+m.id,'chip'))||small('暂无四星及以上评分'))
}
