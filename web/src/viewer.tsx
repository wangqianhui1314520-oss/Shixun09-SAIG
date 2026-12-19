import {useEffect, useRef, useState, type PointerEvent as ReactPointer} from 'react'
import {
  Check, CheckCircle2, ChevronLeft, ChevronRight, Download, Maximize, Scan, ShieldCheck, Trash2, ZoomIn, ZoomOut
} from 'lucide-react'
import {locationOf, message, post, when, type Exporter, type Item} from './api'
import {Modal, Spinner} from './ui'

export function Viewer({items,index,change,close,review,selected,toggle,exporter,busy,del,term}:{
  items:Item[];index:number;change:(imageId:number)=>void;close:()=>void
  review:(id:number,done:boolean)=>void;selected:Set<number>;toggle:(id:number)=>void
  exporter:Exporter;busy:boolean;del?:()=>void;term:string
}){
  const item=items[index]
  const [working,setWorking]=useState(false)
  const [error,setError]=useState('')
  const [framed,setFramed]=useState(true)
  const [zoom,setZoom]=useState(1)
  const [pos,setPos]=useState({x:0,y:0})
  const grab=useRef<{x:number;y:number}|null>(null)
  const stage=useRef<HTMLDivElement>(null)
  const [rect,setRect]=useState({w:0,h:0})
  const box=item.box
  const [sent,setSent]=useState(0)
  async function report(){
    if (!item.reviewed || parent === window) return
    setError('')
    setWorking(true)
    try {
      const img = new Image()
      img.src='/api/images/'+item.id
      await img.decode()
      const canvas=document.createElement('canvas')
      const scale=Math.min(1,720/Math.max(img.naturalWidth,img.naturalHeight))
      canvas.width=Math.round(img.naturalWidth*scale);canvas.height=Math.round(img.naturalHeight*scale)
      canvas.getContext('2d')!.drawImage(img,0,0,canvas.width,canvas.height)
      const camera=({'CAM-01':'A','CAM-02':'B','CAM-03':'C','CAM-04':'D'} as Record<string,string>)[item.camera_id] || item.camera_id || '?'
      window.parent.postMessage({type:'sentinel-event',module:'09',camera,title:'检索线索复核',
        note:[item.ref,when(item.captured_at),locationOf(item),'人工选择，待核对'].join(' · '),
        image:canvas.toDataURL('image/jpeg',0.8)},'http://127.0.0.1:19000')
      setSent(item.id)
    }catch {setError('证据图读取失败，请重新打开此图。')}finally{setWorking(false)}
  }
  const checked=selected.has(item.id)
  useEffect(()=>{
    const obs=new ResizeObserver(([e])=>setRect({w:e.contentRect.width,h:e.contentRect.height}))
    obs.observe(stage.current!)
    return ()=>obs.disconnect()
  },[])
  function reset(){ setPos({x:0,y:0}); setZoom(1) }
  function move(n:number) {
    if(n<0||n>=items.length||working||busy)return
    reset()
    setError('')
    change(items[n].id)
  }
  function zoomTo(next:number){
    if(next<=1)return reset()
    setZoom(Math.min(5,next))
    setPos(p=>({x:p.x*next/zoom,y:p.y*next/zoom}))
  }
  useEffect(()=>{
    function key(e:KeyboardEvent){
      if(document.querySelector('dialog.confirm[open]'))return
      if(e.key==='ArrowRight')move(index+1)
      if(e.key==='ArrowLeft')move(index-1)
    }
    window.addEventListener('keydown',key)
    return ()=>window.removeEventListener('keydown',key)
  })
  const ratio=Math.min(rect.w/item.width,rect.h/item.height)
  const w=Math.round(item.width*ratio),h=Math.round(item.height*ratio)
  const limit=(x:number,extent:number)=>Math.max(-extent,Math.min(extent,x))
  function drag(e:ReactPointer){
    if(!grab.current)return
    setPos({x:limit(e.clientX-grab.current.x,w*(zoom-1)/2), y:limit(e.clientY-grab.current.y,h*(zoom-1)/2)})
  }
  async function mark(){
    setWorking(true);setError('')
    try { await post('images/'+item.id+'/review',{reviewed:!item.reviewed}); review(item.id,!item.reviewed) }
    catch(e){setError(message(e))}
    finally{setWorking(false)}
  }
  return <Modal title={'图片详情　'+(index+1)+' / '+items.length} close={close} variant="viewer">
    <div className="viewer-inner">
      <div className="canvas">
        <div ref={stage} className="stage" style={{cursor:zoom>1?'grab':'zoom-in'}}
          onPointerDown={e=>{
            if(zoom===1)return
            e.currentTarget.setPointerCapture(e.pointerId)
            grab.current={x:e.clientX-pos.x,y:e.clientY-pos.y}
          }}
          onPointerMove={drag} onPointerCancel={()=>grab.current=null} onPointerUp={()=>grab.current=null}
          onDoubleClick={()=>zoomTo(zoom===1?2:1)}
          onWheel={e=>zoomTo(zoom+(e.deltaY<0?.25:-.25))}>
          <div key={item.id} style={{width:w,height:h,transform:'translate('+pos.x+'px,'+pos.y+'px) scale('+zoom+')'}}>
            <img data-image-id={item.id} data-ref={item.ref} src={'/api/images/'+item.id}
              draggable={false} alt={item.ref+' '+locationOf(item)+' 原图'}/>
            {box&&framed&&<div className="region" style={{left:box[0]*100+'%', top:box[1]*100+'%',width:(box[2]-box[0])*100+'%',height:(box[3]-box[1])*100+'%'}}/>}
          </div>
        </div>
        <button className="step prev" aria-label="上一张" onClick={()=>move(index-1)} disabled={index===0||busy||working}><ChevronLeft/></button>
        <button className="step next" aria-label="下一张" onClick={()=>move(index+1)} disabled={index===items.length-1||busy||working}><ChevronRight/></button>
        <div className="zoom-row">
          <button title="缩小" disabled={zoom===1} onClick={()=>zoomTo(zoom-.5)}><ZoomOut size={18}/></button>
          <span>{Math.round(zoom*100)}%</span>
          <button title="放大" disabled={zoom===5} onClick={()=>zoomTo(zoom+.5)}><ZoomIn size={18}/></button>
          <button title="适应窗口" onClick={reset}><Maximize size={17}/></button>
        </div>
      </div>
      <div className="viewer-side">
        <div className="spread">
          <b className={'tag '+(item.reviewed?'done':'')}><ShieldCheck size={16}/>{item.reviewed?'已复核':'待人工复核'}</b>
          <button className="link" onClick={()=>toggle(item.id)}><span className={'tick '+(checked?'on':'')}>{checked&&<Check size={14}/>}</span>{checked?'已选择':'选择图片'}</button>
        </div>
        <dl>
          <dt>图片编号</dt><dd>{item.ref}{item.match==='weak'&&<span className="weak-label">弱相关</span>}</dd>
          <dt>拍摄时间</dt><dd>{when(item.captured_at)}</dd>
          <dt>摄像头</dt><dd>{[item.camera_name,item.camera_id].filter(Boolean).join(' · ')||'未知点位'}</dd>
          <dt>原图尺寸</dt><dd>{item.width} × {item.height}</dd>
          {term&&<><dt>检索描述</dt><dd>{term}</dd></>}
        </dl>
        {box&&<button className="link" onClick={()=>setFramed(v=>!v)} aria-pressed={framed}><Scan size={17}/>{framed?'隐藏':'显示'}匹配区域</button>}
        <p>{item.match==='weak'?'弱相关候选可能不符合描述，请逐项核对画面。':'结果仅作提示，请人工核对画面。'}复核标记仅表示已查看，不代表自动判定。</p>
        <div className="viewer-actions">
          {error&&<div className="inline-error">{error}</div>}
          <button className={'btn '+(item.reviewed?'':'primary')} onClick={mark} disabled={working}>
            {working?<Spinner/>:<CheckCircle2 size={17}/>}{item.reviewed?'撤销复核':'标记已复核'}
          </button>
          <button className="btn" disabled={busy} onClick={async()=>{
            setError('')
            try {await exporter([item.id],'image')} catch(e){setError(message(e))}
          }}>{busy?<Spinner/>:<Download size={17}/>}导出原图</button>
          {parent !== window && <button className="btn" disabled={working||!item.reviewed||sent===item.id} onClick={report}>
            {sent===item.id?'已发送至综合平台':item.reviewed?'上报至综合平台':'复核后可上报'}
          </button>}
          {del&&<button className="link destructive" onClick={del} disabled={busy||working}><Trash2 size={16}/>从图片库删除</button>}
        </div>
      </div>
    </div>
  </Modal>
}
