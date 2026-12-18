import {useEffect, useState} from 'react'
import {Download,FileArchive,FileImage,Trash2,RefreshCw} from 'lucide-react'
import {api, download, fileSize, message, remove, when, type ExportInfo, type Notify} from './api'
import {Blank, Confirm, Spinner} from './ui'

export function History({notify,back}:{notify:Notify;back:()=>void}){
  const [history,setHistory]=useState<ExportInfo[]>([])
  const [busy,setBusy]=useState(false)
  const [error,setError]=useState('')
  const [pending,setPending]=useState<ExportInfo>()
  function reload(){
    setBusy(true);setError('')
    api<ExportInfo[]>('exports').then(setHistory).catch(e=>setError(message(e))).finally(()=>setBusy(false))
  }
  useEffect(reload,[])
  return <section>
    <div className="section-head">
      <h1>导出记录<span className="count">{history.length}</span></h1>
      <button className="btn" disabled={busy} onClick={reload}>{busy?<Spinner/>:<RefreshCw size={16}/>}刷新</button>
    </div>
    <div className="panel history">
      {error?<Blank title="读取失败" detail={error}/>:
        !history.length?<Blank title={busy?'正在读取':'暂无导出记录'} detail={busy?'':'在检索结果中勾选图片，导出后可在此重新下载。'}>
          {!busy&&<button className="btn primary" onClick={back}>去检索</button>}
        </Blank>:
        <>
          <div className="history-row heading"><span>导出文件</span><span>图片数量</span><span>文件大小</span><span>导出时间</span><span>操作</span></div>
          {history.map(f=><div key={f.id} className="history-row">
            <div className="row"><span className="type-icon">{f.filename.endsWith('.zip')?<FileArchive/>:<FileImage/>}</span><b>{f.filename}</b></div>
            <span>{f.count} 张</span><span>{fileSize(f.size)}</span><span>{when(f.created_at)}</span>
            <div className="row">
              <button className="link" onClick={()=>download(f)}><Download size={16}/>下载</button>
              <button className="icon-btn destructive" onClick={()=>setPending(f)} title="删除导出文件" aria-label={'删除 '+f.filename}><Trash2 size={16}/></button>
            </div>
          </div>)}
        </>}
    </div>
    {pending&&<Confirm label="删除导出文件？" detail={'将删除本地导出记录和文件「'+pending.filename+'」，不影响图库原图及已下载的副本。'}
      cancel={()=>setPending(undefined)} notify={notify}
      run={async()=>{await remove('exports/'+pending.id);setHistory(entries=>entries.filter(f=>f.id!==pending.id))}}/>}
  </section>
}
