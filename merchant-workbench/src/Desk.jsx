import {useEffect,useState,useRef} from 'react'
import {createRoot} from 'react-dom/client'
import {Globe2,FolderOpen,ArrowUpRight,RefreshCw,FileText,MessageCircle,Search,X,ChevronRight} from 'lucide-react'
import Reach from './Reach.jsx'
import {connectHost} from './doubao.js'
import {buildContent} from './messageAssets.js'

export function Dialog({title,onClose,children}){
  const dialog=useRef()
  useEffect(()=>{const el=dialog.current;el.showModal();return ()=>el.close()},[])
  return <dialog ref={dialog} aria-label={title} onCancel={onClose} onClick={e=>{if(e.target===dialog.current)onClose()}}>
    <div className="dialogInner"><div className="between"><h2>{title}</h2><button type="button" className="icon" aria-label="关闭" onClick={onClose}><X/></button></div>{children}</div>
  </dialog>
}

function History({api,close,open,log}){
  const [mode,change]=useState('recent'),[query,type]=useState(''),[state,set]=useState({}),[pending,busy]=useState(false)
  const seq=useRef(0)
  const group=state[mode]||{}
  async function load(next=false){
    const id=++seq.current
    busy(true)
    try{
      const data=await api?.historyPage(mode,next?group.nextCursor:undefined)
      if(id!==seq.current)return
      const items=new Map((next?group.items||[]:[]).map(i=>[i.id,i]))
      for(const item of data?.items||[])items.set(item.id,item)
      const seen=new Set(next?group.seen:[])
      if(next)seen.add(group.nextCursor)
      set(old=>({...old,[mode]:{items:[...items.values()],seen,unavailable:!data,nextCursor:seen.has(data?.nextCursor)?null:data?.nextCursor}}))
    }catch{
      if(id===seq.current)set(old=>({...old,[mode]:{...group,failed:true}}))
    }finally{if(id===seq.current)busy(false)}
  }
  useEffect(()=>{load();return ()=>{seq.current++}},[mode,api])
  const rows=[...(mode==='recent'&&(!group.items?.length||group.failed)?log:[]),...(group.items||[])].filter(item=>item.title.toLowerCase().includes(query.trim().toLowerCase()))
  return <Dialog title="我的项目" onClose={close}>
    <div className="between toolbar"><div className="tabs">{Object.entries({recent:'商品会话',artifacts:'素材与成片'}).map(([key,label])=><button key={key} aria-pressed={key===mode} onClick={()=>{change(key);type('')}}>{label}</button>)}</div>
    <button className="text" disabled={pending} onClick={()=>load()}><RefreshCw/>刷新</button></div>
    <label className="control"><Search/><input type="search" aria-label="搜索项目" placeholder="搜索名称" value={query} onChange={e=>type(e.target.value)}/></label>
    <div className="projectRows">
      {group.failed&&<p>读取失败，已保留之前的记录。请点击刷新。</p>}
      {group.unavailable&&<p>当前环境无法读取项目。可从豆包左侧「最近」打开原会话。</p>}
      {rows.map((row,i)=><button key={row.id||i} onClick={()=>open(row)}>{row.type?<FileText/>:<MessageCircle/>}<span>{row.title}<small>{row.busy?'进行中':row.type||row.kind||'商品会话'} {row.at?new Date(row.at).toLocaleDateString():''}</small></span><ChevronRight/></button>)}
      {pending?<p>正在读取…</p>:!rows.length&&!group.failed&&!group.unavailable&&<p>{query?'没有匹配的记录。':'还没有项目记录。'}</p>}
      {group.nextCursor&&<button disabled={pending} onClick={()=>load(true)}>加载更多</button>}
    </div>
  </Dialog>
}
const hosted=window.parent!==window
if(hosted)document.documentElement.classList.add('hosted')
function App(){
  const [api,connect]=useState(null),[history,show]=useState(false),[log,record]=useState([]),[tip,say]=useState('')
  const [busy,setBusy]=useState(false),lock=useRef(false),timer=useRef()
  useEffect(()=>{
    let active=true
    if(hosted)connectHost().then(a=>{if(active)connect(a)}).catch(()=>{})
    return ()=>{active=false;clearTimeout(timer.current)}
  },[])
  function notify(s){clearTimeout(timer.current);say(s);timer.current=setTimeout(()=>say(''),4600)}
  async function enter(row){
    if(row.open)try{await row.open();return}catch{}
    notify('请从豆包左侧「最近」打开该商品的原会话。')
  }
  async function send(text,files,kind,title){
    if(lock.current)return
    lock.current=true;setBusy(true)
    try{
      const active=api||await connectHost()
      if(active&&!api)connect(active)
      buildContent(text,files,active?.capabilities?.message)
      const reply=await active.send(text,files)
      record(old=>[{kind,title,at:Date.now(),open:reply.open},...old].slice(0,10))
      notify('任务已交给豆包，进度和文件请在会话中查看。')
    }finally{lock.current=false;setBusy(false)}
  }
  return <>
    <header><div className="wrap navbar">
      <div className="brand"><span><Globe2/></span>跨境营销</div>
      <button className="projects" onClick={()=>show(true)}><FolderOpen/>我的项目</button>
    </div></header>
    <Reach api={api} hosted={hosted} Dialog={Dialog} send={send} waiting={busy} notify={notify}/>
    {log[0]&&<aside className="wrap receipt"><span>最近提交</span><strong>{log[0].title}</strong><span>{log[0].kind}</span>
      <button className="text" onClick={()=>log[0].open?enter(log[0]):show(true)}>查看进度<ArrowUpRight/></button></aside>}
    {history&&<History api={api} log={log} close={()=>show(false)} open={enter}/>}
    {tip&&<div className="notice" role="status">{tip}</div>}
  </>
}
createRoot(document.getElementById('desk')).render(<App/>)
