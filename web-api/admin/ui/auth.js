import { UserManager, WebStorageStateStore } from 'oidc-client-ts'

const authority='https://cognito-idp.ap-southeast-1.amazonaws.com/ap-southeast-1_X41mcFB2u'
const host='https://agripulse-int-admin-x41mcfb2u.auth.ap-southeast-1.amazoncognito.com'
const client_id='3jidukqv654n7pp83av3t99f2f'
const redirect_uri=location.origin+'/admin'
const manager=new UserManager({
  authority, client_id, redirect_uri, response_type:'code', scope:'openid email',
  metadata:{issuer:authority, authorization_endpoint:host+'/oauth2/authorize',token_endpoint:host+'/oauth2/token'},
  userStore:new WebStorageStateStore({store:sessionStorage}),
  loadUserInfo:false, automaticSilentRenew:false, monitorSession:false
})
export async function session(){
  if(window.self!==window.top) throw Error('Hãy mở trang quản trị trong cửa sổ riêng.')
  if(/[?&](code|error)=/.test(location.search)){
    const url=location.href
    history.replaceState({},'',redirect_uri)
    await manager.signinRedirectCallback(url)
  }
  const user=await manager.getUser()
  if(user && !user.expired) return user
  await manager.removeUser()
}
export function login(){return manager.signinRedirect()}
export async function logout(){
  await manager.removeUser()
  location.replace(host+'/logout?'+new URLSearchParams({client_id,logout_uri:redirect_uri}))
}
export async function api(path,method='GET',body){
  const user=await manager.getUser()
  if(!user||user.expired){await logout(); throw Error('Phiên đã hết hạn.')}
  const res=await fetch('https://8y9p8kn3lb.execute-api.ap-southeast-1.amazonaws.com/'+path,{
    method,cache:'no-store',headers:{Authorization:'Bearer '+user.access_token,...(body?{'Content-Type':'application/json'}:{})},
    body:JSON.stringify(body)
  })
  if(res.status===401){await logout();throw Error('Vui lòng đăng nhập lại.')}
  const data=await res.json()
  if(!res.ok)throw Error(data.error||'Không thể kết nối API. Hãy thử lại.')
  return data
}
