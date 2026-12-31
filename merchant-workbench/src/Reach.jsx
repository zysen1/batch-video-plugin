import {useRef,useState,useEffect} from 'react'
import {ArrowRight,ChevronDown,ChevronRight,Copy,Download,Film,Globe2,Image as Picture,LoaderCircle,Mail,Package,ScanSearch,Search,ShoppingBag,Sparkles,Users,UserRoundPlus} from 'lucide-react'
import {referencePosts} from './referencePosts.js'
import {reachBrief, websites, platforms, periods, amounts, methods} from './reach.js'
import {filesFor,manifestFor,addAsset,readAsset,dataBytes,makeKit,asURL} from './productKit.js'
import {buildContent} from './messageAssets.js'
import Materials,{downloadKit} from './Materials.jsx'
const markets={US:'美国',GB:'英国',DE:'德国',JP:'日本'}
const goals={auto:'自动推荐',launch:'新品上架',convert:'促进购买',wholesale:'批发询盘'}
const tasks={campaign:'全套推广',research:'只查热点',listing:'上架文案'}
const labels={leads:'客户开发',research:'海外热点调研',campaign:'商品全套推广',listing:'上架与发布文案'}
const defaults={product:'',market:'US',brandName:'',buyer:'',specs:'',pitch:'',rows:[],amount:25,onlyProduct:false,audience:'',sites:'',listOpen:false,postLinks:'',networks:platforms,days:30,method:'auto',language:'en',focus:'auto',includeLeads:false}
const briefTip='只使用已核实的商品信息，生成后由你审核。'
function Select({name,value,options,update,prefix}){
  return <label className="field"><span>{name}</span><span className="control">{prefix}<select aria-label={name} value={value} onChange={e=>update(e.target.value)}>{Object.entries(options).map(([v,label])=><option value={v} key={v}>{label}</option>)}</select><ChevronDown/></span></label>
}
function Toggle({title,open,onClick,children}){
  return <button type="button" className="toggle" aria-expanded={open} onClick={onClick}>{open?<ChevronDown/>:<ChevronRight/>}{title}<small>{children}</small></button>
}
function scopeFor(form,kind){
  if(kind!=='leads'||form.listOpen||!form.onlyProduct)return form
  return {...defaults,market:form.market,product:form.product,amount:form.amount}
}
function summary(form,kind){
  return reachBrief({...form,kind,method:kind==='campaign'?form.method:'auto',sites:kind==='leads'&&form.listOpen?form.sites:'',materials:manifestFor(form.rows,kind==='campaign')})
}
function Output({form,kind,edit}){
  if(kind==='research')return <div className="outputText">
    <ScanSearch/><div><b>热点、买家痛点与改进建议</b><p>区分竞品差评和购买疑问，保留出处，列出商品改进建议和验证拍法。</p></div>
  </div>
  if(kind==='listing')return <div className="outputText"><ShoppingBag/><div><b>五个渠道的可编辑文案</b><p>Amazon 标题、卖点和搜索词，独立站详情，以及 TikTok、YouTube、Instagram 的发布稿。</p></div></div>
  const photos=form.rows.filter(x=>x.kind!=='doc')
  const photo=photos.find(x=>x.role==='product')||photos[0]
  const movie=photos.find(p=>p.motion)
  const chosen=photo?.dataURL, other=photos.find(p=>p!==photo)?.dataURL||chosen
  const example=!form.product.trim()&&!chosen&&!form.rows.length
  return <div className="outputs">
    <div className="outputTitle">{movie?photos.some(r=>r.simulation)?'使用场景 · 模拟演示':'使用场景 · 连续动作':chosen?'仅图片 · 静态预览':example?'交付示例':'本次交付'}<select className="language" aria-label="素材语言" value={form.language} onChange={e=>edit({language:e.target.value})}><option value="en">英语</option><option value="es">西班牙语</option><option value="de">德语</option></select></div>
    <div className="frames">
    {[[Film,'横屏 16:9','angle',movie?.dataURL||chosen],[Film,'竖屏 9:16','hero',movie?.dataURL||chosen],[Picture,'图文帖','detail',other]].map(([Icon,name,asset,url],i)=>
      <div key={name}><div className={'frame view'+i}>
        {movie&&i<2?<button className="scenePreview" type="button" aria-label={'播放使用片段 · '+name}
          onClick={e=>{const clip=e.currentTarget.querySelector('video');if(clip.paused)clip.play().catch(()=>{});else clip.pause()}}>
          <video muted playsInline preload="none" src={movie.motion.url} poster={movie.dataURL}
            onPlay={e=>e.currentTarget.parentNode.classList.add('playing')} onPause={e=>e.currentTarget.parentNode.classList.remove('playing')}/>
          <span aria-hidden="true">▶</span></button>:<>
          {url||example?<img src={url||__DESK_MEDIA__[asset]} alt=""/>:<Icon/>}
          <span aria-hidden="true">{i===2?'Aa':chosen?'图':'▶'}</span></>}
      </div><small>{name}</small></div>
    )}
    </div>
    <small className="deliveryHint">{chosen&&!movie?'补拍使用前、操作和结果，即可展示连续动作。':movie?'点画面预览原片段 · 含上架文案和 7 天排期':'含上架文案和 7 天排期'}</small>
  </div>
}
function Networks({form,edit}){
  const [expanded,setExpanded]=useState(false)
  const all=form.networks.length===platforms.length
  const hasLinks=!!form.postLinks.trim()
  let count=0,warning=''
  try{count=referencePosts(form.postLinks,form.networks).length}catch(e){warning=e.message}
  function flip(v){
    let list=all?[v]:form.networks.includes(v)?form.networks.filter(n=>n!==v):[...form.networks,v]
    edit({networks:list.length?platforms.filter(n=>list.includes(n)):platforms})
  }
  return <div className="networks"><div className="between"><div className="postHead"><strong>热点平台</strong>
    <button type="button" className="text postLink" aria-expanded={expanded} onClick={()=>setExpanded(v=>!v)}>{expanded?'收起链接':warning?'检查链接':hasLinks?'已选 '+count+' 条原帖':'补充原帖'}<ChevronDown/></button></div>
    <select aria-label="时间范围" value={form.days} onChange={e=>edit({days:+e.target.value})}>{periods.map(d=><option key={d} value={d}>近 {d} 天</option>)}</select></div>
    <div className="chips" role="group" aria-label="热点平台">
      <button type="button" aria-pressed={all} onClick={()=>edit({networks:platforms})}>全部</button>
      {platforms.map(n=><button type="button" key={n} aria-pressed={!all&&form.networks.includes(n)} onClick={()=>flip(n)}>{n}</button>)}
    </div>
    {expanded&&<div className="postInput">
      <label className="field"><textarea aria-label="参考原帖链接" placeholder="每行粘贴一条原帖或视频链接，最多 12 条" rows="2" maxLength={18012} value={form.postLinks} onChange={e=>edit({postLinks:e.target.value})}/></label>
      <div className="between"><small>{count?'去重后 '+count+' 条，提交时核对日期、热度与广告标记。':'可选。优先核对这些原帖，再搜索所选平台。'}</small>
      {hasLinks&&<button type="button" className="text" onClick={()=>edit({postLinks:''})}>清空</button>}</div>
    </div>}
    {warning&&<p className="warn" role="alert">{warning}</p>}
    </div>
}
function Leads({form,edit,hasInputs}){
  let message=''
  if(form.listOpen&&form.sites.trim())try{message='去重后 '+websites(form.sites).length+' 家企业'}catch(e){message=e.message}
  return <>
    <div className="tabs wide">
      {['按市场找客户','已有官网名单'].map((s,i)=><button type="button" key={s} aria-pressed={form.listOpen===!!i} onClick={()=>edit({listOpen:!!i})}>{s}</button>)}
    </div>
    {!form.listOpen&&hasInputs&&<label className="withLeads">
      <input type="checkbox" checked={!!form.onlyProduct} onChange={e=>edit({onlyProduct:e.target.checked})}/>只用品名和市场，忽略已有资料和偏好
    </label>}
    <div className={form.listOpen?"row single":"row"}>
      <label className="field grow"><span>目标客户</span><input aria-label="目标客户" value={form.onlyProduct&&!form.listOpen?'':form.audience} disabled={form.onlyProduct&&!form.listOpen} maxLength={180} placeholder="留空，按品类自动匹配" onChange={e=>edit({audience:e.target.value})}/></label>
      {!form.listOpen&&<Select name="查找数量" options={Object.fromEntries(amounts.map(x=>[x,'目标 '+x+' 家']))} value={form.amount} update={v=>edit({amount:+v})}/>}
    </div>
    {form.listOpen&&<label className="field"><span>企业官网</span><textarea rows="4" aria-label="客户官网名单" placeholder="每行一个官网，最多 50 家。只核对名单中的企业。" value={form.sites} onChange={e=>edit({sites:e.target.value})}/><small>{message||'请粘贴公开企业官网，不填个人邮箱。'}</small></label>}
    {form.listOpen?<p className="leadSummary"><Mail/>用豆包浏览器核实采购入口，留存来源，生成跟进草稿。</p>:<div className="leadList">{[[Search,'自主寻找 '+form.amount+' 家匹配企业','从在售品类和采购需求两头查起，不用提供名单'],[UserRoundPlus,'用豆包浏览器逐家核对','只计有品类依据和采购邮箱或新供应商入口的企业'],[Mail,'逐家起草开发信','针对店铺选品写开场，销售转介和缺口另列']].map(([Icon,t,d])=>
      <div key={t}><Icon/><div><b>{t}</b><p>{d}</p></div></div>)}</div>}
  </>
}
export default function Reach({Dialog,api,hosted,send,waiting,notify}){
  const [form,set]=useState(defaults),[mode,select]=useState('campaign'),[leads,switchTab]=useState(false)
  const [detail,showDetails]=useState(false),[error,fail]=useState(''),[uploadError,problem]=useState(''),[working,wait]=useState(false)
  const [modal,pop]=useState(''),[preview,review]=useState(null),[nextName,changeTo]=useState(''),[warning,warn]=useState('')
  const [saving,busy]=useState(false)
  const field=useRef(),nameOnFocus=useRef(''),picker=useRef()
  const kind=leads?'leads':mode,combined=kind==='campaign'&&form.includeLeads,taskName=combined?'营销素材与客户开发':labels[kind]
  const selected=scopeFor(form,kind)
  const blocked=waiting||working
  const hasInputs=!!(form.pitch||form.specs||form.rows.length||form.sites||form.postLinks||form.brandName||form.buyer||form.audience)
  const visual=form.rows.some(row=>row.kind!=='doc')
  const message=api?.capabilities?.message
  const actuallySends=hosted&&message&&(!Object.keys(message).length||message.text)
  const topic=form.product.trim()||'附图商品'
  const edit=patch=>{set(prev=>({...prev,...patch,...(patch.rows||['pitch','buyer','specs','brandName','audience'].some(k=>k in patch)?{onlyProduct:false}:{})}));fail('');warn('');if(patch.rows)problem('')}
  useEffect(()=>{
    const guard=e=>{if(e.dataTransfer?.types?.includes('Files'))e.preventDefault()}
    document.addEventListener('dragover',guard);document.addEventListener('drop',guard)
    return ()=>{document.removeEventListener('dragover',guard);document.removeEventListener('drop',guard)}
  },[])
  function dismiss(){pop('');review(null);warn('')}
  function reset(product=''){
    set({...defaults,product,market:form.market})
    showDetails(false);fail('');problem('');nameOnFocus.current=product;dismiss()
  }
  function newName(value){
    if(nameOnFocus.current&&hasInputs&&form.product.trim()!==value.trim()){
      changeTo(value);pop('rename');return
    }
    edit({product:value})
  }
  async function sample(){
    wait(true)
    try{
      let rows=[]
      for (const key of ['hero','detail','angle']){
        const file=new File([dataBytes(__DESK_MEDIA__[key])],key+'.webp',{type:'image/webp'})
        rows=addAsset(rows,await readAsset(file))
      }
      edit({product:'VELA 600 mL 户外水壶',brandName:'VELA',rows,pitch:'600 mL，冰川蓝瓶身，提环式瓶盖。仅作概念展示。'})
    }catch(e){problem(e.message)}finally{wait(false)}
  }
  async function sendOrView(peek=false){
    if(blocked)return
    let text
    try{
      if(kind==='leads'&&form.listOpen&&!form.sites.trim())throw Error('请填写企业官网，或改为按市场找客户。')
      if(selected!==form&&(!selected.product.trim()||/^https?:/i.test(selected.product.trim())))throw Error('只用商品品类时，请填写商品名称，不填网址。')
      text=summary(selected,kind)
      fail('')
    }catch(e){fail(e.message);if(!form.product.trim())field.current?.focus();return}
    const files=filesFor(selected.rows,kind==='campaign')
    let reason='',attachments=files
    if(!actuallySends)reason=hosted?'当前豆包没有提供直接提交能力。':'这是本地预览，复制任务到豆包工作即可继续。'
    else{
      try{
        if(selected.rows.some(r=>r.kind!=='doc')&&message.resource&&(!message.image||files.some(f=>f.name.startsWith('video-')))){
          const kit=makeKit(selected,kind==='campaign')
          if(kit.size>3850000)throw Error('资料包超过直接提交大小。')
          const dataURL=asURL(new Uint8Array(await kit.arrayBuffer()),'application/zip')
          attachments=[{name:'product.zip',dataURL}]
        }
        buildContent(text,attachments,message)
      }catch(e){reason=e.message}
    }
    if(peek||reason){
      review({text,reason,attachments})
      pop('preview')
      return
    }
    try{
      await send(text,attachments,taskName,topic)
      if(kind==='leads'){
        // Do not silently resubmit the previous list in the next task.
        edit({listOpen:false,onlyProduct:!!form.product.trim()&&!/^https?:/i.test(form.product.trim())&&hasInputs})
      }
      dismiss()
    }catch(e){
      if(files.length){review({text,reason:e.message,attachments,checkExisting:/草稿|未确认|提交状态/.test(e.message)});pop('preview')}
      else fail(e.message)
    }
  }
  async function copy(){
    try{await navigator.clipboard.writeText(preview.text);warn('已复制任务文字。'+(selected.rows.length?'请同时附上商品资料包。':''))}
    catch{picker.current?.select();warn('已选中文字，请按系统复制快捷键。')}
  }
  const action=leads?'找客户并写开发信':mode==='campaign'?combined?'生成素材并开发客户':'生成推广素材':mode==='research'?'查找海外热点':'生成上架文案'
  return <main className="wrap">
    <form onKeyDown={e=>{if(e.key==='Enter'&&e.target.tagName==='INPUT'&&e.target.type==='text')e.preventDefault()}} onSubmit={e=>{e.preventDefault();sendOrView()}} noValidate>
      <fieldset className="sheet productPane" disabled={blocked}>
        <div className="between"><h2><span className="glyph"><Package/></span>商品资料</h2>
          {!hasInputs&&!form.product?<button type="button" className="text" onClick={sample}>试用示例</button>:<button type="button" className="text quiet" onClick={()=>hasInputs?pop('reset'):reset()}>更换商品</button>}</div>
        <div className="row identity">
          <label className="field grow"><span>商品名称或链接</span><input autoComplete="off" aria-label="商品名称或链接" placeholder={visual?'留空可按主图识别品类':'输入品名或商品页链接'} value={form.product} ref={field}
          onFocus={()=>nameOnFocus.current=form.product.trim()}
          onChange={e=>newName(e.target.value)}/></label>
          <Select name="目标市场" prefix={<Globe2/>} value={form.market} options={markets} update={market=>edit({market})}/>
        </div>
        <Materials form={form} edit={edit} Dialog={Dialog} notify={notify} hosted={hosted} api={api} working={working} wait={wait} disabled={blocked} error={problem}/>
        {uploadError&&<p className="warn" role="alert">{uploadError}</p>}
        <label className="field"><span>卖点与使用场景 <small>选填</small></span><textarea rows="2" maxLength={180} aria-label="商品卖点" placeholder="例如 短吹嘴，演示清理键盘缝隙" value={form.pitch} onChange={e=>edit({pitch:e.target.value.replace(/[\r\n]+/g,' ')})}/></label>
        <Toggle title="品牌、买家与规格" open={detail} onClick={()=>showDetails(!detail)}>{form.specs||form.brandName||form.buyer?'已填写':'选填'}</Toggle>
        {detail&&<div className="additional">
          <div className="row equal">{[['brandName','品牌或公司','对外使用的名称',80],['buyer','目标买家','如 汽车美容店',100]].map(([k,title,hint,max])=>
          <label className="field" key={k}><span>{title}</span><input aria-label={title} maxLength={max} value={form[k]} placeholder={hint} onChange={e=>edit({[k]:e.target.value})}/></label>)}</div>
          <label className="field"><span>规格与供货条件</span><textarea aria-label="规格与供货条件" rows="3" placeholder="型号、尺寸、材料、起订量、交期、可公开报价等" maxLength={700} value={form.specs} onChange={e=>edit({specs:e.target.value})}/></label></div>}
      </fieldset>
      <fieldset className="sheet taskPane" disabled={blocked}>
        <nav>{[[false,Sparkles,'热门营销'],[true,Users,'客户开发']].map(([isLead,Icon,name])=>
          <button type="button" key={name} aria-current={leads===isLead?'page':undefined} onClick={()=>{switchTab(isLead);fail('')}}><Icon/>{name}</button>)}</nav>
        {leads?<Leads form={form} edit={edit} hasInputs={hasInputs}/>:<>
          <div className="tabs wide">{Object.entries(tasks).map(([key,name])=><button type="button" key={key} aria-pressed={key===mode} onClick={()=>{select(key);fail('')}}>{name}</button>)}</div>
          {mode!=='listing'&&<Networks form={form} edit={edit}/>}
          {mode!=='research'&&<div className={'row '+(mode==='campaign'?'equal':'single')}>
            <Select name="营销目标" options={goals} value={form.focus} update={focus=>edit({focus})}/>
            {mode==='campaign'&&<Select name="创意方向" options={methods} value={form.method} update={method=>edit({method})}/>}
          </div>}
          <Output form={form} kind={kind} edit={edit}/>
          {mode==='campaign'&&<label className="withLeads"><input type="checkbox" checked={form.includeLeads} onChange={e=>edit({includeLeads:e.target.checked})}/>同时找最多 10 家客户并写开发信</label>}
        </>}
        <div className="submitArea">
          {error&&<p className="warn" role="alert">{error}</p>}
          <div className="actions">
            <button type="submit" className="primaryAction">{blocked?<><LoaderCircle className="spin"/>{working?'处理素材中':'正在提交'}</>:<>{action}<ArrowRight/></>}</button>
            <button type="button" className="secondary" onClick={()=>sendOrView(true)}>预览任务</button>
          </div>
          <small className="hint">{!hosted?'本地预览 · 在豆包工作中运行任务。':leads?(form.listOpen?'仅核对名单内官网，开发信只存草稿。':'自主搜索 · 不带官网名单 · 不自动发信'):mode==='research'?'按需搜索公开原帖，找不到可靠数据时会标明缺口。':form.rows.length?'可预览任务并核对随附资料。仅生成待审稿。':briefTip}</small>
        </div>
      </fieldset>
    </form>
    {modal==='preview'&&preview&&<Dialog title={taskName} onClose={dismiss}>
      <div className="overview"><b>{topic}</b><span>{markets[form.market]} · {selected.rows.length?selected.rows.length+' 份素材':'未带附件'}</span></div>
      {leads&&<p className="leadSummary">{form.listOpen?'只核对指定的 '+websites(form.sites).length+' 家官网':'按市场自主找 '+form.amount+' 家 · 未指定企业官网'}{selected!==form?' · 仅使用商品名称和市场':''}</p>}
      {preview.reason&&<p className="warn">{preview.reason}</p>}
      {selected.rows.length>0&&<p>{preview.checkExisting?'先检查已有会话或草稿是否附齐资料。只补充缺少的文件，避免重复提交。':preview.reason?'保存资料包，和任务文字一起添加到豆包工作。':preview.attachments[0]?.name==='product.zip'?'将随任务发送一份商品资料包。':'会把下列商品附件交给豆包。'}{kind==='campaign'&&selected.rows.some(r=>r.motion)?' 已包含静音使用片段。':selected.rows.some(r=>r.kind==='video'||r.frame)?' 视频只附选帧。':''}</p>}
      {selected.rows.length>0&&<div className="names">{filesFor(selected.rows,kind==='campaign').map((file,i)=><span key={i}>{selected.rows.find(row=>row.dataURL===file.dataURL||row.motion?.url===file.dataURL)?.name}</span>)}</div>}
      <textarea className="message" readOnly aria-label="任务内容" ref={picker} value={preview.text}/>
      <small className="hint">{warning||'不自动发信、提交表单或发布商品。'}</small>
      <div className="actions dialogActions">
        {selected.rows.length>0&&<button type="button" className="secondary" disabled={saving} onClick={async()=>{busy(true);try{await downloadKit(selected,api,hosted,kind==='campaign');warn('请在下载记录中查看商品资料包。')}catch(e){warn(e.message)}finally{busy(false)}}}><Download/>保存资料包</button>}
        <button type="button" className="secondary" onClick={copy}><Copy/>复制任务</button>
        {!preview.reason&&<button type="button" disabled={waiting} className="primaryAction" onClick={()=>sendOrView(false)}>提交到豆包</button>}
      </div>
    </Dialog>}
    {(modal==='reset'||modal==='rename')&&<Dialog title={modal==='reset'?'更换商品':'是否保留当前商品资料？'} onClose={dismiss}>
      <p>{modal==='reset'?'切换到新商品将清空表单、附件和官网名单。原文件和历史项目会保留。':'如果仍是同一款商品，可保留图片、卖点和客户偏好继续编辑。'}</p>
      <div className="actions dialogActions"><button type="button" className="secondary" onClick={dismiss}>取消</button>
        {modal==='rename'&&<button type="button" className="secondary" onClick={()=>{dismiss();edit({product:nextName});requestAnimationFrame(()=>{field.current?.focus();nameOnFocus.current=''})}}>保留资料</button>}
        <button type="button" className="primaryAction" onClick={()=>reset(modal==='rename'?nextName:'')}>换新商品</button></div>
    </Dialog>}
  </main>
}
