import {statistics} from './features.js?v=gov16'
import {api,all} from './api.js'
import {confirmAction,me,id,params,page,h,box,row,small,btn,link,empty,title,heading,pager,offset,size,moviePoster,film,filmLink,main,stateButtons,statuses,notice,login,form,input,area,person,userLink,date,time,go,tabs} from './ui.js?v=gov16'

const refresh=async()=>main.replaceChildren(...(await pages[page]()).filter(Boolean))
function collectionCover(l){
  const cover=l.preview?moviePoster(l.preview):box('blankCover','空片单')
  return box('album',cover,l.item_count!=null&&h('span',{},l.item_count+' 部'))
}
const listLink=l=>link(box('line',collectionCover(l),box('grow',h('h3',{},l.title),
  l.preview&&small('收录《'+l.preview.title+'》'),l.description&&h('p',{},l.description)),'→'),'/collection/'+l.id)
const panel=(items,tip)=>items.length?box('panel',items):empty(tip)
function line(m,...children){
  return box('line',link(moviePoster(m),'/film/'+m.id),box('grow',filmLink(m),...children))
}
async function reviewFilms(rows,draw){
  const cache=new Map()
  return Promise.all(rows.map(async r=>{
    if(!cache.has(r.movie_id))cache.set(r.movie_id,film(r.movie_id))
    return draw(await cache.get(r.movie_id),r)
  }))
}
async function withFilms(rows,draw){
  const ids=[...new Set(rows.map(r=>r.movie_id))], films=new Map()
  for(let i=0;i<ids.length;i+=100){
    const q=new URLSearchParams({page_size:100})
    ids.slice(i,i+100).forEach(id=>q.append('movie_id',id))
    const {items}=await api('/movies?'+q)
    items.forEach(m=>films.set(m.id,m))
  }
  return Promise.all(rows.filter(r=>films.has(r.movie_id)).map(r=>draw(films.get(r.movie_id),r)))
}
function identity(u,c,...extra){
  return box('identity',box('avatar',Array.from(u.nickname)[0]),box('grow',h('h1',{},u.nickname),
    small((u.username?'@'+u.username+' · ':'')+date(u.created_at)+' 加入'),
    row('关注 '+c.following,'粉丝 '+c.followers)),...extra)
}
export async function profile(){
  const [r,lists,following,followers]=await Promise.all([api('/me/records'),all('/me/lists'),all('/me/following'),all('/me/followers')])
  const contacts=arr=>arr.length?row(arr.map(userLink)):small('暂无影友')
  return [identity(me,{following:following.length,followers:followers.length},link('公开主页','/people/'+me.id,'light')),
    await statistics(),heading('我的评分'),panel(await withFilms(r.ratings,(m,s)=>line(m,row('★ '+s.stars,small(date(s.created_at))))),'还没有评分'),
    heading('我的短评'),panel(await reviewFilms(r.reviews,(m,s)=>line(m,h('p',{},s.content),link('查看与管理','/film/'+m.id+'?offset='+Math.floor(m.reviews.findIndex(v=>v.id===s.id)/size)*size+'#comments','strong'))),'还没有短评'),
    heading('观影记录',link('管理记录 →','/records','strong')),panel(await withFilms(r.statuses,(m,s)=>line(m,small(statuses[s.status]))),'还没有观影标记'),
    heading('我的片单',link('管理片单 →','/collections','strong')),panel(lists.map(listLink),'还没有片单'),
    heading('我的关注'),contacts(following),heading('我的粉丝'),contacts(followers)]
}
export async function records(){
  const r=await api('/me/records')
  return [title('观影记录'),...await Promise.all(Object.entries(statuses).map(async([key,label])=>{
    const items=await withFilms(r.statuses.filter(s=>s.status===key),(m,s)=>line(m,stateButtons(m.id,s.status,refresh)))
    return box('',heading(label+' · '+items.length),panel(items,'还没有标为「'+label+'」的电影'))
  }))]
}
const publicView=!me||params.get('scope')==='public'
const pageArgs='limit='+(size+1)+'&offset='+offset
const kind=['rating','review'].includes(params.get('kind'))?params.get('kind'):'all'
function feedURL(author){
  return '/public/activity?'+pageArgs+(author?'&user_id='+author:'')+(kind==='all'?'':'&kind='+kind)
}
async function feedPanel(feed,publicFeed,author=false){
  const rows=await withFilms(feed.slice(0,size),async(m,a)=>{
    const u=publicFeed?{id:a.actor_id,nickname:a.nickname}:await person(a.actor_id)
    return line(m,row(!author&&userLink(u),a.activity_type==='rating'?'评分 ★ '+a.stars:'发表短评',small(time(a.activity_at))),
      a.content&&h('p',{},a.content))
  })
  return [publicFeed&&tabs({all:'全部',rating:'评分',review:'短评'},'kind',kind),
    panel(rows,publicFeed?'暂无符合条件的公开动态。':'这里还没有动态。可从电影短评进入影友主页并关注。'),
    pager(feed.length>size)]
}
async function people(){
  const path='/users/'+id
  const [user,c,lists,following,feed]=await Promise.all([person(id),api(path+'/counts'),all(path+'/lists'),
    me?all('/me/following'):[],api(feedURL(id))])
  const on=following.some(u=>u.id===id)
  const follow=btn(on?'取消关注':'关注',async()=>{
    if(on&&!await confirmAction('取消关注这位影友？'))return
    await api(path+'/follow',on?'DELETE':'POST')
    await refresh();notice(on?'已取消关注':'已关注')
  },on?'light':'btn')
  return [identity(user,c,!me?login():me.id===id?link('个人中心','/profile','btn'):follow),
    heading('公开片单'),panel(lists.map(listLink),'暂无公开片单'),
    heading('公开动态'),...await feedPanel(feed,true,true)]
}
async function activity(){
  const feed=await api(publicView?feedURL():'/me/activity?'+pageArgs)
  return [title(publicView?'公开动态':'关注动态',publicView?'影友公开发表的评分和短评':'按首次发表时间排列'),
    me&&tabs({following:'关注动态',public:'公开动态'},'scope',publicView?'public':'following'),
    ...await feedPanel(feed,publicView)]
}
const listForm=l=>form(l?'保存片单':'创建片单',[input('title','片单名称',{maxlength:100,value:l?.title||''}),
  area('description','片单简介（可选）',l?.description)],async data=>{
    if(!data.title.trim())throw Error('请填写片单名称')
    if(l){await api('/lists/'+id,'PUT',data);await refresh();notice('片单已更新')}
    else{
      const created=await api('/lists','POST',data)
      go('/collection/'+created.id+(params.has('add')?'?add='+Number(params.get('add')):''),'片单已创建')
    }
  })
async function collections(){
  const scope=me&&tabs({mine:'我的片单',public:'公开片单'},'scope',publicView?'public':'mine')
  if(publicView){
    const lists=await api('/lists?'+pageArgs)
    const entries=lists.slice(0,size).map(l=>box('line',
      link(collectionCover(l),'/collection/'+l.id),
      box('grow',link(h('h3',{},l.title),'/collection/'+l.id,'strong'),
        row(userLink({id:l.user_id,nickname:l.nickname}),small(l.item_count+' 部电影'),small(date(l.created_at))),
        l.description&&h('p',{},l.description),
        l.preview&&row(small('收录'),filmLink(l.preview),l.item_count>1&&small('等'))),
      h('a',{href:'/collection/'+l.id,class:'strong listMore','aria-label':'查看片单 '+l.title},'查看片单 →')))
    return [title('公开片单','从影友的选片和推荐语中发现电影'),scope,
      panel(entries,'暂无公开片单'),pager(lists.length>size)]
  }
  const lists=await all('/me/lists')
  const add=params.has('add')?await film(Number(params.get('add'))):null
  return [title('我的片单',add?'选择一个片单，继续收录《'+add.title+'》':'你的片单可在公开主页浏览'),scope,
    panel(lists.map(l=>add?link(box('line',collectionCover(l),l.title,'＋ 选择'),'/collection/'+l.id+'?add='+add.id):listLink(l)),'还没有片单，先创建一个吧。'),
    heading('新建片单'),listForm()]
}
async function collection(){
  const path='/lists/'+id
  const l=await api(path), own=me?.id===l.user_id
  const owner=await person(l.user_id)
  const remove=btn('删除片单',async()=>{
    if(!await confirmAction('确认删除整个片单及推荐语？电影将保留。'))return
    await api(path,'DELETE');go('/collections','片单已删除')
  },'text danger')
  const items=await withFilms(l.items,(m,r)=>{
    const item=path+'/items/'+m.id
    return line(m,row(small(r.rating_count?'本站 ★ '+Number(r.avg_rating).toFixed(1)+' · '+r.rating_count+' 人':'本站暂无评分'),
      link('查看短评','/film/'+m.id+'#comments','strong')),r.recommendation&&h('p',{},r.recommendation),own&&row(
      h('details',{},h('summary',{},'编辑推荐语'),
        form('保存推荐语',[area('recommendation','推荐语',r.recommendation)],async data=>{
          await api(item,'PATCH',data);await refresh();notice('推荐语已保存')
        })),
      btn('移除电影',async()=>{
        if(!await confirmAction('将这部电影移出片单？'))return
        await api(item,'DELETE');await refresh();notice('已移除电影')
      },'text danger')))
  })
  const result=[title(l.title,l.description),row('创建者',userLink(owner),small(date(l.created_at)),own&&remove),
    own&&h('details',{class:'pad'},h('summary',{},'修改片单'),listForm(l)),
    heading('片单电影 · '+items.length),panel(items,'片单中还没有电影')]
  if(own){
    const movies=await all('/movies')
    const select=h('select',{'aria-label':'选择电影',name:'movie_id',required:true},
      h('option',{value:''},'选择电影'),movies.map(m=>h('option',{value:m.id,selected:m.id===Number(params.get('add'))},m.title+' · '+m.release_year)))
    result.push(heading('收录电影'),form('添加电影',[select,area('recommendation','推荐语（可选）')],async data=>{
      await api(path+'/items','POST',{...data,movie_id:Number(data.movie_id)})
      history.replaceState(null,'',location.pathname)
      await refresh();notice('电影已添加')
    }))
  }
  return result
}
export const pages={profile,records,people,activity,collections,collection}
