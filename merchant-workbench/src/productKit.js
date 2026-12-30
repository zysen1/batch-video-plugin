import {encodeScene,clipWindow} from './sceneClip.js'
// Only material explicitly selected here is included. No paths, EXIF, audio, or browser storage.
const MB = 1024*1024
const docTypes = {pdf:'application/pdf',txt:'text/plain',docx:'application/vnd.openxmlformats-officedocument.wordprocessingml.document'}
const imgTypes = {jpg:'image/jpeg', jpeg:'image/jpeg', png:'image/png', webp:'image/webp'}
export const accept = '.jpg,.jpeg,.webp,.png,.mp4,.mov,.webm,.txt,.pdf,.docx,.zip'
export const roleNames = {product:'商品图',detail:'细节图',scene:'场景图'}
const videoTypes = ['mp4','mov','webm']
const clips={mp4:'video/mp4',webm:'video/webm'}
const enc = new TextEncoder()
const dec = new TextDecoder()
const ext = name => name.toLowerCase().split('.').pop()
const fail = message => {throw Error(message)}
export function dataBytes(url) {
  const bin=atob(url.slice(url.indexOf(',')+1))
  return Uint8Array.from(bin, c=>c.charCodeAt(0))
}
export function asURL(bytes, type) {
  let s=''
  for(let i=0;i<bytes.length;i+=32768) s+=String.fromCharCode(...bytes.subarray(i,i+32768))
  return 'data:'+type+';base64,'+btoa(s)
}
export const fileSize = bytes=>bytes>=MB?(bytes/MB).toFixed(1)+' MB':Math.ceil(bytes/1024)+' KB'
export function checkFile(file) {
  const suffix=ext(file.name)
  if(!file.size) fail('文件为空。')
  const kind=Object.hasOwn(imgTypes,suffix)?'image':videoTypes.includes(suffix)?'video':Object.hasOwn(docTypes,suffix)?'doc':null
  if(!kind)fail('请选择 JPG、PNG、WebP、MP4、MOV、WebM、PDF、DOCX 或 TXT。')
  const max={image:16,video:256,doc:8}[kind]
  if(file.size>max*MB)fail('文件超过 '+max+' MB，请先压缩。')
  return {kind,suffix}
}
function when(el,success,start) {
  return new Promise((done,reject)=>{
    const finish=ok=>{clearTimeout(timer);el.onerror=el[success]=null;ok?done():reject(Error('无法读取文件。视频可转成 H.264 MP4 后再试。'))}
    const timer=setTimeout(()=>finish(false),17000)
    el.onerror=()=>finish(false)
    el[success]=()=>finish(true)
    start()
  })
}
async function thumbnail(file, isMovie, pos, portion, progress) {
  const media = document.createElement(isMovie?'video':'img')
  const url=URL.createObjectURL(file)
  try {
    if(isMovie){media.muted=true;media.playsInline=true;media.preload='auto'}
    await when(media,isMovie?'onloadeddata':'onload',()=>{media.src=url})
    if(isMovie&&media.duration===Infinity)await when(media,'onseeked',()=>{media.currentTime=1e8})
    if(isMovie && Number.isFinite(media.duration)&&media.duration>0.2){
      const {start,length}=clipWindow(media.duration,portion)
      await when(media,'onseeked',()=>{media.currentTime=Math.max(.001,Math.min(media.duration-.05,start+length*pos))})
    }
    const width=isMovie?media.videoWidth:media.naturalWidth,height=isMovie?media.videoHeight:media.naturalHeight
    if(Math.min(width,height)<240)fail('图片或视频短边不足 240 像素，请使用清晰原图。')
    if(Math.max(width,height)>4*Math.min(width,height))fail("图片长宽比请控制在 4∶1 以内。")
    if(width*height>64e6)fail('图片分辨率过高，请先缩小。')
    const canvas=document.createElement('canvas')
    const ctx=canvas.getContext('2d')
    // Keep transparency where possible and cap the total of eight photos to leave message room.
    const format=file.type==='image/png'||file.type==='image/webp'?'image/webp':'image/jpeg'
    for(let i=0;i<6;i++){
      const scale=Math.min(1,Math.max(240/Math.min(width,height),1800*Math.pow(.86,i)/Math.max(width,height)))
      canvas.width=Math.round(width*scale);canvas.height=Math.round(height*scale)
      ctx.drawImage(media,0,0,canvas.width,canvas.height)
      let dataURL=canvas.toDataURL(format,.92-i*.065)
      if(dataURL.startsWith('data:image/png')&&dataURL.length>530000){
        ctx.globalCompositeOperation='destination-over';ctx.fillStyle='white';ctx.fillRect(0,0,canvas.width,canvas.height)
        dataURL=canvas.toDataURL('image/jpeg',.92-i*.065)
      }
      if(dataURL.length>64 && dataURL.length<530000){
        let motion=null
        const seconds=isMovie?media.currentTime.toFixed(1):null
        if(isMovie){
          const {blob,...window}=await encodeScene(media,portion,progress)
          motion={...window,url:asURL(new Uint8Array(await blob.arrayBuffer()),blob.type),size:blob.size,suffix:blob.type==='video/mp4'?'mp4':'webm'}
        }
        return {dataURL, motion, width:canvas.width,height:canvas.height, match:format,
          suffix:dataURL.includes('image/webp;')?'webp':dataURL.includes('image/png;')?'png':'jpg',
          seconds}
      }
    }
    fail('无法压到合适的发送大小，请更换清晰、裁切后的商品图。')
  } finally {
    if(isMovie){media.removeAttribute('src');media.load()}
    URL.revokeObjectURL(url)
  }
}
export async function readAsset(file,pos=.38,portion=0,progress){
  const {kind,suffix}=checkFile(file)
  if(kind==='doc'){
    const bytes = new Uint8Array(await file.arrayBuffer())
    if(suffix==='pdf' && dec.decode(bytes.slice(0,5))!=='%PDF-')fail('PDF 文件头无效。')
    if(suffix==='docx' && dec.decode(bytes.slice(0,2))!=='PK')fail('请选用标准 Word 文档。')
    if(suffix==='txt' && bytes.includes(0))fail('请将文本另存为 UTF-8。')
    return {kind,suffix,name:file.name,dataURL:asURL(bytes,docTypes[suffix]),size:file.size}
  }
  const shot=await thumbnail(file,kind==='video',pos,portion,progress)
  return {kind,name:file.name,role:kind==='video'?'scene':/detail|close|细节|特写/i.test(file.name)?'detail':/scene|场景/i.test(file.name)?'scene':'product',
    ...shot,file:kind==='video'?file:null,pos,size:shot.motion?.size||dataBytes(shot.dataURL).length}
}
export function addAsset(rows,asset){
  if(rows.some(x=>(x.motion?.url||x.dataURL)===(asset.motion?.url||asset.dataURL)))fail('已添加相同内容。')
  const docs=rows.filter(x=>x.kind==='doc').length
  if(asset.kind==='doc'?docs>=3:rows.length-docs>=8)fail('每款商品最多 8 份图片或视频、3 份资料。')
  if(asset.kind==='video'&&rows.filter(x=>x.kind==='video').length>=3)fail('每款商品最多选 3 个视频。')
  if(rows.reduce((n,x)=>n+x.size,asset.size)>18*MB)fail('本次资料超过 18 MB，请拆分规格文件。')
  const result=[...rows,asset]
  return result.sort((a,b)=>Number(a.kind==='doc')-Number(b.kind==='doc'))
}
export function filesFor(rows,includeMotion=false) {
  const primary=rows.findIndex(row=>row.kind!=='doc'&&row.role==='product')
  const ordered=primary>0?[rows[primary],...rows.slice(0,primary),...rows.slice(primary+1)]:rows
  return ordered.map((row,i)=>includeMotion&&row.kind==='video'&&row.motion?{
    name:'video-'+(i+1)+'.'+row.motion.suffix,role:'scene',frame:false,...(row.simulation?{simulation:true}:{}),dataURL:row.motion.url
  }:({
    name:(row.kind==='doc'?'spec':'image')+'-'+(i+1)+'.'+row.suffix,
    role:row.kind==='doc'?'spec':row.role,
    frame:row.kind==='video'||row.frame===true,
    dataURL:row.dataURL,
  }))
}
export const manifestFor=(rows,includeMotion=false)=>filesFor(rows,includeMotion).map(({dataURL,...description})=>description)
const crcTable=Uint32Array.from({length:256},(_,i)=>{let v=i;for(let k=0;k<8;k++)v=(v&1)?0xedb88320^(v>>>1):v>>>1;return v})
function crc32(bytes){let v=-1;for(const n of bytes)v=crcTable[(v^n)&255]^(v>>>8);return (v^-1)>>>0}
function chunk(size,fields){
  const bytes=new Uint8Array(size),view=new DataView(bytes.buffer)
  for (const [offset,value,wide] of fields) view[wide?'setUint32':'setUint16'](offset,value,true)
  return bytes
}
// We write a small ZIP with stored entries. This is also a ready-to-use --assets folder.
export function makeKit({product,market,pitch='',brandName='',specs='',rows},includeMotion=true){
  const materials=filesFor(rows,includeMotion)
  const profile={version:1,product,market,pitch,brandName,specs,materials:manifestFor(rows,includeMotion)}
  const files=[['product.json',enc.encode(JSON.stringify(profile,null,2))]]
  const items=materials.filter(x=>x.role!=='spec').map(({name,role})=>({file:name,role}))
  const videos=items.filter(x=>x.file.startsWith('video-'))
  const images=items.filter(x=>!x.file.startsWith('video-'))
  if(items.length){
    const name=/^https:/i.test(product)||!product.trim()?'Product':product.trim().slice(0,120)
    files.push(['assets.json',enc.encode(JSON.stringify({name,images,...(videos.length?{videos}:{}),...(materials.some(f=>f.simulation)?{simulation:true}:{})},null,2))])
  }
  for(const file of materials)files.push([file.name,dataBytes(file.dataURL)])
  let offset=0,centralSize=0
  const local=[],central=[]
  for(const [filename,bytes] of files) {
    const name=enc.encode(filename),crc=crc32(bytes)
    const common=[[4,20],[6,2048],[12,33],[14,crc,true],[18,bytes.length,true],[22,bytes.length,true],[26,name.length]]
    local.push(chunk(30,[[0,0x04034b50,true],...common]),name,bytes)
    central.push(chunk(46,[[0,0x02014b50,true],[4,20],...common.map(([n,...rest])=>[n+2,...rest]),[42,offset,true]]),name)
    offset+=30+name.length+bytes.length
    centralSize+=46+name.length
  }
  return new Blob([...local,...central,chunk(22,[[0,0x06054b50,true],[8,files.length],[10,files.length],[12,centralSize,true],[16,offset,true]])],{type:'application/zip'})
}
export async function unpackKit(blob) {
  const bad=()=>fail('仅支持本工作台保存的完整商品资料包。')
  if(blob.size<52||blob.size>19*MB) bad()
  const buf=await blob.arrayBuffer(), v=new DataView(buf), dict=new Map(), headers=[]
  const word=n=>v.getUint16(n,true), dword=n=>v.getUint32(n,true)
  let off=0
  while(off+30<buf.byteLength && dword(off)===0x04034b50){
    const size=dword(off+18),len=word(off+26),end=off+30+len
    if(dict.size>=13||word(off+6)!==2048||word(off+8)||word(off+28)||dword(off+22)!==size||end+size>buf.byteLength||len>32)bad()
    const name=dec.decode(new Uint8Array(buf,off+30,len))
    const raw=new Uint8Array(buf,end,size)
    if(!/^(?:(?:product|assets)\.json|(?:spec|image)-\d+\.(?:jpg|webp|png|pdf|txt|docx)|video-\d+\.(?:mp4|webm))$/.test(name)||dict.has(name)||crc32(raw)!==dword(off+14))bad()
    headers.push(off)
    dict.set(name,raw);off=end+size
  }
  const trailer=buf.byteLength-22
  if(dword(trailer)!==0x06054b50||dword(trailer+16)!==off||word(trailer+10)!==dict.size||!dict.has('product.json')||dict.get('product.json').length>32000)bad()
  // Our stored ZIP format has no comments, extras, data descriptors or split disks.
  if(dword(trailer+4)||word(trailer+8)!==dict.size||word(trailer+20)||dword(trailer+12)!==trailer-off)bad()
  for(const local of headers){
    const len=word(local+26)
    if(off+46+len>trailer||dword(off)!==0x02014b50||dword(off+42)!==local||
        word(off+30)||word(off+32)||word(off+34))bad()
    for(let j=4;j<28;j++)if(v.getUint8(local+j)!==v.getUint8(off+j+2))bad()
    for(let j=0;j<len;j++)if(v.getUint8(local+30+j)!==v.getUint8(off+46+j))bad()
    off+=46+len
  }
  if(off!==trailer)bad()
  let p
  try{p=JSON.parse(dec.decode(dict.get('product.json')))}catch{bad()}
  if(p?.version!==1||!['US','GB','DE','JP'].includes(p.market)||!Array.isArray(p.materials)||p.materials.length>11)bad()
  for(const [key,max] of Object.entries({product:2048,pitch:180,brandName:80,specs:700}))if(typeof p[key]!=='string'||p[key].length>max)bad()
  const seen=new Set()
  const files=p.materials.map((entry,i)=>{
    if(!entry||typeof entry.name!=='string')bad()
    const {name,role,frame=false}=entry
    const movie=name.startsWith('video-')
    if(movie&&(role!=='scene'||frame))bad()
    if('simulation' in entry&&(!movie||typeof entry.simulation!=='boolean'))bad()
    if(typeof frame!=='boolean'||(role==='spec'&&frame)||!name.startsWith((movie?'video-':role==='spec'?'spec-':'image-')+(i+1)+'.'))bad()
    if(!dict.has(name)||seen.has(name)||!movie&&!(role==='spec'?name.startsWith('spec-'):name.startsWith('image-')&&Object.hasOwn(roleNames,role)))bad()
    seen.add(name)
    const type=(movie?clips:role==='spec'?docTypes:imgTypes)[ext(name)]
    if(!type)bad()
    return {name,role,type,frame,...(entry.simulation?{simulation:true}:{}),bytes:dict.get(name)}
  })
  const visuals=files.filter(f=>f.role!=='spec')
  if(dict.has('assets.json')!==!!visuals.length||dict.size!==files.length+1+Number(!!visuals.length))bad()
  if(visuals.length){
    let manifest
    if(dict.get('assets.json').length>32000)bad()
    try{manifest=JSON.parse(dec.decode(dict.get('assets.json')))}catch{bad()}
    if(!!manifest?.simulation!==files.some(f=>f.simulation))bad()
    for(const key of ['images','videos']){
      const list=manifest?.[key]??[], expected=visuals.filter(x=>x.name.startsWith(key==='videos'?'video-':'image-'))
      if(!Array.isArray(list)||list.length!==expected.length||(key==='videos'&&list.length>3)||
        list.some((item,i)=>item?.file!==expected[i].name||item.role!==expected[i].role))bad()
    }
  }
  return {product:p.product,market:p.market,brandName:p.brandName,pitch:p.pitch,specs:p.specs,files}
}
