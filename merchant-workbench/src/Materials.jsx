import {useEffect,useRef,useState} from 'react'
import {UploadCloud, FileText, X, Download, Plus, LoaderCircle,PackageOpen} from 'lucide-react'
import {accept, asURL, addAsset, fileSize, makeKit, readAsset, roleNames, unpackKit} from './productKit.js'

export async function downloadKit(form,api,hosted,includeMotion=true){
  const kit=makeKit(form,includeMotion)
  const name='商品资料包.zip'
  if(hosted&&api?.capabilities?.downloadFile){
    const bytes=new Uint8Array(await kit.arrayBuffer())
    await api.save(name,'application/zip',asURL(bytes,'application/zip'))
    return
  }
  const href=URL.createObjectURL(kit),a=document.createElement('a')
  a.href=href;a.download=name;document.body.appendChild(a);a.click();a.remove()
  setTimeout(()=>URL.revokeObjectURL(href),30000)
}

export default function Materials({form,edit,api,hosted,Dialog,notify,working,wait,disabled,error}){
  const [drag,over]=useState(false),[inspect,view]=useState(null),[staged,stage]=useState(null)
  const [percent,progress]=useState(null)
  const input=useRef(),mutex=useRef(false),{rows}=form
  const visuals=rows.filter(x=>x.kind!=='doc'),movies=rows.filter(x=>x.motion).length
  const size=rows.reduce((v,r)=>v+r.size,0)
  const enclosed=!!(form.product.trim()||rows.length||form.pitch||form.specs||form.brandName||form.sites||form.postLinks||form.audience||form.buyer)
  async function run(op){
    if(disabled||mutex.current)return
    mutex.current=true;wait(true);error('')
    try{await op()}catch(e){error(e.message||'读取失败，请更换文件。')}
    finally{mutex.current=false;progress(null);wait(false)}
  }
  async function stagePackage(file){
    const {files,...data}=await unpackKit(file)
    let selected=[]
    for (const f of files){
      const row=await readAsset(new File([f.bytes],f.name,{type:f.type}),.38,0,progress)
      selected=addAsset(selected,{...row,role:f.role,frame:f.frame,simulation:f.simulation===true})
    }
    const update={...data,rows:selected,sites:'',postLinks:'',listOpen:false,audience:'',buyer:'',includeLeads:false}
    if(enclosed)stage(update)
    else {edit(update);notify('已载入商品资料。')}
  }
  function add(list){
    const files=Array.from(list)
    if(!files.length)return
    run(async()=>{
      if(files.some(f=>/\.zip$/i.test(f.name))){
        if(files.length!==1)throw Error('资料包请单独导入。')
        return stagePackage(files[0])
      }
      let result=rows, warnings=[]
      if(files.length>11)throw Error('一次最多添加 8 张图或使用视频、3 份资料。')
      for (const file of files)try{
        const row=await readAsset(file,.38,0,progress)
        result=addAsset(result,row)
      }catch(e){warnings.push(file.name.slice(0,38)+' · '+e.message)}
      if(result.length!==rows.length)edit({rows:result})
      if(warnings.length)error(warnings[0]+(warnings.length>1?' 另有 '+(warnings.length-1)+' 项未添加。':''))
    })
  }
  useEffect(()=>{
    function pasted(e){
      if(disabled||document.querySelector('dialog[open]'))return
      const files=Array.from(e.clipboardData?.files||[])
      if(!files.length)return
      e.preventDefault()
      add(files)
    }
    document.addEventListener('paste',pasted)
    return ()=>document.removeEventListener('paste',pasted)
  })
  const select=()=>input.current.click()
  const remove=i=>edit({rows:rows.filter((_,k)=>k!==i)})
  function save(){
    run(async()=>{await downloadKit(form,api,hosted);notify('请查看下载记录。下次可直接拖入这个 ZIP。')})
  }
  const close=()=>view(null)
  const update=(idx,patch)=>edit({rows:rows.map((r,i)=>i===idx?{...r,...patch}:r)})
  const chooseRole=(i,role)=>{
    if(role==='hero'){
      const selected={...rows[i],role:'product'}
      edit({rows:[selected,...rows.filter((_,j)=>j!==i)]})
      close()
    }else {update(i,{role});close()}
  }
  const current=inspect===null?null:rows[inspect]
  const primary=rows.findIndex(r=>r.role==='product'&&r.kind!=='doc')
  return <section className="assets" onDragOver={e=>{e.preventDefault();if(!disabled)over(true)}} onDragLeave={e=>{if(!e.currentTarget.contains(e.relatedTarget))over(false)}} onDrop={e=>{e.preventDefault();over(false);if(!disabled)add(e.dataTransfer.files)}}>
    <div className="between"><strong>产品图与资料</strong>
      {rows.length>0?<button type="button" className="text" onClick={save}><Download/>保存资料包</button>:
        <button type="button" className="text quiet" onClick={select}><PackageOpen/>导入资料包</button>}</div>
    <input type="file" aria-label="添加商品素材" multiple ref={input} hidden accept={accept} onChange={e=>{add(e.target.files);e.target.value=''}}/>
    <div className={drag?'drop active':'drop'}>
      {!rows.length?<button type="button" className="emptyDrop" onClick={select}>
        {working?<LoaderCircle className="spin"/>:<UploadCloud/>}
        <b>{working?percent===null?'正在处理素材…':'保留视频动作 '+percent+'%':'点击上传，或拖入产品素材'}</b>
        <small>建议上传一段产品使用视频，搭配主图和规格书</small>
      </button>:<div className="thumbs">
        {rows.map((r,i)=><div className="thumb" key={i}>
          <button type="button" className="inspect" aria-label={'查看 '+r.name} title={r.name} onClick={()=>view(i)}>
            {r.kind==='doc'?<><FileText/><small>{r.suffix.toUpperCase()}</small></>:<img src={r.dataURL} alt={r.name}/>}
            <span className={i===primary?'chip primary':'chip'}>{r.kind==='doc'?r.name:i===primary?'主图':r.motion?(r.simulation?'模拟 ':'▶ ')+r.motion.length.toFixed(1)+' 秒':r.frame?'视频选帧':roleNames[r.role]}</span>
          </button><button type="button" className="remove" aria-label={'移除 '+r.name} onClick={()=>remove(i)}><X/></button>
        </div>)}
        <button type="button" className="add" onClick={select} aria-label="继续添加素材">{working?<LoaderCircle className="spin"/>:<Plus/>}添加</button>
      </div>}
    </div>
    {working&&percent!==null&&<progress aria-label="视频处理进度" max="100" value={percent}/>}
    <small className="hint">{rows.length?(visuals.length-movies)+' 张图 · '+(movies?movies+' 段视频 · ':'')+(rows.length-visuals.length)+' 份资料 · '+fileSize(size)+'　点缩略图调整用途':'JPG、PNG、WebP、MP4、MOV、WebM、PDF、DOCX、TXT'}</small>
    {rows.some(r=>r.kind==='video')&&<small className="hint">全套推广保留最多 8 秒动作，其他任务只附选帧。点视频可预览和标记模拟画面。</small>}
    {current&&<Dialog title="素材详情" onClose={close}>
      <p className="fileName">{current.name} · {fileSize(current.size)}</p>
      {current.kind==='doc'?<p>规格文件会随本次任务交给豆包核实商品信息，不作为画面。</p>:<>
        {current.motion?<video controls muted playsInline className="largePhoto" src={current.motion.url} poster={current.dataURL}/>:<img className="largePhoto" src={current.dataURL} alt="商品素材预览"/>}
        {current.frame&&<small className="hint">资料包里只保留了这一帧。要换帧，请重新添加原视频。</small>}
        {current.motion&&<><p>使用片段　{current.motion.start.toFixed(1)} 至 {(current.motion.start+current.motion.length).toFixed(1)} 秒 · 已移除声音</p>
          <label className="withLeads"><input type="checkbox" checked={!!current.simulation} onChange={e=>update(inspect,{simulation:e.target.checked})}/>这是动画或模拟画面，成片标明演示性质</label>
          {current.motion.originalDuration>8.01&&<div className="frameSelect">选择片段
          {[0,.5,1].map((v,i)=><button type="button" key={i} disabled={working} aria-pressed={v===current.motion.portion} onClick={()=>run(async()=>{
            const shot=await readAsset(current.file,.38,v,progress)
            update(inspect,shot)
          })}>{['开头','中间','结尾'][i]}</button>)}</div>}</>}
        {!current.motion&&<div className="frameSelect">图片用途
          {Object.entries({hero:'设为主图',...roleNames}).map(([k,v])=><button type="button" key={k} disabled={working} aria-pressed={inspect===primary?k==='hero':k===current.role} onClick={()=>chooseRole(inspect,k)}>{v}</button>)}
        </div>}</>}
        <button type="button" className="text red" disabled={working} onClick={()=>{remove(inspect);close()}}>移除这份素材</button>
      </Dialog>}
    {staged&&<Dialog title="载入商品资料包" onClose={()=>stage(null)}>
      <p>将替换当前商品和附件，并清空之前的参考原帖与客户名单。要导入「{staged.product||'未命名商品'}」的 {staged.rows.length} 份素材吗？</p>
      <div className="actions"><button type="button" className="secondary" onClick={()=>stage(null)}>取消</button>
      <button type="button" className="primaryAction" onClick={()=>{edit(staged);stage(null)}}>载入资料包</button></div></Dialog>}
  </section>
}
