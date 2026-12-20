import {api, remember,loginURL} from './api.js'
import {page, params, me, $, row, box, h, btn, link, form, input, go} from './ui.js?v=gov16'
const next=params.get('next')
const dest=next && /^\/(?![\/\\])/.test(next) && new URL(next,location.origin).origin===location.origin ? next:'/'
const suffix=dest==='/'?'':'?next='+encodeURIComponent(dest)
export function account() {
  $('#account').replaceChildren(...(me?[
    link(me.username?.startsWith('demo_')?me.nickname.replace(/^(.+)（演示）$/,'演示·$1'):me.nickname,'/profile','account'),
    btn('退出',async()=>{
      await api('/auth/logout','POST')
      remember(null); go('/','已退出登录')
    },'text')
  ]:[link('登录',page==='register'?'/login'+suffix:loginURL()),link('注册','/register'+suffix,'btn')]))
}
export function credentials() {
  const reg=page==='register'
  const label=(name,el)=>h('label',{},name,el)
  const rule='密码需不少于8位，且同时包含字母和数字。'
  const live=h('small',{'aria-live':'polite',class:'checks'})
  function validate(e){
    const {password,repeat}=e.target.form.elements
    const v=password.value
    live.replaceChildren(...[[Array.from(v).length>=8,'至少8位'],[/[a-zA-Z]/.test(v),'英文字母'],[/[0-9]/.test(v),'数字'],
      [v&&v===repeat.value,'两次输入一致']].map(([ok,t])=>h('span',{class:ok?'met':''},(ok?'✓ ':'○ ')+t)))
  }
  function pass(key,name){
    const field=input(key,key==='repeat'?'再次输入密码':'请输入密码',{
      type:'password','aria-label':name,id:key,required:false,autocomplete:reg?'new-password':'current-password'})
    if(reg)field.addEventListener('input',validate)
    const toggle=h('button',{type:'button',class:'text',click:()=>{
      field.type=field.type==='password'?'text':'password'
      toggle.textContent=field.type==='text'?'隐藏':'显示'
    }},'显示')
    return box('',h('label',{for:key},name),box('passfield',field,toggle))
  }
  const fields=[
    label('用户名',input('username','用户名不能包含空格',{maxlength:64,pattern:'\\S+',autocomplete:'username'})),
    reg&&label('昵称',input('nickname','影友看到的名字',{maxlength:100})),
    pass('password','密码'),reg&&h('small',{class:'muted'},rule),reg&&pass('repeat','确认密码'),reg&&live
  ]
  return box('entry',box('scene'),box('pad',h('img',{class:'loginLogo',src:'/static/images/filmnote.svg',alt:'FilmNote'}),
    h('h1',{},reg?'加入 FilmNote':'欢迎回来'),
    params.has('expired')&&h('p',{},'登录已过期，请重新登录'),
    form(reg?'注册':'登录',fields,async({repeat,...data})=>{
      const length=Array.from(data.password).length
      if(reg){
        if(length<8||length>128||!/[a-zA-Z]/.test(data.password)||!/[0-9]/.test(data.password)) throw Error(rule)
        if(data.password!==repeat)throw Error('两次密码不一致')
        if(!data.nickname.trim())throw Error('昵称不能为空')
        await api('/auth/register','POST',data)
        go('/login'+suffix,'注册成功，请登录')
      }else{
        if(!length)throw Error('请输入密码')
        const result=await api('/auth/login','POST',data)
        remember(result.access_token); go(dest,'登录成功')
      }
    }),
    row(reg?'已经有账号？':'还没有账号？',link(reg?'去登录':'注册账号',(reg?'/login':'/register')+suffix,'strong'))))
}
