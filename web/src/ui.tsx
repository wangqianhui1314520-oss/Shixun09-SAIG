import {useEffect, useRef, useState, type ReactNode} from 'react'
import {AlertTriangle, ChevronDown, CircleHelp, Download, FolderOpen, GraduationCap, Images, LoaderCircle, Search, ShieldCheck, X} from 'lucide-react'
import {Guide, firstVisit, saveVisit} from './guide'
import {message, type Notify, type State} from './api'

export const tabs = [
  {label:'智能检索', icon:Search},
  {label:'图片库', icon:Images},
  {label:'导出记录', icon:Download}
]

export function Header({tab, go, state}:{tab:number;go:(n:number)=>void;state:State|null}) {
  const [help,setHelp]=useState(false)
  const [guiding,setGuiding]=useState(firstVisit)
  function finish(completed=false){
    saveVisit(completed)
    setGuiding(false)
  }
  const status=state?.error?'引擎异常':state?.ready?'本地离线':'准备中'
  return <>
    <header className="topbar"><div className="wrap">
      <button className="brand" onClick={()=>go(0)} aria-label="视寻 AI 首页">
        <img src="/mark.svg" alt="" width="39" height="39"/>视寻 <i>AI</i>
      </button>
      <nav aria-label="主导航">{tabs.map(({label,icon:Icon},i)=>
        <button key={label} onClick={()=>go(i)} aria-current={tab===i?'page':undefined}>
          <Icon size={17}/>{label}
        </button>)}</nav>
      <div className="system">
        <button className="status" title={state?.device || status} onClick={()=>setHelp(true)}>
          <span className={'dot '+(!state?.ready?'wait':'')}/>{status}
        </button>
        <span className="vr"/>
        <button className="help" title="使用帮助" aria-label="使用帮助" onClick={()=>setHelp(true)}><CircleHelp size={19}/><span>帮助</span></button>
      </div>
    </div></header>
    {guiding&&<Modal variant="guide" title="新手引导" close={()=>finish()} icon={<GraduationCap size={22}/>}>
      <Guide finish={finish}/>
    </Modal>}
    {help&&<Modal title="使用帮助" close={()=>setHelp(false)} icon={<CircleHelp size={21}/>}>
      <div className="help-body">
        <button className="btn guide-replay" data-guide-replay onClick={()=>{setHelp(false);setGuiding(true)}}>
          <GraduationCap size={18}/>重新体验新手引导
        </button>
        <div className="info"><ShieldCheck size={19}/><div>检索和图片处理均在本机完成。结果只作提示，请对照原图人工复核，不提供人脸识别或身份比对。</div></div>
        <h4>1　导入合规的静态图片</h4>
        <p>仅导入 AI 生成、经过本人同意的摆拍或授权公开的非监控图片。导入时可配套 CSV 记录时间和摄像头信息。字段未知的图片不会参与对应的筛选。</p>
        <h4>2　按画面内容检索</h4>
        <p>描述可见的衣着、物品和动作，如“穿黄色雨衣的人”。可同时输入时间与点位，也可手动设置条件，手动设置优先。每次只搜索当前批次。</p>
        <h4>3　人工复核后导出</h4>
        <p>点击图片查看原图，使用方向键切换。多人同框或局部遮挡时可能误匹配。勾选图片可导出 ZIP，单张可在详情中导出原图。</p>
        <h4>4　使用悬浮助手</h4>
        <p>在智能检索页右下角打开 AI 助手，可对当前批次重新查图。勾选照片后打开「时间线」，核对拍摄时间与点位，或导出 CSV。时间线只整理所选图片，不表示同一人或完整路线。「本批概览」会统计整批的时间、点位缺失情况。</p>
        <div className="engine">SigLIP 2 · RT-DETR · BLIP<br/>{state?.error||state?.device||status}</div>
      </div>
    </Modal>}
  </>
}

export function Modal({title,close,children,icon,variant='',locked=false}:{
  title:string;close:()=>void;children:ReactNode;icon?:ReactNode;variant?:string;locked?:boolean
}) {
  const ref=useRef<HTMLDialogElement>(null)
  const outside=useRef(false)
  useEffect(()=>{
    const dialog=ref.current!
    dialog.showModal()
    return ()=>dialog.close()
  },[])
  return <dialog ref={ref} aria-label={title} className={'modal '+variant}
    onCancel={e=>{e.preventDefault(); if(!locked)close()}}
    onPointerDown={e=>{outside.current=e.target===ref.current}}
    onClick={e=>{if(outside.current&&e.target===ref.current&&!locked)close()}}>
    <div className="dialog-shell">
      <div className="modal-bar">
        <h3>{icon}{title}</h3>
        <button className="icon-btn" aria-label="关闭" title="关闭 (Esc)" disabled={locked} onClick={close}><X size={20}/></button>
      </div>
      {children}
    </div>
  </dialog>
}

export function Confirm({label,detail,run,cancel,notify}:{
  label:string;detail:string;run:()=>Promise<void>;cancel:()=>void;notify:Notify
}) {
  const [busy,setBusy]=useState(false)
  const [error,setError]=useState('')
  return <Modal title={label} close={cancel} variant="confirm" locked={busy} icon={<AlertTriangle size={21}/>}>
    <p>{detail}</p>
    {error&&<div className="inline-error">{error}</div>}
    <div className="actions">
      <button className="btn" disabled={busy} onClick={cancel}>取消</button>
      <button className="btn danger" disabled={busy} onClick={async()=>{
        setBusy(true)
        try { await run(); cancel(); notify('已删除') }
        catch(e){ setError(message(e));setBusy(false) }
      }}>{busy&&<Spinner/>}确认删除</button>
    </div>
  </Modal>
}

export const Spinner=()=> <LoaderCircle className="spin" size={17} aria-label="处理中"/>
export function Blank({title,detail,children}:{title:string;detail:string;children?:ReactNode}){
  return <div className="blank">
    <FolderOpen size={38} strokeWidth={1.4}/>
    <h3>{title}</h3><p>{detail}</p>
    {children&&<div className="row">{children}</div>}
  </div>
}

export function Dropdown({icon,label,value,children,onChange,active=false}:{
  icon:ReactNode;label:string;value:string;children:ReactNode;onChange:(s:string)=>void;active?:boolean
}) {
  return <label className={'dropdown ctrl'+(active?' active':'')}>
    {icon}
    <select aria-label={label} title={label} value={value} onChange={e=>onChange(e.target.value)}>{children}</select>
    <ChevronDown className="arrow" size={15}/>
  </label>
}
