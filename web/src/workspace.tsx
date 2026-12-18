import {useEffect,useRef,useState} from 'react'
import {
  ArrowDownWideNarrow, CalendarDays, Cctv, Check, CheckCheck, ChevronDown, ChevronLeft,
  ChevronRight, CircleX, Clock3, Database, Download, Expand, FolderOpen,
  ImagePlus, LayoutGrid, Grid3X3, RotateCcw, Search, ShieldCheck, Trash2
} from 'lucide-react'
import {empty, locationOf, message, post, remove, seconds, when,
  type Batch, type Exporter, type Filters, type Item, type Notify, type Result, type State} from './api'
import {Blank, Confirm, Dropdown, EnhancementNotice, Spinner} from './ui'
import {Viewer} from './viewer'
import {Assistant} from './assistant'
import {QuickPick} from './importer'

const examples=['下午3点后穿红外套、背黑色双肩包的人','穿黄色雨衣的人','东门推自行车的人','穿蓝外套撑红伞的人','拉着银色行李箱的人']
const SIZE=24

function TimeRange({start,end,change}:{start:string;end:string;change:(s:string,e:string)=>void}){
  const [open,setOpen]=useState(false)
  const [from,setFrom]=useState(start)
  const [to,setTo]=useState(end)
  const ref=useRef<HTMLDivElement>(null)
  useEffect(()=>{
    if(!open)return
    const close=(e:PointerEvent)=>{if(!ref.current?.contains(e.target as Node))setOpen(false)}
    document.addEventListener('pointerdown',close)
    return ()=>document.removeEventListener('pointerdown',close)
  },[open])
  const invalid=!!from&&!!to&&to<=from
  return <div className="time-picker" ref={ref} onKeyDown={e=>{if(e.key==='Escape')setOpen(false)}}>
    <button className={'ctrl time-toggle'+(start||end?' active':'')} type="button" aria-expanded={open}
      onClick={()=>{setFrom(start);setTo(end);setOpen(v=>!v)}}>
      <Clock3 size={16}/><span>{start||end?(start||'00:00')+' – '+(end||'24:00'):'全部时段'}</span><ChevronDown className="arrow" size={15}/>
    </button>
    {open&&<div className="time-dropdown">
      <div className="row">
        <label className="field"><span>开始时间</span><input type="time" value={from} onChange={e=>setFrom(e.target.value)}/></label>
        <label className="field"><span>结束时间</span><input type="time" value={to} onChange={e=>setTo(e.target.value)}/></label>
      </div>
      {invalid&&<p className="inline-error">结束时间应晚于开始时间</p>}
      <div className="spread">
        <button className="link" onClick={()=>{change('','');setOpen(false)}}>清除时间</button>
        <button className="btn primary" disabled={invalid} onClick={()=>{change(from,to);setOpen(false)}}>确定</button>
      </div>
    </div>}
  </div>
}

function SearchBox({active,batches,filters,apply,switchTo,loading,importData,ready,quickImport}:{
  active:Batch;batches:Batch[];filters:Filters;apply:(v:Filters)=>void;switchTo:(n:number)=>void;loading:boolean;importData:()=>void
  ready:boolean;quickImport:(files:File[])=>void
}){
  const [term,setTerm]=useState(filters.query)
  const [queued,setQueued]=useState<Filters>()
  const [compact,setCompact]=useState(()=>window.matchMedia('(max-width: 700px)').matches)
  const queryRef=useRef<HTMLInputElement>(null)
  const dateRef=useRef<HTMLInputElement>(null)
  const editing=term.trim()!==filters.query
  useEffect(()=>{setTerm(filters.query)},[filters.query])
  useEffect(()=>{
    const small=window.matchMedia('(max-width: 700px)')
    const changed=()=>setCompact(small.matches)
    small.addEventListener('change',changed)
    return ()=>small.removeEventListener('change',changed)
  },[])
  useEffect(()=>{
    if(ready&&queued){setQueued(undefined);apply(queued)}
  },[ready,queued,apply])
  function run(update:Partial<Filters>={}){
    const next={...filters,query:term.trim(),...update}
    setTerm(next.query)
    if(!ready&&next.query){
      setQueued(next)
      if(next.date!==filters.date||next.start!==filters.start||next.end!==filters.end||next.camera_id!==filters.camera_id)
        apply({...next,query:''})
      return
    }
    setQueued(undefined)
    apply(next)
  }
  function reset(){setQueued(undefined);setTerm('');apply(empty)}
  return <div className="panel console">
    <form className="search-bar" onSubmit={e=>{e.preventDefault();run()}} role="search">
      <Search className="bar-icon" size={23}/>
      <input type="text" ref={queryRef} placeholder={compact?'输入中文描述查找图片':'输入中文描述查找图片，例如：下午 3 点后穿红外套、背黑色双肩包的人'}
        autoComplete="off" value={term} aria-label="图片描述" maxLength={240} onChange={e=>{setQueued(undefined);setTerm(e.target.value)}}/>
      {!!term&&<button className="clear" type="button" title="清空描述" aria-label="清空描述" onClick={()=>{setTerm('');run({query:''});queryRef.current?.focus()}}><CircleX size={17}/></button>}
      <button className="search-submit" type="submit" disabled={loading&&!editing}>{loading&&!editing?<><Spinner/>检索中</>:'搜索'}</button>
    </form>
    {editing&&!queued&&<div className="draft-note" role="status">
      <span>新描述尚未提交。{filters.query?'当前检索：「'+filters.query+'」':'当前未使用文字描述。'}</span>
      <button type="button" className="link" onClick={()=>setTerm(filters.query)}>恢复输入</button>
    </div>}
    {!ready&&<div className="warmup" role="status"><Spinner/>
      {queued?'已收到描述，待本地模型就绪后自动检索。':'本地模型正在加载，期间可浏览、筛选图片，或先输入描述。'}
      {queued&&<button className="link" onClick={()=>setQueued(undefined)}>取消等待</button>}
    </div>}
    <div className="examples"><span>试试搜</span>
      {examples.map((eg,i)=><button key={eg} className={'sample sample-'+i} title={eg} onClick={()=>run({query:eg})}>{eg}</button>)}
    </div>
    <div className="filters">
      <Dropdown value={String(active.id)} label="当前批次" icon={<Database size={16}/>} onChange={s=>switchTo(Number(s))}>
        {batches.map(b=><option key={b.id} value={b.id}>{b.name}</option>)}
      </Dropdown>
      <div className={'ctrl date-picker'+(filters.date?' active':'')}>
        <CalendarDays size={16}/><span>{filters.date||'全部日期'}</span><ChevronDown className="arrow" size={15}/>
        <input ref={dateRef} type="date" aria-label="选择日期" value={filters.date} onClick={()=>{
          try {dateRef.current?.showPicker?.()} catch { /* native fallback */ }
        }} onChange={e=>run({date:e.target.value})}/>
      </div>
      <TimeRange start={filters.start} end={filters.end} change={(start,end)=>run({start,end})}/>
      <Dropdown value={filters.camera_id} label="摄像头" icon={<Cctv size={17}/>} active={!!filters.camera_id} onChange={camera_id=>run({camera_id})}>
        <option value="">全部摄像头</option>
        {active.cameras.filter(c=>c.id).map(c=><option key={c.id} value={c.id}>{c.name||c.id}{c.name&&c.name!==c.id?' · '+c.id:''}</option>)}
      </Dropdown>
      <button className="link reset" onClick={reset}><RotateCcw size={15}/>重置</button>
      <div className="quick-import">
        <button className="btn add" onClick={importData} title="选择本地图片，也可直接拖入页面"><ImagePlus size={16}/>导入图片</button>
        <QuickPick select={quickImport}/>
      </div>
    </div>
  </div>
}

function BatchList({batches,current,switchTo,del,disabled}:{batches:Batch[];current:number;switchTo:(n:number)=>void;del:(b:Batch)=>void;disabled:boolean}){
  return <aside className="panel batch-list">
    <h3><Database size={17}/>导入批次 <span>{batches.length}</span></h3>
    {batches.map(b=><div className={current===b.id?'current':''} key={b.id}>
      <button onClick={()=>switchTo(b.id)} title={b.name} aria-pressed={current===b.id}>
        <b><FolderOpen size={16}/><span>{b.name}</span></b>
        <small>{b.count} 张 · {when(b.created_at).slice(0,10)}</small>
      </button>
      <button className="icon-btn destructive" aria-label={'删除批次 '+b.name} title="删除此批次" disabled={disabled} onClick={()=>del(b)}><Trash2 size={15}/></button>
    </div>)}
  </aside>
}

type WorkspaceProps={
  quickImport:(files:File[])=>void
  library:boolean;active:Batch;state:State;reload:()=>void;activate:(n:number)=>Promise<void>
  notify:Notify;exporter:Exporter;exporting:boolean;importData:()=>void;demo:()=>void
}
type Pending = {label:string;detail:string;run:()=>Promise<void>}
type SearchRequest = {filters:Filters;page:number;broad:boolean;deep?:boolean}
type Snapshot = {request:SearchRequest;count:number;data?:Result;error?:string}
export function Workspace({library,active,state,reload,activate,notify,exporter,exporting,importData,demo,quickImport}:WorkspaceProps) {
  // Every submit (including a retry) gets a new identity. Never render a previous
  // response with a new request's labels, even before the effect starts.
  const [request,setRequest]=useState<SearchRequest>({filters:empty,page:1,broad:false})
  const {filters,page,broad}=request
  const [snapshot,setSnapshot]=useState<Snapshot>()
  const [switching,setSwitching]=useState(false)
  const current=snapshot?.request===request&&snapshot.count===active.count&&!switching?snapshot:undefined
  const results=current?.data
  const error=current?.error
  const loading=!current
  const [assistantSearch,syncBox]=useState(0)
  const [dense,setDense]=useState(false)
  const [selection,select]=useState<Set<number>>(new Set())
  const [previewId,show]=useState<number>()
  const [pending,setPending]=useState<Pending>()
  const resultsRef=useRef<HTMLDivElement>(null)
  const {items=[],suggestions=[],total=0,parsed}=results||{}
  const pages=Math.ceil(total/SIZE)
  const visual=!!parsed?.visual
  // Allow individual review of weak suggestions, but never count or bulk-select them as matches.
  const suggesting=visual&&!library&&!broad&&total===0&&!items.length&&suggestions.length>0
  const viewItems=suggesting?suggestions:items
  const preview=viewItems.findIndex(item=>item.id===previewId)
  const filtered=Object.values(filters).some(x=>x)
  const missing=[
    active.missing_time>0&&active.missing_time+' 张缺少拍摄时间',
    active.missing_camera>0&&active.missing_camera+' 张缺少摄像头编号'
  ].filter(Boolean).join('，')
  const excluded=!!(
    (active.missing_time && (filters.date||filters.start||filters.end||parsed?.date||parsed?.start||parsed?.end))||
    (active.missing_camera && (filters.camera_id||parsed?.camera_id))
  )
  const currentSelected=items.length>0&&items.every(it=>selection.has(it.id))
  const busy=state.job?.status==='running'
  function apply(v:Filters,allCandidates=false){
    show(undefined)
    select(new Set())
    setRequest({filters:v,page:1,broad:allCandidates})
  }
  async function switchTo(id:number){
    if(id===active.id||switching)return
    show(undefined)
    select(new Set())
    setSwitching(true)
    try {await activate(id)} finally {setSwitching(false)}
  }
  useEffect(()=>{
    if(switching)return
    const ctl=new AbortController()
    const {filters,page,broad}=request
    const count=active.count
    post<Result>('search',{...filters,batch_id:active.id,page,size:SIZE,broad,deep_review:request.deep},ctl.signal)
      .then(data=>{
        if(ctl.signal.aborted)return
        if(page>1&&!data.items.length){
          const last=Math.max(1,Math.min(page-1,Math.ceil(data.total/SIZE)))
          setRequest(r=>r===request?{...r,page:last}:r)
          return
        }
        setSnapshot({request,count,data})
      })
      .catch(e=>{if(!ctl.signal.aborted)setSnapshot({request,count,error:message(e)})})
    return ()=>ctl.abort()
  },[active.id,active.count,request,switching])
  const toggle=(id:number)=>{
    const next=new Set(selection)
    if(next.has(id))next.delete(id);else next.add(id)
    if(next.size>500)return notify('单次导出最多 500 张',true)
    select(next)
  }
  const all=()=>{
    const next=new Set(selection)
    for(const it of items)if(currentSelected)next.delete(it.id);else next.add(it.id)
    if(next.size>500)return notify('单次导出最多 500 张',true)
    select(next)
  }
  function mark(id:number,done:boolean){
    const update=(i:Item)=>i.id===id?{...i,reviewed:done}:i
    setSnapshot(old=>old?.data&&old.request===request?
      {...old,data:{...old.data,items:old.data.items.map(update),suggestions:old.data.suggestions?.map(update)}}:old)
  }
  function turn(n:number){
    show(undefined)
    setRequest({...request,page:n})
    resultsRef.current?.scrollIntoView({block:'start'})
  }
  function deleteBatch(b:Batch) {
    setPending({label:'删除批次？',detail:'删除「'+b.name+'」中的 '+b.count+' 张本地图片和索引，不会删除原始文件。此操作不可撤销。',
      run:async()=>{await remove('batches/'+b.id);reload()}})
  }
  function deleteItem(item:Item) {
    setPending({label:'从图片库删除？',detail:'将移除这张图片和本地索引，不会删除导入前的原始文件。',
      run:async()=>{
        await remove('images/'+item.id);show(undefined)
        const next=new Set(selection);next.delete(item.id);select(next)
        setRequest(r=>({...r}));reload()
      }})
  }
  const tools=<div className="toolbar">
    {!!selection.size&&<button className="clear-all link" onClick={()=>select(new Set())}>取消选择</button>}
    <button className="select-all" onClick={all} disabled={!items.length} aria-pressed={currentSelected}>
      <span className={'tick '+(currentSelected?'on':'')}>{currentSelected&&<Check size={13}/>}</span>全选本页
    </button>
    <button className="btn export" title="打包所选原图和清单" disabled={!results||!selection.size||exporting}
      onClick={()=>exporter(Array.from(selection),'zip').catch(e=>notify(message(e),true))}>
      {exporting?<Spinner/>:<Download size={16}/>}导出所选{selection.size?' ('+selection.size+')':''}
    </button>
    {!suggesting&&<div className="density">
      <button title="大图" aria-pressed={!dense} onClick={()=>setDense(false)}><LayoutGrid size={16}/></button>
      <button title="紧凑" aria-pressed={dense} onClick={()=>setDense(true)}><Grid3X3 size={17}/></button>
    </div>}
  </div>
  const parsedParts=parsed&&filtered?[
    parsed.camera_id&&!filters.camera_id?(active.cameras.find(c=>c.id===parsed.camera_id)?.name||parsed.camera_id):'',
    parsed.date&&!filters.date?parsed.date:'',
    parsed.start&&!filters.start?(parsed.exclusive?'晚于 ':'从 ')+parsed.start:'',
    parsed.end&&!filters.end?'至 '+parsed.end:''
  ].filter(Boolean):[]
  if(switching)return <div className="blank" role="status"><Spinner/>正在切换批次</div>
  return <>
    {library?<div className="section-head">
      <h1>图片库<span className="count">{state.total} 张</span></h1>
      <div className="row">
        {!state.batches.some(b=>b.is_demo)&&<button className="btn" disabled={busy} onClick={demo}>载入演示图</button>}
        <button className="btn primary" onClick={importData}><ImagePlus size={17}/>导入图片</button>
      </div>
    </div>:<SearchBox key={assistantSearch} batches={state.batches} active={active} filters={filters} apply={apply}
        switchTo={switchTo} loading={loading} importData={importData} ready={state.ready||!!state.error} quickImport={quickImport}/>}
    <div className={library?'library':''}>
      {library&&<BatchList batches={state.batches} current={active.id} switchTo={switchTo} del={deleteBatch} disabled={busy}/>}
      <section className="results" ref={resultsRef}>
        <div className="results-bar">
          <div className="results-label">
            {library?<h2>{active.name}</h2>:<h2>{filtered?'检索结果':'全部图片'}</h2>}
            {results&&<span className="count">{total} 张</span>}
            {!library&&results&&<span className="subtle">
              {filtered?<><Clock3 size={14}/>{seconds(results.elapsed_ms)}</>:<><ArrowDownWideNarrow size={15}/>按拍摄时间倒序</>}
            </span>}
          </div>
          {tools}
        </div>
        {results&&(filtered||library)&&<div className="hints">
          {library?<><Cctv size={15}/><span>{active.cameras.length} 个摄像头</span><span>{when(active.created_at)} 导入</span></>:
            <>
              {visual&&<div className="match-modes" role="group" aria-label="相关性筛选">
                <button data-broad="false" aria-pressed={!broad} onClick={()=>{if(broad)apply(filters)}}>
                  优先结果 <b>{results.strict_total}</b>
                </button>
                <button data-broad="true" aria-pressed={broad} onClick={()=>{if(!broad)apply(filters,true)}}>
                  全部候选 <b>{results.pool_total}</b>
                </button>
              </div>}
              {visual&&<span className="submitted" title={filters.query}>画面：{parsed?.visual}</span>}
              {parsedParts.map((v,i)=><span key={i} className="parsed">{v}</span>)}
              <span className={'row match-note'+(results.review_note?' review-note':'')}><ShieldCheck size={15}/>
                {results.review_note||(visual&&broad&&results.pool_total>results.strict_total?'含弱相关图片，可能不符合描述，请人工复核':'候选图片仅供人工复核')}
              </span>
            </>}
        </div>}
        {missing&&<p className={'metadata-note'+(excluded?' excluded':'')}>
          <Cctv size={15}/>本批 {missing}。{excluded?'缺少对应信息的图片未参与本次筛选。':'可按画面检索，按时间或摄像头筛选需先补齐对应信息。'}
        </p>}
        {visual&&results?.enhancement&&<EnhancementNotice info={results.enhancement}
          check={results.pool_total>0&&['skipped','error'].includes(results.enhancement.state)
            ?()=>setRequest({...request,deep:true,page:1}):undefined}/>}
        {error?<Blank title="检索未完成" detail={error}><button className="btn" onClick={()=>apply(filters,broad)}>重试</button></Blank>:
        loading?<div className="blank" role="status"><Spinner/>{request.deep?'正在本机加载或运行千问复核，请稍候…':filters.query?'正在本机核对图片与描述…':'正在读取图片'}</div>:
        visual&&!broad&&results&&results.pool_total>0&&!viewItems.length?
        <Blank title="暂无优先结果" detail={results.negative?'排除条件容易受遮挡影响。试着只搜衣着或动作，再对照原图核实。':
            '当前仅搜索「'+active.name+'」。可以简化描述、切换批次，或查看全部候选逐张核对。'}>
          <button className="btn" onClick={()=>apply(filters,true)}>查看全部候选（{results.pool_total} 张）</button>
        </Blank>:
        !viewItems.length?<Blank title={filtered?'未找到符合条件的图片':'本批次暂无图片'} detail={excluded?'请清除对应筛选，或重新导入并补填缺失信息。':filtered?'请尝试调整时间、摄像头或描述。':'导入静态图片后即可检索。'}>
          {filtered?<button className="btn" onClick={()=>apply(empty)}>清除筛选</button>:<button className="btn" onClick={importData}>导入图片</button>}
        </Blank>:<>
          {suggesting&&results&&<div className="blank suggestion-intro panel">
            <div role="status">
              <h3>暂无优先结果</h3>
              <p>下面 {suggestions.length} 张是弱相关候选，不计入匹配数。请点开原图逐项核对。</p>
            </div>
            <button className="btn" onClick={()=>apply(filters,true)}>查看全部候选（{results.pool_total} 张）<ChevronRight size={15}/></button>
          </div>}
          <div className={suggesting?'suggestion-grid compact':'gallery'+(dense?' compact':'')+(visual&&!broad&&viewItems.length===5?' top-five':'')} aria-busy={loading}>
            {viewItems.map((item,i)=>{
              const picked=selection.has(item.id)
              return <article className={(suggesting?'suggestion':'card')+(picked?' picked':'')} key={item.id}
                data-image-id={item.id} data-ref={item.ref} data-match={item.match||undefined}>
                <button className="open" aria-label={['查看原图',item.ref,locationOf(item),when(item.captured_at),item.match==='weak'?'弱相关':'',item.evidence?'含 AI 复核线索':''].join(' ').trim()} onClick={()=>show(item.id)}>
                  <div className="frame">
                    <img loading={i<8?'eager':'lazy'} src={'/api/images/'+item.id+'?thumb=1'} alt={item.ref+' '+locationOf(item)+' '+when(item.captured_at)}/>
                    <span className="shade"><Expand size={21}/></span>
                    <span className="card-ref">
                      {visual&&!suggesting&&<span className="ranking">{String((page-1)*SIZE+i+1).padStart(2,'0')}</span>}
                      {item.ref}
                    </span>
                    {item.match==='weak'&&<span className="weak-badge">弱相关</span>}
                    {!item.reviewed&&(item.match==='ranked'||item.match==='strong')&&
                      <span className={'clue-badge '+item.match}>{item.match==='strong'?'多项支持':'相关线索'}</span>}
                    {item.reviewed&&<span className="checked-badge"><CheckCheck size={13}/>已复核</span>}
                  </div>
                  <div className="caption">
                    <span className="camera" title={[item.camera_name,item.camera_id].filter(Boolean).join(' · ')}><Cctv size={16}/><b>{locationOf(item)}</b></span>
                    <time>{when(item.captured_at)}</time>
                  </div>
                  {item.evidence&&<div className="evidence-preview" title={item.evidence}><b>AI 线索</b>{item.evidence}</div>}
                </button>
                <button className="pick" aria-label={'选择图片 '+item.ref} aria-pressed={picked} onClick={()=>toggle(item.id)}><span className="tick">{picked&&<Check size={14} strokeWidth={3}/>}</span></button>
                {library&&!busy&&<button aria-label={'删除图片 '+item.id} className="trash" title="删除图片" onClick={()=>deleteItem(item)}><Trash2 size={15}/></button>}
              </article>
            })}
          </div>
          {pages>1&&<div className="pages">
            <button className="btn" onClick={()=>turn(page-1)} disabled={page<=1||loading}><ChevronLeft size={15}/>上一页</button>
            <span>第 {page} / {pages} 页</span>
            <button className="btn" onClick={()=>turn(page+1)} disabled={page>=pages||loading}>下一页<ChevronRight size={15}/></button>
          </div>}
        </>}
      </section>
    </div>
    <Assistant active={active} library={library} selection={selection} toggle={toggle}
      loading={loading} ready={state.ready} query={filters.query} result={results} error={error}
      search={text=>{
        syncBox(n=>n+1)
        apply({...empty,query:text})
        window.scrollTo(0,0)
      }}
      mark={mark} exporting={exporting} exporter={exporter}/>
    {preview>=0&&<Viewer items={viewItems} index={preview} change={show} close={()=>show(undefined)}
      selected={selection} toggle={toggle} review={mark} exporter={exporter} busy={exporting} term={filters.query}
      del={library&&!busy?()=>deleteItem(viewItems[preview]):undefined}/>}
    {pending&&<Confirm {...pending} cancel={()=>setPending(undefined)} notify={notify}/>}
  </>
}
