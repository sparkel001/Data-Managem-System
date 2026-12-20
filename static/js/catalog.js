import {advanced,active,recommendations} from './features.js?v=gov16'
import {api,optional,all,loginURL} from './api.js'
import {confirmAction,id,params,me,h,box,row,small,btn,link,title,heading,empty,query,tabs,pager,offset,size,moviePoster,film,filmLink,main,stateButtons,notice,login,form,area,person,userLink,date,time} from './ui.js?v=gov16'

const score=s=>s==null?'暂无评分':Number(s).toFixed(1)
const star=s=>h('strong',{class:'score'},'★ '+score(s))
const tags=m=>m.tags.map(t=>link(t.name,'/?tag_id='+t.id+'#library','chip'))
const crew=(m,role)=>m.credits.filter(c=>c.credit_role===role).map(c=>c.name).join(' / ')||'暂无资料'
const local=s=>s.rating_count?row(star(s.avg_rating),small('本站 · '+s.rating_count+' 人')):small('本站暂无评分')
async function highlights(){
  const [hot,news]=await Promise.all([api('/rankings?sort=count&limit=3'),api('/public/activity?limit=3')])
  if(!hot.length&&!news.length)return null
  const ids=new Set([...hot,...news].map(x=>x.movie_id))
  const args=new URLSearchParams({page_size:6})
  ids.forEach(mid=>args.append('movie_id',mid))
  const {items}=await api('/movies?'+args)
  const byId=new Map(items.map(m=>[m.id,m]))
  return box('discoverGrid',
    hot.length>0&&box('sheet',row(h('h2',{},'热门电影'),small('本站评分人数'+demoPolicy),link('看榜单 →','/charts?sort=count','strong')),
      box('hotFilms',hot.map((s,i)=>{
        const m=byId.get(s.movie_id)
        return m&&link([moviePoster(m),h('b',{},m.title),small('★ '+score(s.avg_rating)+' · '+s.rating_count+' 人')],'/film/'+m.id)
      }))),
    news.length>0&&box('sheet',row(h('h2',{},'最新动态'),link('全部动态 →','/activity?scope=public','strong')),
      news.map(a=>{
        const m=byId.get(a.movie_id)
        return m&&box('newsItem',row(userLink({id:a.actor_id,nickname:a.nickname}),
          small(a.activity_type==='rating'?'评分 ★ '+a.stars:'发表短评'),filmLink(m)),
          a.content&&h('p',{},a.content),small(time(a.activity_at)))
      })))
}
export async function home(){
  const q=params.get('q')||'', ids=[...new Set(params.getAll('tag_id'))], match=params.get('match')||'any'
  const p=new URLSearchParams({q,match,page_size:15,page:params.get('page')||Math.floor(offset/15)+1})
  active.forEach(k=>p.set(k,params.get(k)))
  ids.forEach(v=>p.append('tag_id',v))
  const [data,genres]=await Promise.all([api('/movies?'+p),api('/tags')])
  const {items,page,pages,total}=data
  const url=changes=>query({page:null,...changes})+'#library'
  const selected=t=>ids.includes(String(t.id))
  const tag=(t,mode='multi')=>{
    const key=String(t.id),on=selected(t)
    const next=mode==='single'?[key]:on?ids.filter(v=>v!==key):[...ids,key]
    return h('a',{href:url({tag_id:next}),class:'pill'+(on?' on':''),title:t.name+" · "+t.movie_count+" 部"},mode==='hash'?'# ':'',t.name)
  }
  const order=['剧情','犯罪','科幻','爱情','喜剧']
  genres.sort((a,b)=>(order.indexOf(a.name)+1||100)-(order.indexOf(b.name)+1||100))
  const hot=genres.slice(5).filter(t=>t.movie_count>0).sort((a,b)=>b.movie_count-a.movie_count).slice(0,5)
  const search=document.querySelector('form.search')
  const hidden=()=>[...active.map(name=>h('input',{name,value:params.get(name),type:'hidden'})),...ids.map(v=>h('input',{type:'hidden',name:'tag_id',value:v})),h('input',{type:'hidden',name:'match',value:match})]
  search.append(...hidden())
  const hero=box('explore',box('vista',
    box('intro',box('kicker','FilmNote'),h('h1',{},'探索电影世界'),
    h('p',{},'发现好电影，记录观影足迹，遇见志同道合的影友。'),
    h('form',{class:'find',action:'/',role:'search'},hidden(),search.querySelector('svg').cloneNode(true),
      h('input',{type:'search',value:q,name:'q',maxlength:200,placeholder:'搜索电影…','aria-label':'搜索电影'}),
      h('button',{type:'submit'},'搜索'))),
    h('img',{class:'stills',src:'/static/images/stills.svg',alt:''})),
    box('strips',box('cats',h('b',{},'分类'),genres.slice(0,5).map(t=>tag(t)),
      genres.length>5&&h('details',{},h('summary',{class:'pill'},'更多 ⌄'),box('choices',genres.slice(5).map(t=>tag(t))))),
      hot.length>0&&box('hot',h('b',{title:'按分类外其他标签的收录电影数量排序'},'热门标签'),hot.map(t=>tag(t,'hash')))))
  const cards=items.map(m=>link(box('card',moviePoster(m),box('facts',h('h3',{title:m.title},m.title),
    small([m.release_year,m.genres[0]].filter(Boolean).join(' · ')),
    h('b',{title:'豆瓣历史评分'},h('span',{},'★ '),score(m.source_score)))), '/film/'+m.id))
  function number(n,t){
    if(n<1||n>pages)return h('button',{disabled:true},t)
    return h('a',{href:url({page:n}),'aria-current':n===page?'page':null},t)
  }
  const numbers=[]
  for(let i=1;i<=pages;i++){
    if(i===1||i===pages||Math.abs(i-page)<=1||(page<=3&&i<=4)||(page>=pages-2&&i>=pages-3))
      numbers.push(number(i,i))
    else if(numbers.at(-1)!=='…')numbers.push('…')
  }
  const featured=!q&&!ids.length&&!active.length&&page===1&&!offset
    ?await highlights().catch(()=>row(small('热门与动态暂时无法加载'),btn('重试',()=>location.reload()))):null
  return [hero,featured,h('section',{id:'library'},box('browse',h('h2',{},'浏览电影'),
    box('quick',link('全部',url({tag_id:null,match:null}),'pill'+(ids.length?'':' on')),genres.slice(0,4).map(t=>tag(t,'single')))),
    advanced(url),
    (ids.length||q)?box('row applied',q&&link(q+' ×',url({q:null}),'chip'),genres.filter(selected).map(t=>tag(t)),ids.length>1&&['any','all'].map(v=>link(v==='any'?'任一标签':'全部满足',url({match:v}),'pill'+(match===v?' on':''))),small(total+' 部'),link('清除全部','/#library','chip')):null,
    items.length?box('shelf',cards):empty('没有匹配的电影',small('试试缩短关键词，或换用导演、演员名搜索。'),link('清除筛选','/','btn')),
    pages>0&&box('digits',number(page-1,'« 上一页'),numbers,number(page+1,'下一页 »')),
    h('p',{class:'tally'},total+' 部电影 · 每页 15 部'))]
}
const demoRatings=document.body.dataset.demoRatings
const demoPolicy=demoRatings==='1'?' · 含演示账号的模拟评分':demoRatings==='0'?'':' · 模拟评分也计入榜单'
export async function charts(){
  const sort=params.get('sort')||'average'
  const category=params.get('tag_id')
  const args=new URLSearchParams({sort,limit:size+1,offset})
  if(category)args.set('tag_id',category)
  const [ranked,genres]=await Promise.all([api('/rankings?'+args),api('/tags')])
  const filter=h('select',{'aria-label':'电影类型',change:e=>location.assign(query({tag_id:e.target.value||null}))},
    h('option',{value:''},'全部类型'),genres.map(t=>h('option',{value:t.id,selected:String(t.id)===category},t.name)))
  const items=await Promise.all(ranked.slice(0,size).map(async(s,i)=>{
    const m=await film(s.movie_id)
    return link(box('line',h('b',{class:'rank'},String(offset+i+1).padStart(2,'0')),moviePoster(m),
      box('grow',h('h3',{},m.title),small(m.release_year)),local(s)),'/film/'+m.id)
  }))
  return [title('电影排行榜','本站用户评分 · 五星制'+demoPolicy),row(h('label',{class:'row'},'电影类型',filter),tabs({average:'平均分',count:'评分人数'},'sort',sort)),
    items.length?box('panel',items):empty(category?'该类型暂无本站评分。':'暂无上榜电影，有本站评分后才会入榜。',category&&link('查看全部类型',query({tag_id:null}),'light'),link('浏览电影','/','btn')),pager(ranked.length>size)]
}
function icon(key){
  const ns='http://www.w3.org/2000/svg'
  const svg=document.createElementNS(ns,'svg'), use=document.createElementNS(ns,'use')
  svg.setAttribute('class','icon')
  svg.setAttribute('aria-hidden','true')
  use.setAttribute('href','#i-'+key)
  svg.append(use)
  return svg
}
function distribution(s){
  return box('distribution',row(h('h3',{},'评分分布'),small(s.rating_count+' 人')),
    [5,4,3,2,1].map(i=>{
      const n=s['star_'+i+'_count']
      return box('dist',i,h('span',{class:'gold'},'★'),h('meter',{min:0,max:s.rating_count||1,value:n,'aria-label':i+' 星 '+n+' 人'}),
        h('span',{title:n+' 人'},s.rating_count?(100*n/s.rating_count).toFixed(1)+'%':'0%'),small(n+' 人'))
    }))
}
const addURL=()=>me?'/collections?add='+id:'/login?next='+encodeURIComponent('/collections?add='+id)
function addButton(short=false){
  return link([icon('bookmark'),'加入片单'],addURL(),short?'light':'btn wide')
}
function synopsis(text){
  const paragraph=h('p',{class:'plot'},text)
  const wrapper=box('synopsis',paragraph)
  requestAnimationFrame(()=>{
    if(paragraph.scrollHeight>paragraph.clientHeight+1){
      const toggle=btn('展开简介',()=>{
        const expanded=paragraph.classList.toggle('expanded')
        toggle.textContent=expanded?'收起简介':'展开简介'
        toggle.setAttribute('aria-expanded',String(expanded))
      },'text',{'aria-expanded':'false'})
      wrapper.append(toggle)
    }
  })
  return wrapper
}
function snapshotLabel(src){
  if(!src)return ''
  const value=({date:src.capture_date,year:src.capture_year,
    range:src.capture_date+' 至 '+src.capture_end,
    instant:src.captured_at?.slice(0,10),unknown:'采集时间未知'})[src.capture_precision]
  return '历史评分 · '+(value||'采集时间未知')
}
function summary(m,s){
  const src=m.source_stats
  return box('facts',box('label','★  FilmNote 精选'),h('h1',{},m.title),
    m.region&&small([m.region,m.runtime].filter(Boolean).join(" · ")),
    m.original_title&&small(['原名：',h('em',{},m.original_title)]),
    row(m.release_year,tags(m)),synopsis(m.synopsis),
    box('credit',icon('media'),h('b',{},'导演'),crew(m,'director')),
    box('credit',icon('activity'),h('b',{},'演员'),box('',crew(m,'actor').split(' / ').slice(0,4).join('、'),
      m.credits.filter(c=>c.credit_role==='actor').length>4&&link(' 查看全部','#cast','strong'))),
    box('duo',box('',h('b',{},'豆瓣评分'),src&&small(snapshotLabel(src)),row(star(src?.source_score),small('/ 10')),small(src?src.vote_count.toLocaleString()+' 人评价':'暂无记录')),
      box('',h('b',{},'本站评分'),demoRatings==='1'?small('（含模拟评分）'):demoRatings===undefined&&s.rating_count>0&&small('（模拟评分也计入）'),row(star(s.avg_rating),small('/ 5')),small(s.rating_count+' 人 · '+m.reviews.length+' 条短评'))))
}
function toolbar(m){
  const share=async()=>{
    const url=location.origin+'/film/'+id
    if(navigator.share) {
      try{await navigator.share({title:m.title,url});return}catch(e){if(e.name==='AbortError')return}
    }
    try{await navigator.clipboard.writeText(url);notice('链接已复制')}catch{prompt('复制电影链接',url)}
  }
  return box('toolbar',link([icon('back'),'返回发现页'],'/'+(sessionStorage.getItem('catalogReturn')||''),'back'),
    row(btn([icon('share'),'分享'],share),addButton(true),
      h('details',{class:'more'},h('summary',{'aria-label':'更多操作'},'•••'),
        box('menu',link('查看演职人员','#cast'),link('查找同类电影','#related'),link('电影排行榜','/charts')))))
}
async function controls(path,s){
  if(!me)return ratingBox(null,null,n=>location.assign(loginURL()),s)
  const records=await api('/me/records')
  const hasMovie=r=>r.movie_id===id
  const [status,rating]=await Promise.all([
    records.statuses.some(hasMovie)?optional(path+'/status'):null,
    records.ratings.some(hasMovie)?optional(path+'/rating'):null
  ])
  const rate=async n=>{
    await api(path+'/rating',rating?'PUT':'POST',{stars:n})
    await refresh();notice('已评 '+n+' 星')
  }
  return ratingBox(status,rating,rate,s)
}
function ratingBox(status,rating,rate,s){
  return box('sheet personal',h('h3',{},'为这部电影评分'),
    box('row between',box('stars',[1,2,3,4,5].map(n=>btn(n<=rating?.stars?'★':'☆',()=>rate(n),n<=rating?.stars?'on':'',{'aria-label':n+' 星','aria-pressed':String(n===rating?.stars)}))),
      box('value',rating?rating.stars.toFixed(1):'—')),
    rating&&btn('删除评分',async()=>{
      if(!await confirmAction('删除你的评分？'))return
      await api('/movies/'+id+'/rating','DELETE');await refresh();notice('评分已删除')
    },'text danger'),
    h('hr'),row(icon('records'),h('h3',{},'观看状态')),
    me?stateButtons(id,status?.status,refresh):row(...['想看','在看','看过'].map(t=>link(t,loginURL(),'chip'))),
    addButton(),h('hr'),distribution(s))
}
function editor(r){
  return form(r?'保存短评':'发表短评',[area('content','写下你的观影感受…',r?.content,true),
    r&&btn('取消',refresh,'text')],async({content})=>{
      if(!content.trim())throw Error('短评不能为空')
      await api(r?'/reviews/'+r.id:'/movies/'+id+'/reviews',r?'PATCH':'POST',{content})
      if(!r&&offset) {location.assign('/film/'+id+'#comments');return}
      await refresh();notice(r?'短评已更新':'已发表短评')
    })
}
async function comment(r,liked){
  const u=await person(r.user_id), path='/reviews/'+r.id
  const node=box('review',row(avatar(u.nickname),userLink(u),small(time(r.created_at))),h('p',{},r.content))
  if(me?.id===u.id){
    node.append(row(small('有用 '+r.like_count),btn('编辑',()=>node.replaceChildren(editor(r)),'text'),
      btn('删除短评',async()=>{
        if(!await confirmAction('删除短评及其点赞？'))return
        await api(path,'DELETE');await refresh();notice('短评已删除')
      },'text danger')))
  }else if(me){
    const likeButton=(on,count)=>btn((on?'取消点赞 ':'有用 ')+count,async()=>{
      await api(path+'/likes',on?'DELETE':'POST')
      const result=await api(path+'/likes')
      node.lastChild.replaceWith(likeButton(!on,result.like_count))
      notice(on?'已取消点赞':'已点赞')
    },on?'chip selected':'chip')
    node.append(likeButton(liked.includes(r.id),r.like_count))
  }else node.append(small('有用 '+r.like_count))
  return node
}
export async function detail(){
  const path='/movies/'+id
  const [m,s,reviews,liked]=await Promise.all([film(id),api(path+'/stats'),
    api(path+'/reviews?limit='+(size+1)+'&offset='+offset),me?api('/me/liked-reviews?movie_id='+id):[]])
  document.title=m.title+' · FilmNote'
  const comments=await Promise.all(reviews.slice(0,size).map(r=>comment(r,liked)))
  const [personal,similar]=await Promise.all([controls(path,s),api(path+'/similar')])
  return [toolbar(m),box('summaryGrid',moviePoster(m,true),summary(m,s),personal),tabsPanel(m,comments,reviews.length>size,similar)]
}
const avatar=name=>box('mini',Array.from(name||'影')[0])
function tabsPanel(m,comments,more,similar){
  const root=box(''), body=box('tabBody')
  const labels={overview:'概览',comments:'短评',cast:'演职人员',media:'海报',collections:'片单',related:'相关推荐'}
  const symbols=['overview','reviews','activity','media','collections','related']
  const links=Object.entries(labels).map(([key,label],i)=>link([icon(symbols[i]),label],'#'+key))
  root.append(box('tabBar',links),body)
  const external=()=>box('sheet outside',heading('外部示例短评',small('豆瓣')),
    m.external_reviews.length?m.external_reviews.map(r=>box('review',row(avatar(r.author_name),h('b',{},r.author_name||'作者未提供'),small('豆瓣 · '+(r.published_raw||date(r.published_at)||'时间未知'))),h('p',{},r.content))):(/^[1-9]\d*$/.test(m.source_id)?h('a',{href:'https://movie.douban.com/subject/'+m.source_id+'/comments/',target:'_blank',rel:'noopener noreferrer',class:'strong'},'前往豆瓣查看原站短评 ↗'):empty('暂无外部短评')))
  const localReviews=()=>{
    const compose=me?editor():login()
    return box('sheet inside',heading('FilmNote 用户短评 · '+m.reviews.length,me?btn('写短评',()=>compose.querySelector('textarea').focus(),'btn'):link('写短评',loginURL(),'btn')),
      me&&compose,comments.length?comments:empty('本页暂无本站短评'),pager(more,'#comments'))
  }
  const related=()=>recommendations(similar)
  let seq=0
  async function show(){
    const n=++seq
    const key=Object.hasOwn(labels,location.hash.slice(1))?location.hash.slice(1):'overview'
    links.forEach(a=>a.setAttribute('aria-current',String(a.hash==='#'+key)))
    body.className='tabBody '+key
    const views={
      overview:()=>[external(),localReviews(),related()],
      comments:()=>[localReviews(),external()],
      cast:()=>[box('sheet',heading('演职人员'),m.credits.map(c=>box('line',avatar(c.name),c.name,small(c.credit_role==='director'?'导演':'演员'))))],
      media:()=>[box('sheet mediaView',heading('海报'),moviePoster(m,true),small('本地海报不可用时展示原创占位封面'))],
      related:()=>[related()]
    }
    if(key==='collections'){
      body.replaceChildren(box('sk banner'))
      try{
        const found=await all('/lists?movie_id='+id)
        if(n!==seq)return
        const mine=me&&found.filter(l=>l.user_id===me.id)
        const links=found.map(l=>box('line',box('grow',link(l.title,'/collection/'+l.id,'strong'),
          row(userLink({id:l.user_id,nickname:l.nickname}),small(l.item_count+' 部电影')))))
        body.replaceChildren(...[
          me&&box('sheet',heading('已收录的个人片单'),mine.length?mine.map(l=>link(l.title,'/collection/'+l.id,'chip')):empty('尚未收录'),addButton()),
          box('sheet',heading('收录本片的公开片单'),links.length?links:empty('暂无公开片单收录本片'))
        ].filter(Boolean))
      }catch(e){if(n===seq)body.replaceChildren(empty(e.message,btn('重试',show)))}
    }else body.replaceChildren(...views[key]())
  }
  window.onhashchange=()=>{show();root.scrollIntoView({block:'start'})}
  show()
  return root
}
async function refresh(){main.replaceChildren(...await detail())}
