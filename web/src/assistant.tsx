import {useEffect, useMemo, useRef, useState} from 'react'
import {
  ArrowUp, CheckCheck, ChevronRight, Clock3, Download, FileImage, Images,
  ListChecks, PanelLeft, PanelRight, Search, ShieldCheck, Sparkles, X
} from 'lucide-react'
import {empty, locationOf, message, post, when,
  type Batch, type Exporter, type Item, type Result} from './api'
import {EnhancementNotice, Spinner} from './ui'
import {Viewer} from './viewer'
import './assistant.css'

type Mode = 'search'|'timeline'|'summary'
type Props = {
  active:Batch; library:boolean; selection:Set<number>; toggle:(id:number)=>void
  loading:boolean; ready:boolean; query:string; result?:Result; error?:string
  search:(text:string)=>void; mark:(id:number,reviewed:boolean)=>void
  exporting:boolean; exporter:Exporter
}
const modes = [
  {id:'search', label:'AI 查图', Icon:Search},
  {id:'timeline', label:'时间线', Icon:Clock3},
  {id:'summary', label:'本批概览', Icon:Images}
] as const

// A blank query reads paginated picture metadata, never visual embeddings.
async function readBatch(batch:Batch, signal:AbortSignal){
  const rows = new Map<number,Item>()
  const changed = new Error('图片库已变化，请刷新页面后重试。')
  for(let page=1;page<=Math.ceil(batch.count/100);page++){
    const res=await post<Result>('search',{...empty,batch_id:batch.id,page,size:100},signal)
    if(res.total!==batch.count)throw changed
    for(const item of res.items)rows.set(item.id,item)
  }
  if(rows.size!==batch.count)throw changed
  return Array.from(rows.values())
}

function compareTime(a:Item,b:Item){
  // Camera timestamps are local wall times, not UTC. Keep unknown times last.
  return Number(!a.captured_at)-Number(!b.captured_at) || a.captured_at.replace('T',' ').localeCompare(b.captured_at.replace('T',' ')) || a.id-b.id
}
function downloadRecords(items:Item[]){
  const cell=(raw:string)=>{
    const text=/^[\s\u0000-\u001f]*[=+\-@]/.test(raw)? "'"+raw:raw
    return '"'+text.replace(/"/g,'""')+'"'
  }
  const rows=[['图片编号','拍摄时间','摄像头编号','点位','复核状态'], ...items.map(it=>[
    it.ref,it.captured_at?when(it.captured_at):'',it.camera_id,it.camera_name,it.reviewed?'已复核':'待复核'
  ])]
  const csv=rows.map(r=>r.map(cell).join(',')).join('\r\n')+'\r\n'
  const href=URL.createObjectURL(new Blob(['\uFEFF',csv],{type:'text/csv;charset=utf-8'}))
  const a=document.createElement('a')
  a.href=href
  a.download='视寻-手选照片时间线.csv'
  document.body.append(a)
  a.click()
  a.remove()
  setTimeout(()=>URL.revokeObjectURL(href),15000)
}

function Overview({items}:{items:Item[]}){
  const groups=new Map<string,{name:string;count:number}>()
  let missingTime=0, missingPlace=0, reviewed=0
  for(const it of items){
    if(!it.captured_at)missingTime++
    if(it.reviewed)reviewed++
    const key=it.camera_id||it.camera_name
    if(!key){missingPlace++;continue}
    const group=groups.get(key)||{name:locationOf(it),count:0}
    group.count++
    groups.set(key,group)
  }
  return <>
    <div className="ai-lead">本批共 <b data-summary-count>{items.length}</b> 张照片</div>
    <p className="ai-dim">统计本批全部照片，包含其他分页，不受当前检索条件影响。</p>
    <div className="ai-stats">
      <div><b>{reviewed}</b>已复核</div><div><b>{missingTime}</b>缺少时间</div><div><b>{missingPlace}</b>缺少点位</div>
    </div>
    <h4>点位分布 <span>{groups.size} 个已知点位</span></h4>
    {Array.from(groups,([id,group])=>({id,...group})).sort((a,b)=>b.count-a.count).map(g=>
      <div className="ai-distribution" key={g.id}>
        <span>{g.name}{g.id!==g.name&&<small> · {g.id}</small>}</span><b>{g.count} 张</b>
        <progress value={g.count} max={items.length}/>
      </div>
    )}
    {!groups.size&&<p className="ai-dim">暂无可统计的点位。</p>}
    <div className="ai-hint"><ListChecks size={16}/><span>{missingTime||missingPlace?
      '缺少时间或点位的图片会被相应筛选条件排除。可随图片导入 metadata.csv 补充记录。':
      '清晰度、遮挡和光线会影响新照片的检索效果。建议先用少量有已知答案的照片试搜。'}</span></div>
  </>
}

export function Assistant({active,library,selection,toggle,loading,ready,query,result,error,
  search,mark,exporter,exporting}:Props){
  const [open,setOpen]=useState(false)
  const [left,setLeft]=useState(false)
  const [mode,setMode]=useState<Mode>(library?'summary':'search')
  const [draft,setDraft]=useState('')
  const [answer,setAnswer]=useState('')
  useEffect(()=>setAnswer(''),[query])
  const [retry,setRetry]=useState(0)
  const [catalog,setCatalog]=useState<{items?:Item[];error?:string;count:number}>()
  const [preview,setPreview]=useState<number>()
  const launcher=useRef<HTMLButtonElement>(null)
  const panel=useRef<HTMLElement>(null)
  const read=open&&(mode==='summary'||(mode==='timeline'&&selection.size>0))
  const loaded=catalog?.count===active.count?catalog:undefined
  const items=useMemo(()=>{
    const visible=new Map(result?.items.map(it=>[it.id,it.reviewed]))
    result?.suggestions?.forEach(it=>visible.set(it.id,it.reviewed))
    return loaded?.items?.map(it=>({...it,reviewed:visible.get(it.id)??it.reviewed}))
  },[loaded,result])
  const ordered=useMemo(()=>(items||[]).filter(it=>selection.has(it.id)).sort(compareTime),[items,selection])
  const index=ordered.findIndex(it=>it.id===preview)
  const stale=!!loaded?.items&&ordered.length!==selection.size
  const unknown=ordered.filter(it=>!it.captured_at).length
  const hasTies=new Set(ordered.filter(it=>it.captured_at).map(it=>it.captured_at)).size<ordered.length-unknown
  const close=()=>{
    setOpen(false)
    setPreview(undefined)
    requestAnimationFrame(()=>launcher.current?.focus({preventScroll:true}))
  }
  useEffect(()=>{
    if(!read){setCatalog(undefined);return}
    const ctl=new AbortController()
    setCatalog(undefined)
    readBatch(active,ctl.signal).then(items=>{
      if(!ctl.signal.aborted)setCatalog({items,count:active.count})
    }).catch(err=>{
      if(!ctl.signal.aborted)setCatalog({error:message(err),count:active.count})
    })
    return ()=>ctl.abort()
  },[read,active.id,active.count,retry])
  useEffect(()=>{
    if(!open)return
    panel.current?.focus({preventScroll:true})
    function escape(e:KeyboardEvent){
      if(e.key==='Escape'&&!document.querySelector('dialog[open]'))close()
    }
    window.addEventListener('keydown',escape)
    return ()=>window.removeEventListener('keydown',escape)
  },[open])
  function review(id:number,value:boolean){
    mark(id,value)
    setCatalog(old=>old?.items?{...old,items:old.items.map(it=>it.id===id?{...it,reviewed:value}:it)}:old)
  }
  function submit(){
    const q=draft.trim()
    if(!q)return
    if(/路线|行踪|跟踪|追踪|同一个人|同一人|身份|轨迹|找这个人|人脸/.test(q)){
      setAnswer('照片只记录拍摄瞬间。请手动勾选要复核的照片，在「时间线」核对拍摄记录；助手不跨图认人或推断行程。')
    }else if(/时间线|按时间排序|整理已选/.test(q)){
      setMode('timeline')
    }else if(/概览|统计|缺少时间|缺少点位|多少张|多少个摄像头/.test(q)){
      setMode('summary')
    }else if(/怎么搜|准确率|准确吗|搜不到|效果|准不准|怎么查/.test(q)){
      setAnswer('新照片可直接检索，但样例命中率不代表其他图库。尽量用“动作＋物品”，如“骑自行车的人”，再添加颜色或点位。结果太少时展开「全部候选」核对。')
    }else{
      if(!ready||loading)return
      setAnswer('')
      search(q)
    }
    setDraft('')
  }
  const side=left?' is-left':''
  return <>
    <button title="打开 AI 助手" aria-label="打开 AI 助手" aria-expanded={open}
      className={'ai-launch'+side} hidden={open} data-assistant-launch ref={launcher}
      onClick={()=>{
        setMode(selection.size?'timeline':library?'summary':'search')
        setOpen(true)
      }}>
      <Sparkles size={20}/><span>AI 助手</span>
      {!!selection.size&&<b>{selection.size}</b>}
    </button>
    {open&&<aside className={'ai-panel'+side} tabIndex={-1} data-assistant aria-label="AI 复核助手" ref={panel}>
      <div className="ai-title">
        <span className="ai-logo"><Sparkles size={21}/></span>
        <div><h3>AI 复核助手</h3><span title={active.name}>{active.name}</span></div>
        <button className="ai-side" aria-label={left?'移到右侧':'移到左侧'} title={left?'移到右侧':'移到左侧'} onClick={()=>setLeft(v=>!v)}>
          {left?<PanelRight size={17}/>:<PanelLeft size={17}/>}
        </button>
        <button onClick={close} aria-label="收起助手" title="收起助手 (Esc)" data-assistant-close><X size={19}/></button>
      </div>
      <div className="ai-tabs" role="group" aria-label="助手功能">
        {modes.filter(m=>!library||m.id!=='search').map(({id,label,Icon})=>
          <button key={id} aria-pressed={mode===id} data-assistant-tab={id} onClick={()=>setMode(id)}>
            <Icon size={15}/>{label}{id==='timeline'&&selection.size>0&&<b>{selection.size}</b>}
          </button>)}
      </div>
      <div key={mode} className="ai-body">
        {mode==='search'?<>
          <div className="ai-lead">想查找什么画面？</div>
          <p className="ai-dim">输入衣着、物品或动作，使用主页的本地检索。查图时将重置已有筛选，搜索当前批次。</p>
          <div className="ai-prompts">
            <button onClick={()=>setDraft('撑黄色雨伞的人')}>撑黄色雨伞的人</button>
            <button onClick={()=>setDraft('东门推自行车的人')}>东门推自行车的人</button>
            <button onClick={()=>setDraft('新照片搜不到怎么办？')}>新照片搜不到怎么办？</button>
          </div>
          <div aria-live="polite">
            {answer?<div className="ai-response">{answer}</div>:!ready?<p className="ai-response">请等待本地模型就绪后查图。</p>:
            loading?<div className="ai-response"><Spinner/> 正在本机检索…</div>:
            error?<p className="ai-response">{error}</p>:query&&result?
            <div className="ai-response">
              <b>「{query}」</b>
              <p>{result.parsed.visual?
                '范围内 '+result.pool_total+' 张，优先结果 '+result.strict_total+' 张。'+
                (result.suggestions?.length?'主页另列 '+result.suggestions.length+' 张弱相关候选，供人工复核。':
                 result.strict_total?'请对照原图逐项核对。':!result.pool_total?'请检查批次和筛选条件。':'可在主页展开全部候选。'):
                '筛选后有 '+result.total+' 张照片。'}</p>
              {result.parsed.visual&&result.enhancement&&<EnhancementNotice info={result.enhancement}/>}
              {result.review_note?<p className="ai-flag">{result.review_note}</p>:result.negative&&<p>请对照原图核实排除条件。</p>}
              <button className="link" onClick={close}>查看主页面<ChevronRight size={15}/></button>
            </div>:<div className="ai-hint"><Clock3 size={16}/><span>手动勾选照片后，在「时间线」查看拍摄时间和点位。也可以在「本批概览」检查缺失记录。</span></div>}
          </div>
        </>:mode==='timeline'&&!selection.size?
          <div className="ai-empty"><FileImage size={32}/><b>还没有勾选照片</b>
            <p>用卡片右上角的方框勾选照片。时间线按拍摄时间从早到晚整理，只收录手动选择的照片。</p>
            <button className="btn" onClick={close}>去选择照片</button>
          </div>:
        loaded?.error||stale?<div className="ai-empty">
          <p>{loaded?.error||'所选照片已变化，请刷新页面后重新选择。'}</p>
          <button className="link" onClick={()=>setRetry(n=>n+1)}>重新读取</button>
        </div>:!loaded?.items?<div className="ai-empty"><Spinner/>正在读取本地记录</div>:
        mode==='summary'?<Overview items={items||[]}/>:<>
          <div className="ai-lead">手选照片 · {ordered.length} 张</div>
          <p className="ai-dim">按拍摄时间从早到晚排列，仅为图片记录，不代表同一人或连续行程。</p>
          {(!!unknown||hasTies)&&<p className="ai-flag">{unknown?unknown+' 张缺少时间，单独列在末尾。':''}{hasTies?'相同时刻按图号并列。':''}</p>}
          <div className="ai-time">
            {ordered.map((it,n)=>{
              const date=it.captured_at.slice(0,10)
              return <div key={it.id}>
                {(!n||date!==ordered[n-1].captured_at.slice(0,10))&&<h4>{date||'时间未知'}</h4>}
                <div className="ai-record">
                  <button data-timeline-id={it.id} title="打开原图复核" onClick={()=>setPreview(it.id)}>
                    <img loading="lazy" alt="" src={'/api/images/'+it.id+'?thumb=1'}/>
                    <span><strong>{it.captured_at?when(it.captured_at).slice(11):'时间未知'}</strong>
                      <span>{locationOf(it)}</span>
                      <small>{it.ref}{it.reviewed&&<><CheckCheck size={13}/>已复核</>}</small>
                    </span>
                  </button>
                  <button aria-label={'取消选择 '+it.ref} title="取消选择此图" onClick={()=>toggle(it.id)}><X size={15}/></button>
                </div>
              </div>
            })}
          </div>
        </>}
      </div>
      {mode==='search'&&<form className="ai-form" onSubmit={e=>{e.preventDefault();submit()}}>
        {!!selection.size&&<p>重新查图会清空勾选，可先导出时间线。</p>}
        <div><input aria-label="向助手描述画面" value={draft} onChange={e=>setDraft(e.target.value)} maxLength={240}
          placeholder="输入画面描述，或问怎么搜…" autoComplete="off"/>
          <button aria-label="发送给助手" type="submit" disabled={!draft.trim()||loading||!ready}><ArrowUp size={19}/></button>
        </div>
      </form>}
      {mode==='timeline'&&!!ordered.length&&!stale&&<div className="ai-actions">
        <button className="btn" onClick={close}>继续勾选</button>
        <button className="btn primary" data-timeline-export onClick={()=>downloadRecords(ordered)}>
          <Download size={15}/>导出时间线 CSV</button>
      </div>}
      <div className="ai-foot"><ShieldCheck size={14}/>本机离线 · 仅供人工复核</div>
    </aside>}
    {open&&mode==='timeline'&&index>=0&&<Viewer items={ordered} index={index} change={setPreview}
      close={()=>setPreview(undefined)} selected={selection} toggle={toggle} review={review}
      exporter={exporter} busy={exporting} term=""/>}
  </>
}
