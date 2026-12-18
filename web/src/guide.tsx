import {useEffect, useRef, useState} from 'react'
import {
  ArrowRight, ArrowLeft, Camera, Check, CircleCheck, Clock3,
  Info, MousePointerClick, ScanLine, Search, Download
} from 'lucide-react'
import './guide.css'
import {formats} from './api'

const key='shixun:onboarding:v1'
function visit(value?:string){
  // Some offline/private browsers disable one or both storage APIs.
  for(const name of ['localStorage','sessionStorage'] as const){
    try{
      if(value) {window[name].setItem(key,value); return value}
      const saved=window[name].getItem(key)
      if(saved)return saved
    }catch{ /* Try the next store; never block the app. */ }
  }
}
export const firstVisit=()=>!visit()
export const saveVisit=(complete:boolean)=>visit(complete?'complete':'skipped')

// A deliberately isolated exercise, not a live search or a source of app rankings.
// Vite includes the six original AI samples as local assets, even on a clean install.
const photos=[
  {id:'SX011',camera:'CAM-01',time:'15:21:02',src:new URL('../../demo_images/SX011.png',import.meta.url).href,alt:'红外套和白衬衫两人同行，白衬衫的人背黑包'},
  {id:'SX001',camera:'CAM-01',time:'17:48:56',src:new URL('../../demo_images/SX001.png',import.meta.url).href,alt:'穿红外套的人背着黑色双肩包'},
  {id:'SX014',camera:'CAM-01',time:'13:48:31',src:new URL('../../demo_images/SX014.png',import.meta.url).href,alt:'穿白色上衣的人背着黑包'},
  {id:'SX013',camera:'CAM-03',time:'14:59:59',src:new URL('../../demo_images/SX013.png',import.meta.url).href,alt:'红衣人提着白色包'},
  {id:'SX007',camera:'CAM-02',time:'16:55:40',src:new URL('../../demo_images/SX007.png',import.meta.url).href,alt:'两人分别撑着红伞和灰伞'},
  {id:'SX003',camera:'CAM-03',time:'17:26:12',src:new URL('../../demo_images/SX003.png',import.meta.url).href,alt:'身穿黄色雨衣的行人'},
]
const locations:Record<string,string>={'CAM-01':'东门','CAM-02':'西门','CAM-03':'广场'}
const stages=['中文检索','条件筛选','人工复核','图片导出']
const correct=photos[1]
const task='穿红外套、背黑色双肩包的人'

export function Guide({finish}:{finish:(completed:boolean)=>void}){
  const [step,setStep]=useState(0)
  const [searched,setSearched]=useState(false)
  const [camera,setCamera]=useState('')
  const [time,setTime]=useState('')
  const [choice,setChoice]=useState('')
  const [checked,setChecked]=useState(false)
  const [exported,setExported]=useState(false)
  const panel=useRef<HTMLDivElement>(null)
  const filtered=camera==='CAM-01' && time==='afternoon'
  const matched=choice===correct.id
  const ready=[true,searched,filtered,matched,exported][step]
  const visible=photos.filter(p=>(!camera||p.camera===camera)&&
    (!time||(time==='afternoon'?p.time>='15:00'&&p.time<'18:00':p.time<'15:00')))
  useEffect(()=>{
    const box=panel.current
    if(!box)return
    box.scrollTop=0
    // The parent opens its native dialog in the same effect cycle.
    queueMicrotask(()=>box.querySelector('h2')?.focus({preventScroll:true}))
  },[step])
  return <>
    <div className="guide-body" data-guide-step={step} ref={panel}>
      {step>0&&<ol className="guide-progress" aria-label="练习进度">
        {stages.map((label,i)=><li key={label} aria-current={step===i+1?'step':undefined}
          className={i<step?'reached':''}><span>{i+1<step?<Check size={13}/>:i+1}</span>{label}</li>)}
      </ol>}
      {step===0&&<div className="guide-intro">
        <div className="guide-cover" aria-hidden="true">
          {[photos[5],correct,photos[4]].map(p=><img src={p.src} key={p.id} alt=""/>)}
          <span><ScanLine size={27}/></span>
        </div>
        <h2 tabIndex={-1}>用一句话，找到你要的图片</h2>
        <p>用 6 张 AI 合成图练习搜索、筛选、复核和导出。<br/>全程约 1 分钟，不会改动你的图库。</p>
        <small>以后可在右上角「帮助」中重新体验。</small>
      </div>}
      {step===1&&<>
        <h2 tabIndex={-1}>用衣着和物品描述画面</h2>
        <p>平时可直接在搜索框输入中文。现在点击「搜索」，看看这句话会找到哪些候选图。</p>
        <div className="guide-search">
          <Search size={18}/><span>{task}</span>
          <button data-guide-query className="btn primary" disabled={searched} onClick={()=>setSearched(true)}>{searched?'已搜索':'搜索'}</button>
        </div>
        {!searched&&<div className="guide-await"><MousePointerClick size={23}/>点击蓝色搜索按钮，查看练习结果</div>}
      </>}
      {step===2&&<>
        <h2 tabIndex={-1}>用时间和摄像头缩小范围</h2>
        <p>已知拍摄地点是<b>东门</b>，时间在<b>15:00–18:00</b>。试着选出这两个条件。</p>
        <div className="guide-selects">
          <label><Clock3 size={16}/><select aria-label="练习时段" data-guide-time value={time} onChange={e=>setTime(e.target.value)}>
            <option value="">全部时段</option><option value="before">15:00 前</option><option value="afternoon">15:00–18:00</option>
          </select></label>
          <label><Camera size={16}/><select aria-label="练习摄像头" data-guide-camera value={camera} onChange={e=>setCamera(e.target.value)}>
            <option value="">全部摄像头</option>
            {Object.entries(locations).map(([id,name])=><option key={id} value={id}>{name}</option>)}
          </select></label>
        </div>
      </>}
      {((step===1&&searched)||step===2)&&<>
        <div className="guide-count" role="status">练习候选 · {step===1?photos.length:visible.length} 张</div>
        <div className="guide-grid">{(step===1?photos:visible).map(p=>
          <figure key={p.id}><img alt={p.alt} src={p.src}/><figcaption>{locations[p.camera]} <time>{p.time}</time></figcaption></figure>
        )}</div>
        {step===2&&!visible.length&&<div className="guide-await">这个组合没有候选图，请调整条件。</div>}
        {step===1?<Note ok>候选图不一定完全符合描述。下一步，先排除时间和地点不符的图片。</Note>:
          filtered?<Note ok>从 6 张缩小到 2 张。现在可以逐张核对了。</Note>:
          <Note>请选择「东门」和「15:00–18:00」，两个条件会同时生效。</Note>}
      </>}
      {step===3&&<>
        <h2 tabIndex={-1}>哪张图里，红衣和黑包属于同一个人？</h2>
        <p>点击你认为符合描述的图片。实际检索时，点开候选图可以放大查看。</p>
        <div className="guide-pairs">
          {visible.map((p,i)=><button key={p.id} data-guide-pick={p.id} aria-pressed={choice===p.id}
            className={choice===p.id?matched?'right':'retry':''} onClick={()=>setChoice(p.id)}>
            <img src={p.src} alt={p.alt}/>
            <span>{i===0?'A':'B'}　{p.time}{choice===p.id&&(matched?<CircleCheck size={16}/>:<Info size={16}/>)}</span>
          </button>)}
        </div>
        <div aria-live="polite" data-guide-feedback>
          {!choice?<Note>检索结果只作提示，最终请对照原图人工复核。</Note>:matched?
            <Note ok>选对了！穿红外套的人也背着黑色双肩包。</Note>:
            <Note warn>这张图的黑包在白衣人身上。再看另一张试试。</Note>}
        </div>
      </>}
      {step===4&&<>
        <h2 tabIndex={-1}>{exported?'练习完成，试试自己的图片吧':'勾选图片，练习导出'}</h2>
        <p>{exported?'在智能检索页拖入图片或选择文件夹，支持 '+formats+'。附加 CSV 清单可补充拍摄时间和摄像头信息。':'点击图片右上角的方框，再点击「导出所选」。这里是模拟练习，不会生成文件或导出记录。'}</p>
        <div className="guide-export-row">
          <button data-guide-check className="guide-check" aria-label="选择练习图片" disabled={exported}
            aria-pressed={checked} onClick={()=>setChecked(!checked)}>
            <img src={correct.src} alt={correct.alt}/><span>{checked&&<Check size={15}/>}</span>
          </button>
          <div>
            <strong>东门 · {correct.time}</strong>
            <button className="btn primary" data-guide-export disabled={!checked||exported} onClick={()=>setExported(true)}>
              {exported?<><CircleCheck size={16}/>模拟导出成功</>:<><Download size={16}/>导出所选 ({Number(checked)})</>}
            </button>
          </div>
        </div>
        <div aria-live="polite">{exported?
          <Note ok>正式导出的 ZIP 包含图片和 CSV 清单，可从「导出记录」再次下载。</Note>:
          <Note>只需一张时，也可在图片详情里选择「导出原图」。</Note>}</div>
      </>}
    </div>
    <div className="guide-actions">
      {step===4&&exported?<span style={{marginRight:'auto'}}/>:
        <button className="link" data-guide-skip onClick={()=>finish(false)}>跳过引导</button>}
      {step>0&&<button className="btn" data-guide-back onClick={()=>setStep(step-1)}><ArrowLeft size={15}/>上一步</button>}
      <button className="btn primary" data-guide-next disabled={!ready} onClick={()=>step===4?finish(true):setStep(step+1)}>
        {step===0?'开始练习':step===4?'完成引导':'下一步'}{step===4?<Check size={16}/>:<ArrowRight size={16}/>}
      </button>
    </div>
  </>
}

function Note({ok,warn,children}:{ok?:boolean;warn?:boolean;children:React.ReactNode}){
  return <div className={'guide-note '+(ok?'right':warn?'retry':'')}>
    {ok?<CircleCheck size={17}/>:<Info size={17}/>}<span>{children}</span>
  </div>
}
