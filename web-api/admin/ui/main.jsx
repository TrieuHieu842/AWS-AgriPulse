import React,{useEffect,useState,useRef} from 'react'
import {createRoot} from 'react-dom/client'
import {Sprout,ArrowRight,ArrowLeft,Users,History,Activity,LogOut,Plus,RefreshCw,Mail,Search,Pencil,Trash2,X,ShieldCheck,Pause,Play} from 'lucide-react'
import {api,session,login,logout} from './auth'
import './style.css'

const areas={'dl-bmt':'Buôn Ma Thuột','dl-bh':'Buôn Hồ','dn-gn':'Gia Nghĩa','ld-dl':'Di Linh','gl-pl':'Pleiku'}
const pages=['Người nhận','Lịch sử gửi','Hệ thống']
const money=n=>Number(n).toLocaleString('vi-VN')+' đ/kg'
const fieldOptions=Object.entries(areas).map(([id,label])=><option key={id} value={id}>{label}</option>)
const blank={region:'dl-bmt',email:'',threshold:'',direction:'',active:true,consent:false}
function Brand(){return <strong className="logo"><Sprout/>AgriPulse</strong>}
function Login({error}){
  const [msg,set]=useState(error)
  return <main className="gate"><div className="picture"><Brand/></div><section>
    <div className="seal"><ShieldCheck size={27}/></div>
    <small>AGRIPULSE ROBUSTA</small><h1>Quản trị thông báo</h1>
    <p>Quản lý người nhận, đặt ngưỡng cảnh báo giá và theo dõi các bản tin đã gửi.</p>
    <button className="primary enter" onClick={()=>login().catch(()=>set('Không thể đăng nhập. Hãy bật lưu trữ phiên và thử lại.'))}>Đăng nhập với Cognito <ArrowRight/></button>
    {msg&&<p role="alert">{msg}</p>}
    <p className="hint">Dành cho tài khoản quản trị đã được mời.</p>
    <a href="/"><ArrowLeft/>Về trang theo dõi canh tác</a>
  </section></main>
}

function Editor({row,close,done}){
  const [form,set]=useState({...row,oldRegion:row.region})
  const [note,notify]=useState(''),[busy,wait]=useState(false),[status,mark]=useState('')
  const ref=useRef(null)
  useEffect(()=>{ref.current.showModal()},[])
  const change=(key,value)=>{set({...form,[key]:value});notify('')}
  async function perform(job){
    wait(true);notify('')
    try{await job()}catch(e){notify(e.message)}finally{wait(false)}
  }
  function verify(send){
    if(!form.email||!ref.current.querySelector('input[type=email]').reportValidity())return
    if(send&&!confirm('Gửi thư xác minh Amazon SES tới '+form.email+'?'))return
    perform(async()=>{
      const r=await api('verification','POST',{email:form.email,send,consent:form.consent})
      mark(({SUCCESS:'Đã xác minh',NONE:'Chưa có trong SES',PENDING:'Đang chờ người nhận mở liên kết trong email',FAILED:'Xác minh thất bại. Kiểm tra trong Amazon SES.'})[r.state]||r.state)
    })
  }
  function submit(e){
    e.preventDefault()
    perform(async()=>{
      await api('subscriptions',row.id?'PUT':'POST',{...form,threshold:Number(form.threshold)})
      done('Đã lưu đăng ký của '+form.email)
    })
  }
  return <dialog ref={ref} onCancel={e=>{e.preventDefault();if(!busy)close()}}>
    <form onSubmit={submit}><fieldset disabled={busy}>
    <div className="line"><h2>{row.id?'Sửa đăng ký':'Thêm người nhận'}</h2><button type="button" aria-label="Đóng" onClick={close}><X/></button></div>
    <label>Email người nhận<input type="email" required maxLength={254} value={form.email} placeholder="ten@example.com" onChange={e=>{mark('');notify('');set({...form,email:e.target.value,consent:false})}}/></label>
    <label>Điểm thời tiết<select value={form.region} onChange={e=>change('region',e.target.value)}>{fieldOptions}</select></label>
    <p className="hint">Mỗi đăng ký nhận bản tin lúc 06:30 và các đính chính của một điểm. Thêm đăng ký khác để theo dõi nhiều điểm.</p>
    <label>Cảnh báo giá<select value={form.direction} onChange={e=>change('direction',e.target.value)}>
      <option value="">Không nhận cảnh báo giá</option><option value="ABOVE">Khi giá tăng đến ngưỡng</option><option value="BELOW">Khi giá giảm đến ngưỡng</option></select></label>
    {form.direction&&<label>Ngưỡng giá (đồng/kg)<input type="number" min="1" max="1000000000" required value={form.threshold} onChange={e=>change('threshold',e.target.value)}/></label>}
    <label className="check"><input type="checkbox" checked={form.consent} required onChange={e=>change('consent',e.target.checked)}/>Người nhận đã đồng ý nhận email.</label>
    <div className="verify"><div className="tools"><button type="button" onClick={()=>verify(false)}>Kiểm tra SES</button><button type="button" disabled={!form.consent} onClick={()=>verify(true)}><Mail/>Gửi thư xác minh</button></div>
    <p aria-live="polite">{status||'Trong SES Sandbox, email cần được xác minh trước khi bật gửi.'}</p></div>
    <label className="check"><input type="checkbox" checked={form.active} onChange={e=>change('active',e.target.checked)}/>Bật gửi thông báo</label>
    {note&&<p role="alert">{note}</p>}
    <div className="tools end"><button type="button" onClick={close}>Hủy</button><button className="primary">{busy?'Đang xử lý…':'Lưu đăng ký'}</button></div>
    </fieldset></form></dialog>
}
function Health({data}){
  const {ses,alarms}=data
  return <><div className="stats">{[['Bản tin 06:30',data.digest],['Cập nhật 15 phút',data.tick],['Nhận tin SQS',data.worker],['Amazon SES',ses?.SendingEnabled?(ses.ProductionAccessEnabled?'Production':'Sandbox'):ses?'Tắt':null]].map(([k,v])=><article key={k}>{k}<b>{v?.toUpperCase()==='ENABLED'?'Đang bật':v||'Chưa rõ'}</b></article>)}</div>
  {ses&&<p>SES đã nhận {ses.SendQuota.SentLast24Hours} / {ses.SendQuota.Max24HourSend} lượt gửi trong 24 giờ.</p>}
  <h2>CloudWatch</h2>{alarms?.map(a=><div key={a.name} className="line alarm">{a.name}<span className={a.state==='OK'?'good':'warn'}>{a.state}</span></div>)||'Chưa đọc được cảnh báo.'}</>
}
function Dashboard({user}){
  const [page,tab]=useState(0),[rows,show]=useState([]),[data,store]=useState(null)
  const [query,search]=useState(''),[area,filter]=useState(''),[editor,edit]=useState(null)
  const [busy,wait]=useState(true),[err,fail]=useState(''),[msg,note]=useState('')
  async function load(next=page,feedback=''){
    wait(true);fail('');note(feedback);tab(next);store(null)
    try{
      const list=await api('subscriptions');show(list)
      if(next)store(await api(next===1?'history':'health'))
    }catch(e){fail(e.message)}finally{wait(false)}
  }
  useEffect(()=>{load(0)
    const timer=setTimeout(logout,Math.max(0,user.expires_at*1000-Date.now()))
    return ()=>clearTimeout(timer)
  },[])
  const done=message=>{edit(null);load(0,message)}
  async function modify(r,remove){
    if(remove&&!confirm('Xóa đăng ký '+r.email+' tại '+areas[r.region]+'? Lịch sử gửi vẫn được giữ.'))return
    wait(true);fail('');note('')
    try{
      await api('subscriptions',remove?'DELETE':'PUT',{...r,oldRegion:r.region,active:!r.active,threshold:Number(r.threshold)})
      done(remove?'Đã xóa đăng ký.':r.active?'Đã tạm dừng.':'Đã bật gửi.')
    }catch(e){fail(e.message);wait(false)}
  }
  const visible=rows.filter(r=>(!area||r.region===area)&&r.email.toLowerCase().includes(query.trim().toLowerCase()))
  return <><header><div className="line wrap"><Brand/><div className="tools account"><span>{user.profile.email}</span><button onClick={logout}><LogOut/>Đăng xuất</button></div></div></header>
  <main className="wrap">
    <nav>{[Users,History,Activity].map((Icon,i)=><button key={i} disabled={busy} className={page===i?'selected':''} onClick={()=>load(i)}><Icon/>{pages[i]}</button>)}</nav>
    <div className="line title"><div><small>QUẢN TRỊ THÔNG BÁO</small><h1>{pages[page]}</h1></div><div className="tools">
    <button disabled={busy} aria-label="Tải lại" title="Tải lại" onClick={()=>load()}><RefreshCw/></button>
    {!page&&<button disabled={busy} className="primary" onClick={()=>edit(blank)}><Plus/>Thêm người nhận</button>}</div></div>
    {err&&<p role="alert">{err}</p>}{msg&&<p role="status">{msg}</p>}
    {busy?<p>Đang tải…</p>:page===0?<><div className="stats">{[['Tổng đăng ký',rows.length],['Đang bật',rows.filter(r=>r.active).length],['Tạm dừng',rows.filter(r=>!r.active).length],['Điểm đã đăng ký',new Set(rows.map(r=>r.region)).size+' / 5']].map(([k,v])=><article key={k}>{k}<b>{v}</b></article>)}</div>
    <div className="tools filters"><label className="search"><Search/><input aria-label="Tìm email" placeholder="Tìm email" value={query} onChange={e=>search(e.target.value)}/></label><select aria-label="Lọc theo điểm" value={area} onChange={e=>filter(e.target.value)}><option value="">Tất cả điểm</option>{fieldOptions}</select></div>
    <div className="table"><table><thead><tr><th>Email</th><th>Điểm</th><th>Cảnh báo giá</th><th>Trạng thái</th><th>Thao tác</th></tr></thead>
    <tbody>{visible.map(r=><tr key={r.region+r.id}><td>{r.email}</td><td>{areas[r.region]}</td><td>{r.direction?(r.direction==='ABOVE'?'↑ ':'↓ ')+money(r.threshold):'Tắt'}</td>
    <td><span className={r.active?'good':'warn'}>{r.active?'Đang bật':'Tạm dừng'}</span></td>
    <td><div className="tools"><button title="Sửa" onClick={()=>edit(r)}><Pencil/></button><button title={r.active?'Tạm dừng':'Bật gửi'} onClick={()=>modify(r,false)}>{r.active?<Pause/>:<Play/>}</button><button className="danger" title="Xóa" onClick={()=>modify(r,true)}><Trash2/></button></div></td></tr>)}</tbody></table>
    {!visible.length&&<div className="empty"><Users/><h2>{rows.length?'Không có kết quả':'Chưa có người nhận'}</h2><p>{rows.length?'Thử email hoặc địa điểm khác.':'Chọn “Thêm người nhận” để tạo đăng ký đầu tiên.'}</p></div>}</div></>:page===1?<><p>100 lượt gần nhất theo giờ Việt Nam. SENT cho biết SES đã chấp nhận thư.</p>
    <div className="table"><table><thead><tr><th>Thời gian</th><th>Đăng ký hiện tại</th><th>Sự kiện</th><th>Trạng thái</th><th>Mã SES</th></tr></thead><tbody>
    {data?.map(h=><tr key={h.event+h.id}><td>{new Date(h.updatedAt).toLocaleString('vi-VN',{timeZone:'Asia/Ho_Chi_Minh'})}</td><td>{rows.find(r=>r.id===h.id&&h.event.startsWith(r.region+':'))?.email||h.id}</td><td>{h.event}</td><td className={h.status==='SENT'?'good':'warn'}>{h.status}</td><td>{h.message||'—'}</td></tr>)}</tbody></table>{data?.length===0&&<p className="empty">Chưa có lượt gửi nào.</p>}</div></>:data&&<Health data={data}/>}
    <footer><a href="/"><ArrowLeft/>Trang theo dõi canh tác</a></footer>
    {editor&&<Editor row={editor} close={()=>edit(null)} done={done}/>}
  </main></>
}
const root=createRoot(document.getElementById('root'))
session().then(user=>root.render(user?<Dashboard user={user}/>:<Login/>)).catch(()=>root.render(<Login error="Không hoàn tất đăng nhập. Hãy thử lại từ trình duyệt đã mở trang này."/>))
