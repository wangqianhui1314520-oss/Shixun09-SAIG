import {useEffect, useRef, useState, type FormEvent} from 'react'
import {ChevronRight, CircleAlert, CircleCheck, Download, FileSpreadsheet, FileUp, FolderOpen, ImagePlus, Images, Info, Plus, X} from 'lucide-react'
import {fileSize, formats, message, post, seconds, type Batch, type Job} from './api'
import {Modal, Spinner} from './ui'

const allowed=['.jpeg','.jpg','.png','.webp','.bmp','.avif','.gif','.tif','.tiff']
export function QuickPick({select}:{select:(files:File[])=>void}){
  const folder=useRef<HTMLInputElement>(null)
  useEffect(()=>{folder.current?.setAttribute('webkitdirectory','')},[])
  return <>
    <input type="file" hidden ref={folder} multiple aria-label="快速选择本地文件夹"
      onChange={e=>{select(Array.from(e.target.files||[]));e.target.value=''}}/>
    <button className="btn pick-folder" aria-label="快速导入文件夹" title="选择本机文件夹，新建批次"
      onClick={()=>folder.current?.click()}><FolderOpen size={17}/><span>选文件夹</span></button>
  </>
}

export function Importer({batch,close,start,job,finish,initial,ready,engineError}:{
  batch?:Batch;close:()=>void;start:(j:Job)=>void;job:Job|null;finish:()=>void
  initial:File[];ready:boolean;engineError?:string
}) {
  const [files,setFiles]=useState<File[]>([])
  const [note,setNote]=useState('')
  const [csv,setCsv]=useState<File>()
  const [drag,setDrag]=useState(false)
  const [error,setError]=useState('')
  const [busy,setBusy]=useState(false)
  const [append,setAppend]=useState(false)
  const choose=useRef<HTMLInputElement>(null)
  const folder=useRef<HTMLInputElement>(null)
  const table=useRef<HTMLInputElement>(null)
  const title=useRef<HTMLInputElement>(null)
  const size=files.reduce((n,f)=>n+f.size,0)
  useEffect(()=>{
    folder.current?.setAttribute('webkitdirectory','')
    if(initial.length)add(initial)
  },[])
  function add(list:FileList|File[]|null) {
    if(!list?.length||busy) return
    const all=Array.from(list)
    const pics=all.filter(f=>allowed.includes(f.name.slice(f.name.lastIndexOf('.')).toLowerCase()))
    const sheets=all.filter(f=>/\.csv$/i.test(f.name))
    const named=sheets.filter(f=>/^metadata\.csv$/i.test(f.name))
    // Never bind an arbitrary CSV found in a folder: it may be an answer sheet.
    const sheet=named.length===1?named[0]:sheets.length===1&&!sheets[0].webkitRelativePath?sheets[0]:undefined
    if(!pics.length&&!sheet) return setError('没有找到支持的图片。支持 '+formats+'。导入文件夹请点「选择文件夹」。')
    setError('')
    if(pics.length){
      const keys=new Set(pics.map(f=>f.name.toLowerCase()))
      if(keys.size!==pics.length){
        setError('选中的图片存在同名文件，请先重命名或分批导入，避免与清单混淆。')
        return
      }
      const next=Array.from(new Map([...files,...pics].map(f=>[f.name.toLowerCase(),f])).values())
      const replaced=files.length+pics.length-next.length
      const ignored=all.length-pics.length-(sheet?1:0)
      setNote([replaced&&('已更新 '+replaced+' 张同名图片。'),ignored&&('已忽略 '+ignored+' 个其他文件。'),
        !sheet&&sheets.length>0&&'如需时间与点位，请单独选择 CSV 清单。'].filter(Boolean).join(''))
      setFiles(next)
      if(title.current&&!title.current.value)title.current.value=(pics[0].webkitRelativePath.split('/').slice(0,-1).at(0)||'').slice(0,50)
    }
    if(sheet)setCsv(sheet)
  }
  const limit = files.length>500 || size>1024**3 ? '单批最多 500 张，合计不超过 1 GB。' :
      files.some(f=>f.size>25*1024**2) ? '单张上限 25 MB，请清空后重新选择。' :
      csv&&csv.size>2*1024**2 ? 'CSV 清单最大 2 MB，请更换或移除清单。' : ''
  async function submit(event:FormEvent<HTMLFormElement>){
    event.preventDefault()
    if(!files.length||limit||busy||!ready)return
    setError('')
    setBusy(true)
    const data=new FormData(event.currentTarget)
    if(append&&batch)data.set('batch_id',String(batch.id))
    if(csv)data.set('csv_file',csv)
    for(const f of files)data.append('files',f)
    const dt=String(data.get('captured_at')||'').replace('T',' ')
    if(dt)data.set('captured_at',dt.length===16?dt+':00':dt)
    try { start(await post<Job>('import',data)) }
    catch(e){setError(message(e)); setBusy(false)}
  }
  if(job){
    const running=job.status==='running'
    const failed=job.status==='error'
    return <Modal title={running?'正在建立索引':failed?'导入未完成':'已完成导入'} close={close}
      icon={running?<Spinner/>:failed?<CircleAlert size={22}/>:<CircleCheck size={22}/>}>
      <div className="progress-body">
        <div className="spread"><b>{job.message||'处理中'}</b><span>{job.done} / {job.total} 张</span></div>
        <progress value={job.done} max={job.total||1}/>
        <p>已用时 {seconds(job.elapsed_ms)}{running?' · 可以关闭此面板，导入会在后台继续':''}</p>
        {!!job.errors.length&&<details className="failures" open={failed}>
          <summary>{job.errors.length} 条异常记录</summary>
          {job.errors.map((t,i)=><div key={i}>{t}</div>)}
        </details>}
      </div>
      <div className="actions">
        {running?<button className="btn" onClick={close}>后台运行</button>:
          <button className="btn primary" onClick={failed?close:finish}>{failed?'关闭':'查看图片'}</button>}
      </div>
    </Modal>
  }
  return <Modal title="导入图片" icon={<ImagePlus size={21}/>} close={close} locked={busy} variant="import-modal">
    <form onSubmit={submit}>
      <div className="import-body">
        <div className="info"><Info size={17}/><span>仅导入有权处理的本地静态图片。本机离线处理，结果仅供人工复核。</span></div>
        <div className="batch-field">
          <label className="field"><span>导入至</span>
            <select disabled={busy} value={append?'append':'new'} onChange={e=>setAppend(e.target.value==='append')}>
              <option value="new">新建批次</option>
              {batch&&<option value="append">追加到当前批次</option>}
            </select></label>
          <label className="field"><span>批次名称</span>
            {append?<input disabled value={batch?.name||''}/>:<input name="name" placeholder="留空自动命名" maxLength={50} ref={title}/>}
          </label>
        </div>
        <input hidden ref={choose} aria-label="图片文件" type="file" accept={allowed.join(',')} multiple onChange={e=>{add(e.target.files);e.target.value=''}}/>
        <input hidden ref={folder} aria-label="图片文件夹" type="file" multiple onChange={e=>{add(e.target.files);e.target.value=''}}/>
        <input hidden ref={table} aria-label="图片信息清单" type="file" accept=".csv" onChange={e=>{add(e.target.files);e.target.value=''}}/>
        <div className={'drop'+(drag?' drag':'')} onDragOver={e=>{e.preventDefault();setDrag(true)}} onDragLeave={()=>setDrag(false)}
          onDrop={e=>{e.preventDefault();setDrag(false);add(e.dataTransfer.files)}}>
          {!files.length?<><FileUp size={28}/><b>拖入单张或多张图片</b>
            <small>{formats}<br/>单张 ≤ 25 MB，每批 ≤ 500 张、1 GB</small></>:
          <><Images size={26}/><b>已选择 {files.length} 张 · {fileSize(size)}</b>
            {!!note&&<small role="status">{note}</small>}
            <button type="button" className="link" disabled={busy} onClick={()=>{setFiles([]);setError('');setNote('');setCsv(undefined);if(title.current)title.current.value=''}}>清空选择</button></>}
          <div className="row">
            <button type="button" className="btn" onClick={()=>choose.current?.click()} disabled={busy}><Plus size={16}/>选择图片</button>
            <button type="button" className="btn" onClick={()=>folder.current?.click()} disabled={busy}><FolderOpen size={16}/>选择文件夹</button>
          </div>
        </div>
        <div className="spread sheet">
          <button type="button" className="link" onClick={()=>table.current?.click()}><FileSpreadsheet size={16}/><span>{csv?.name||'添加 CSV 清单（可选）'}</span></button>
          {csv&&<button className="icon-btn" type="button" aria-label="移除清单" onClick={()=>setCsv(undefined)}><X size={16}/></button>}
          <a className="link" href="/api/template.csv" download><Download size={15}/>下载模板</a>
        </div>
        <details className="advanced">
          <summary><ChevronRight size={16}/>补填缺失的时间和摄像头</summary>
          <p>仅补填本批缺失字段。无时间、摄像头编号也能按画面检索，但不会通过相应筛选。</p>
          <div className="meta-fields">
            <label className="field"><span>拍摄时间</span><input name="captured_at" type="datetime-local" step={1}/></label>
            <label className="field"><span>摄像头编号</span><input name="camera_id" placeholder="CAM-01" maxLength={50}/></label>
            <label className="field"><span>点位名称</span><input name="camera_name" placeholder="东门" maxLength={50}/></label>
          </div>
        </details>
        {!ready&&<p role="status" className="import-status">{engineError||'图片已留在本机，可先选图，待检索模型就绪后开始导入。'}</p>}
        {(error||limit)&&<div role="alert" className="inline-error">{limit||error}</div>}
      </div>
      <div className="actions">
        <button type="button" className="btn" onClick={close} disabled={busy}>取消</button>
        <button type="submit" className="btn primary" disabled={!files.length||!!limit||busy||!ready}>
          {busy&&<Spinner/>}{busy?'正在提交':'开始导入'}
        </button>
      </div>
    </form>
  </Modal>
}

export function JobBanner({job,open}:{job:Job;open:()=>void}){
  return <button className="job-banner" onClick={open}><Spinner/>
    <span>{job.message||'正在导入图片'}</span>
    <progress value={job.done} max={job.total||1}/>
    {job.done}/{job.total} 张<ChevronRight size={16}/>
  </button>
}
