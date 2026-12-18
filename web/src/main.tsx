import {useCallback, useEffect, useRef, useState} from 'react'
import {createRoot} from 'react-dom/client'
import {CheckCircle2, CircleAlert, ImagePlus, RefreshCw, ShieldCheck, X} from 'lucide-react'
import {api, download, message, post, type ExportInfo, type Exporter, type Job, type Notify, type State} from './api'
import {Blank, Header, Spinner} from './ui'
import {Importer, JobBanner, QuickPick} from './importer'
import {History} from './history'
import {Workspace} from './workspace'
import './style.css'

function App(){
  const [tab,setTab]=useState(0)
  const [state,setState]=useState<State>()
  const [error,setError]=useState('')
  const [toast,setToast]=useState<{text:string;danger:boolean}>()
  const [importOpen,setImportOpen]=useState(false)
  const [incoming,setIncoming]=useState<File[]>([])
  const [jobId,setJobId]=useState('')
  const [exporting,setExporting]=useState(false)
  const [version,setVersion]=useState(0)
  const previous=useRef<Job|null>(null)
  const request=useRef(0)
  const notify:Notify=useCallback((text,danger=false)=>setToast({text,danger}),[])
  const load=useCallback(async()=>{
    const req=++request.current
    try {
      const data=await api<State>('state')
      if(req!==request.current)return
      if(previous.current?.status==='running'&&data.job?.status!=='running'){
        if(data.job)notify(data.job.message||'导入已完成',data.job.status==='error'||data.job.errors.length>0)
        setVersion(v=>v+1)
      }
      previous.current=data.job
      setState(data)
      setError('')
    }catch(e){if(req===request.current)setError(message(e))}
  },[notify])
  const active=state?.batches.find(b=>b.id===state.active_id)||state?.batches[0]
  const running=state?.job?.status==='running'
  useEffect(()=>{load()},[load])
  useEffect(()=>{
    if(!running&&state?.ready&&!error)return
    const timer=window.setTimeout(load,running?750:2000)
    return ()=>clearTimeout(timer)
  },[load,running,state,error])
  useEffect(()=>{
    if(!toast)return
    const timer=window.setTimeout(()=>setToast(undefined),3900)
    return ()=>clearTimeout(timer)
  },[toast])
  async function activate(id:number){
    if(active?.id===id)return
    try {await post('batches/'+id+'/activate');await load()}
    catch(e){notify(message(e),true)}
  }
  const exporter:Exporter=async(ids,format)=>{
    if(exporting)return
    setExporting(true)
    try {
      const e=await post<ExportInfo>('exports',{ids,format})
      download(e)
      notify('已导出 '+e.count+' 张原图，可在导出记录中重新下载')
    }finally{ setExporting(false) }
  }
  function start(job:Job){
    previous.current=job
    setState(s=>s&&({...s,job}))
    setJobId(job.id)
    setImportOpen(true)
    load()
  }
  async function demo(){
    try {start(await post<Job>('demo'))} catch(e){notify(message(e),true)}
  }
  function importData(){
    setJobId(running?state!.job!.id:'')
    setImportOpen(true)
  }
  function quickImport(files:File[]){
    if(!files.length)return
    if(running)return notify('正在建库，请等本批导入完成后再选图。',true)
    setIncoming(files)
    importData()
  }
  function closeImport(){
    setImportOpen(false)
    setIncoming([])
  }
  function go(n:number){ setTab(n); window.scrollTo(0,0) }
  return <>
    <Header tab={tab} go={go} state={state||null}/>
    <main className="wrap" onDragOver={e=>{if(e.dataTransfer.types.includes('Files'))e.preventDefault()}}
      onDrop={e=>{
        if(!e.dataTransfer.types.includes('Files'))return
        e.preventDefault()
        if(state&&!document.querySelector('dialog[open]'))quickImport(Array.from(e.dataTransfer.files))
      }}>
      {running&&state?.job&&<JobBanner job={state.job} open={importData}/>}
      {(state?.error||error)&&<div className="banner-error"><CircleAlert size={18}/><span>{error||state?.error}</span><button className="link" onClick={load}><RefreshCw size={14}/>刷新</button></div>}
      {!state?(!error&&<div className="blank"><Spinner/>正在连接本地图库</div>):
        tab===2?<History notify={notify} back={()=>go(0)}/>:
        active?<Workspace key={[tab,active.id,version].join('-')} active={active} state={state}
          library={tab===1} exporting={exporting} exporter={exporter} notify={notify} importData={importData}
          activate={activate} demo={demo} reload={load} quickImport={quickImport}/>:
        <div className="panel"><Blank title={running?'正在建立图片索引':'创建本地图片库'} detail="导入图片后，可用中文描述检索，并按拍摄时间与摄像头筛选。">
          {!running&&<><button className="btn" onClick={demo} disabled={!state.ready}>载入演示图</button>
            <button className="btn primary" onClick={importData}><ImagePlus size={16}/>导入图片</button>
            <QuickPick select={quickImport}/></>}
        </Blank></div>}
    </main>
    <footer><ShieldCheck size={14}/>仅供人工复核 · 图片与检索数据保存在本机</footer>
    {importOpen&&<Importer batch={active} start={start} job={state?.job&&state.job.id===jobId?state.job:null}
      initial={incoming} ready={!!state?.ready} engineError={state?.error} close={closeImport}
      finish={()=>{closeImport();load();go(0)}}/>}
    {toast&&<div className={'toast'+(toast.danger?' warning':'')} role="status">
      {toast.danger?<CircleAlert size={18}/>:<CheckCircle2 size={18}/>}{toast.text}
      <button aria-label="关闭提示" onClick={()=>setToast(undefined)}><X size={15}/></button>
    </div>}
  </>
}
createRoot(document.getElementById('root')!).render(<App/>)
