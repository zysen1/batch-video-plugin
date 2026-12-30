import {useEffect,useRef,useState} from 'react'
import {UploadCloud, FileText, X, Download, Plus, LoaderCircle,PackageOpen} from 'lucide-react'
import {accept, asURL, addAsset, fileSize, makeKit, readAsset, roleNames, unpackKit} from './productKit.js'

export async function downloadKit(form,api,hosted){
  const kit=makeKit(form)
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
  const input=useRef(),mutex=useRef(false),{rows}=form
  const visuals=rows.filter(x=>x.kind!=='doc')
  const size=rows.reduce((v,r)=>v+r.size,0)
  const enclosed=!!(form.product.trim()||rows.length||form.pitch||form.specs||form.brandName||form.sites||form.postLinks||form.audience||form.buyer)
  async function run(op){
    if(disabled||mutex.current)return
    mutex.current=true;wait(true);error('')
    try{await op()}catch(e){error(e.message||'读取失败，请更换文件。')}
    finally{mutex.current=false;wait(false)}
  }
  async function stagePackage(file){
    const {files,...data}=await unpackKit(file)
    let selected=[]
    for (const f of files){
      const row=await readAsset(new File([f.bytes],f.name,{type:f.type}))
      selected=addAsset(selected,{...row,role:f.role,frame:f.frame})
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
      if(files.length>11)throw Error('一次最多添加 8 张图或视频选帧、3 份资料。')
      for (const file of files)try{
        const row=await readAsset(file)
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
        <b>{working?'正在处理素材…':'点击上传，或拖入产品素材'}</b>
        <small>支持粘贴图片，也可添加视频、规格书或资料包</small>
      </button>:<div className="thumbs">
        {rows.map((r,i)=><div className="thumb" key={i}>
          <button type="button" className="inspect" aria-label={'查看 '+r.name} title={r.name} onClick={()=>view(i)}>
            {r.kind==='doc'?<><FileText/><small>{r.suffix.toUpperCase()}</small></>:<img src={r.dataURL} alt={r.name}/>}
            <span className={i===primary?'chip primary':'chip'}>{r.kind==='doc'?r.name:i===primary?'主图':r.kind==='video'?'选帧 '+r.seconds+'s':r.frame?'视频选帧':roleNames[r.role]}</span>
          </button><button type="button" className="remove" aria-label={'移除 '+r.name} onClick={()=>remove(i)}><X/></button>
        </div>)}
        <button type="button" className="add" onClick={select} aria-label="继续添加素材">{working?<LoaderCircle className="spin"/>:<Plus/>}添加</button>
      </div>}
    </div>
    <small className="hint">{rows.length?visuals.length+' 张图或选帧 · '+(rows.length-visuals.length)+' 份资料 · '+fileSize(size)+'　点缩略图调整用途':'JPG、PNG、WebP、MP4、MOV、WebM、PDF、DOCX、TXT'}</small>
    {rows.some(r=>r.kind==='video')&&<small className="hint">视频只使用选中一帧，点击缩略图换帧。原视频和声音留在本机。</small>}
    {current&&<Dialog title="素材详情" onClose={close}>
      <p className="fileName">{current.name} · {fileSize(current.size)}</p>
      {current.kind==='doc'?<p>规格文件会随本次任务交给豆包核实商品信息，不作为画面。</p>:<>
        <img className="largePhoto" src={current.dataURL} alt="商品素材预览"/>
        {current.frame&&<small className="hint">资料包里只保留了这一帧。要换帧，请重新添加原视频。</small>}
        {current.kind==='video'&&<div className="frameSelect">选取画面
          {[.1,.38,.66,.9].map((v,i)=><button type="button" key={i} disabled={working} aria-pressed={v===current.pos} onClick={()=>run(async()=>{
            const shot=await readAsset(current.file,v)
            update(inspect,{...shot,role:current.role})
          })}>{['开头','前段','后段','结尾'][i]}</button>)}
        </div>}
        <div className="frameSelect">图片用途
          {Object.entries({hero:'设为主图',...roleNames}).map(([k,v])=><button type="button" key={k} disabled={working} aria-pressed={inspect===primary?k==='hero':k===current.role} onClick={()=>chooseRole(inspect,k)}>{v}</button>)}
        </div></>}
        <button type="button" className="text red" disabled={working} onClick={()=>{remove(inspect);close()}}>移除这份素材</button>
      </Dialog>}
    {staged&&<Dialog title="载入商品资料包" onClose={()=>stage(null)}>
      <p>将替换当前商品和附件，并清空之前的参考原帖与客户名单。要导入「{staged.product||'未命名商品'}」的 {staged.rows.length} 份素材吗？</p>
      <div className="actions"><button type="button" className="secondary" onClick={()=>stage(null)}>取消</button>
      <button type="button" className="primaryAction" onClick={()=>{edit(staged);stage(null)}}>载入资料包</button></div></Dialog>}
  </section>
}
