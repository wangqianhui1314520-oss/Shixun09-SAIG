import {useEffect, useRef, useState, type FormEvent} from 'react'
import {ChevronRight, CircleAlert, CircleCheck, Download, FileSpreadsheet, FileUp, FolderOpen, ImagePlus, Images, Info, Plus, X} from 'lucide-react'
import {fileSize, message, post, seconds, type Batch, type Job} from './api'
import {Modal, Spinner} from './ui'

const allowed=/\.(?:jpe?g|png|webp|bmp)$/i
export function Importer({batch,close,start,job,finish}:{
  batch?:Batch;close:()=>void;start:(j:Job)=>void;job:Job|null;finish:()=>void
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
  useEffect(()=>{folder.current?.setAttribute('webkitdirectory','')},[])
  function add(list:FileList|null) {
    if(!list||busy) return
    const all=Array.from(list)
    const pics=all.filter(f=>allowed.test(f.name))
    const sheet=all.find(f=>/\.csv$/i.test(f.name))
    if(sheet)setCsv(sheet)
    if(!pics.length&&!sheet) return setError('请添加 JPG、PNG、WEBP、BMP 图片或 CSV 清单。')
    setError('')
    if(pics.length){
      const keys=new Set(pics.map(f=>f.name.toLowerCase()))
      if(keys.size!==pics.length){
        setError('选中的图片存在同名文件，请先重命名或分批导入，避免与清单混淆。')
        return
      }
      const next=Array.from(new Map([...files,...pics].map(f=>[f.name.toLowerCase(),f])).values())
      const replaced=files.length+pics.length-next.length
      setNote(replaced?'待导入列表中有 '+replaced+' 张同名图片，已更新为刚选择的版本。':'')
      setFiles(next)
      if(title.current&&!title.current.value)title.current.value=pics[0].webkitRelativePath.split('/').slice(0,-1).at(0)||''
    }
  }
  const limit = files.length>500 || size>1024**3 ? '单批最多 500 张，合计不超过 1 GB。' :
      files.some(f=>f.size>25*1024**2) ? '单张上限 25 MB，请移除过大的图片。' : ''
  async function submit(event:FormEvent<HTMLFormElement>){
    event.preventDefault()
    if(!files.length||limit||busy)return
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
        <div className="info"><Info size={17}/><span>仅使用 AI 生成、经本人同意的摆拍或许可明确的公开图片。禁止使用真实监控图片。</span></div>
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
        <input hidden ref={choose} aria-label="图片文件" type="file" accept=".jpeg,.jpg,.png,.webp,.bmp" multiple onChange={e=>{add(e.target.files);e.target.value=''}}/>
        <input hidden ref={folder} aria-label="图片文件夹" type="file" multiple onChange={e=>{add(e.target.files);e.target.value=''}}/>
        <input hidden ref={table} aria-label="图片信息清单" type="file" accept=".csv" onChange={e=>{add(e.target.files);e.target.value=''}}/>
        <div className={'drop'+(drag?' drag':'')} onDragOver={e=>{e.preventDefault();setDrag(true)}} onDragLeave={()=>setDrag(false)}
          onDrop={e=>{e.preventDefault();setDrag(false);add(e.dataTransfer.files)}}>
          {!files.length?<><FileUp size={28}/><b>将图片拖至此处</b>
            <small>JPG / PNG / WEBP / BMP，单张 ≤ 25 MB，每批 ≤ 500 张、1 GB</small></>:
          <><Images size={26}/><b>已选择 {files.length} 张 · {fileSize(size)}</b>
            {!!note&&<small role="status">{note}</small>}
            <button type="button" className="link" onClick={()=>{setFiles([]);setError('');setNote('')}}>清空选择</button></>}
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
          <p>仅在图片缺少相应信息时生效，未填写的字段标记为未知。</p>
          <div className="meta-fields">
            <label className="field"><span>拍摄时间</span><input name="captured_at" type="datetime-local" step={1}/></label>
            <label className="field"><span>摄像头编号</span><input name="camera_id" placeholder="CAM-01" maxLength={50}/></label>
            <label className="field"><span>点位名称</span><input name="camera_name" placeholder="东门" maxLength={50}/></label>
          </div>
        </details>
        {(error||limit)&&<div role="alert" className="inline-error">{limit||error}</div>}
      </div>
      <div className="actions">
        <button type="button" className="btn" onClick={close} disabled={busy}>取消</button>
        <button type="submit" className="btn primary" disabled={!files.length||!!limit||busy}>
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
