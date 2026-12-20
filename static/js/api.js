// All API paths are same-origin. Keep only the short-lived bearer in tab storage.
const key = 'nd-session'
export const token = () => sessionStorage.getItem(key)
export function remember(value) {
  if (value) sessionStorage.setItem(key, value)
  else sessionStorage.removeItem(key)
}
export function loginURL() {
  return '/login?next=' + encodeURIComponent(location.pathname + location.search)
}
export async function api(path, method='GET', body) {
  const headers = { Accept:'application/json' }
  if (token()) headers.Authorization = 'Bearer ' + token()
  if (body) headers['Content-Type'] = 'application/json'
  let response
  try {
    response = await fetch(path, {method, headers, body:JSON.stringify(body),
      signal:AbortSignal.timeout(15000), cache:'no-store', mode:'same-origin'})
  } catch {
    throw Error('网络连接失败，请检查网络后重试。若已提交，请先刷新核对结果。')
  }
  if (!response.ok) {
    const code = response.status
    if (code === 401 && path !== '/auth/login') {
      remember(null)
      // An expired session can still browse public pages as a guest.
      if(path==='/me' && !['profile','records'].includes(document.body.dataset.page))return null
      location.replace(loginURL() + '&expired=1')
    }
    const errors = {
      401:path==='/auth/login'?'用户名或密码错误':'请重新登录',
      403:'你没有权限执行此操作', 404:'没有找到这条记录',
      409:path==='/auth/register'?'用户名已被使用，请换一个':path.endsWith('/items')?'这部电影已在片单中':'记录已存在，请刷新查看',
      422:'请检查输入的内容和格式'
    }
    throw Object.assign(Error(errors[code] || '服务暂时不可用，请稍后重试'), {code})
  }
  return response.status===204 ? null : response.json()
}
export async function optional(path) {
  try { return await api(path) } catch(e) { if(e.code===404) return null; throw e }
}
export async function all(path) {
  const rows=[]
  while (true) {
    const part=await api(path+(path.includes('?')?'&':'?')+'limit=100&offset='+rows.length)
    rows.push(...part)
    if(part.length<100) return rows
  }
}
