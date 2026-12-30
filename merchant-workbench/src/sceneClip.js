// Re-encode ONLY the visible frames into a fresh local clip. Never copy source audio,
// media metadata, file paths or URLs into a message or a product kit.
import {Muxer,ArrayBufferTarget} from 'mp4-muxer'

export function clipWindow(duration,portion=0) {
  if (!Number.isFinite(duration)||duration<1) throw Error('需要至少 1 秒的可读取使用视频。')
  const length=Math.min(8,duration)
  const start=Math.max(0,duration-length)*Math.max(0,Math.min(1,portion))
  return {start,length}
}
const fps=24
function seek(media,seconds){
  if (Math.abs(media.currentTime-seconds)<.00001&&media.readyState>=2&&!media.seeking)return Promise.resolve()
  return new Promise((resolve,reject)=>{
    const finish=success=>{clearTimeout(t);media.onerror=media.onseeked=null;success?resolve():reject(Error('无法读取这段画面，请转成 H.264 MP4 再试。'))}
    const t=setTimeout(()=>finish(false),6500)
    media.onseeked=()=>finish(true)
    media.onerror=()=>finish(false)
    media.currentTime=seconds
  })
}
async function transcode(video,canvas,range,draw,progress){
  if(!globalThis.VideoEncoder||!globalThis.VideoFrame)return
  const {width,height}=canvas
  const config={codec:'avc1.42001f',width,height,framerate:fps,bitrate:1500000,avc:{format:'avc'},latencyMode:'realtime'}
  if(!(await VideoEncoder.isConfigSupported(config)).supported)return
  const mux=new Muxer({target:new ArrayBufferTarget(),video:{codec:'avc',width,height,frameRate:fps},fastStart:'in-memory',firstTimestampBehavior:'offset'})
  let error
  const encoder=new VideoEncoder({output:(data,meta)=>mux.addVideoChunk(data,meta),error:e=>{error=e}})
  try{
    encoder.configure(config)
    const end=Math.floor(range.length*fps)
    for(let i=0;i<end;i++){
      if(i%6===0)progress(Math.floor(100*i/end))
      if(error)throw error
      await seek(video,range.start+i/fps)
      draw()
      const frame=new VideoFrame(canvas,{timestamp:Math.round(i*1e6/fps),duration:Math.round(1e6/fps)})
      try{encoder.encode(frame,{keyFrame:i%48===0})}finally{frame.close()}
      if(encoder.encodeQueueSize>10)await encoder.flush()
    }
    await encoder.flush()
    if(error)throw error
    mux.finalize()
    return new Blob([mux.target.buffer],{type:'video/mp4'})
  }finally{if(encoder.state!=='closed')encoder.close()}
}
async function record(video,canvas,range,draw,progress){
  if(!globalThis.MediaRecorder||!canvas.captureStream)throw Error('当前环境无法保留视频动作。请在豆包工作对话中附上实拍视频。')
  const mimeType=['video/webm;codecs=vp8','video/webm;codecs=vp9','video/mp4'].find(t=>MediaRecorder.isTypeSupported(t))
  if(!mimeType)throw Error('无法导出静音片段，请在豆包工作对话中附上原视频。')
  await seek(video,range.start)
  draw()
  const stream=canvas.captureStream(fps)
  let recorder,raf,timeout
  try{
    recorder=new MediaRecorder(stream,{mimeType,videoBitsPerSecond:1300000})
    const chunks=[]
    return await new Promise((resolve,reject)=>{
      const stop=()=>{if(recorder.state!=='inactive')recorder.stop()}
      const fail=()=>{reject(Error('视频剪辑中断，请保持工作台在前台后重试。'));stop()}
      let frames=0
      recorder.ondataavailable=e=>{if(e.data.size)chunks.push(e.data)}
      recorder.onerror=fail
      recorder.onstop=()=>frames<5||video.currentTime-range.start<range.length-.3 ?
        reject(Error('画面不足，请换一段连贯视频。')):resolve(new Blob(chunks,{type:mimeType.split(';')[0]}))
      video.onerror=fail
      video.onended=stop
      const tick=()=>{draw();frames++;if(frames%5===0)progress(Math.min(99,Math.floor(100*(video.currentTime-range.start)/range.length)));if(video.currentTime>=range.start+range.length-.023)stop();else raf=requestAnimationFrame(tick)}
      recorder.start()
      video.play().then(tick,fail)
      timeout=setTimeout(fail,range.length*1000+6000)
    })
  }finally{
    video.onended=video.onerror=null;video.pause();cancelAnimationFrame(raf);clearTimeout(timeout)
    if(recorder?.state==='recording')recorder.stop()
    stream.getTracks().forEach(t=>t.stop())
  }
}
export async function encodeScene(video,portion=0,progress=()=>{}) {
  const range=clipWindow(video.duration,portion)
  const scale=Math.min(1,1280/Math.max(video.videoWidth,video.videoHeight))
  const canvas=document.createElement('canvas')
  canvas.width=2*Math.round(video.videoWidth*scale/2)
  canvas.height=2*Math.round(video.videoHeight*scale/2)
  const ctx=canvas.getContext('2d',{alpha:false})
  const draw=()=>ctx.drawImage(video,0,0,canvas.width,canvas.height)
  progress(0)
  let blob
  try{blob=await transcode(video,canvas,range,draw,progress)}catch{/* Some webviews expose WebCodecs without AVC. */}
  if(!blob)blob=await record(video,canvas,range,draw,progress)
  if(blob.size<512||blob.size>3600000)throw Error('片段大小异常，请换一段更短的使用视频。')
  return {...range,blob,portion,originalDuration:video.duration}
}
