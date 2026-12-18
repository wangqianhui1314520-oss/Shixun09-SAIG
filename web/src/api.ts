export type Camera = { id: string; name: string }
export const formats='JPG、PNG、WebP、BMP、AVIF、静态 GIF、单页 TIFF / TIF'
export type Batch = {
  id: number; name: string; count: number; created_at: string; cameras: Camera[]; is_demo: boolean
  missing_time: number; missing_camera: number
}
export type Job = {
  id: string; status: 'running'|'done'|'error'; done: number; total: number
  message: string; errors: string[]; batch_id: number|null; elapsed_ms: number
}
export type State = {
  device: string; ready: boolean; error: string; batches: Batch[]
  active_id: number|null; job: Job|null; total: number
}
export type Item = {
  id: number; captured_at: string; camera_id: string; camera_name: string
  ref: string; match: 'strong'|'ranked'|'weak'|null
  evidence?: string
  reviewed: boolean; box: [number,number,number,number]|null; width: number; height: number
}
export type Filters = {
  query: string; date: string; start: string; end: string; camera_id: string
}
export type Enhancement = {
  state:'used'|'skipped'|'error'|'off'; message:string; checked:number; device:string
}
export type Result = {
  negative?: boolean; items: Item[]; total: number; pool_total: number; strict_total: number; elapsed_ms: number
  suggestions?: Item[]; review_note?: string
  enhancement?: Enhancement
  parsed: Omit<Filters,'query'> & {visual:string;exclusive:boolean}
}
export type ExportInfo = {id: number; filename: string; count: number; created_at: string; size: number}
export const empty: Filters = {query:'', date:'', start:'', end:'', camera_id:''}
export const seconds = (ms:number) => (ms < 10 ? '<0.01' : (ms/1000).toFixed(2)) + ' 秒'
export const fileSize = (n:number) => n >= 1048576 ? (n/1048576).toFixed(1)+' MB' : Math.ceil(n/1024)+' KB'
export const locationOf = (item: Item) => item.camera_name || item.camera_id || '未知点位'
export const when = (s:string) => s ? s.replace('T',' ').slice(0,19) : '时间未知'
export const message = (e:unknown) => e instanceof Error ? e.message : '操作未完成，请重试'
export type Notify = (text:string, error?:boolean)=>void

export async function api<T>(url:string, options?:RequestInit):Promise<T> {
  let response:Response
  try { response = await fetch('/api/'+url,{cache:'no-store', ...options}) }
  catch(e) {
    if (options?.signal?.aborted) throw e
    throw new Error('本地服务连接失败，请确认程序仍在运行')
  }
  if (!response.ok) {
    const error = await response.json().catch(()=>null)
    throw new Error(typeof error?.detail === 'string' ? error.detail : '请求失败（'+response.status+'），请检查输入')
  }
  return response.json()
}
export const post = <T,>(url:string, data?:unknown, signal?:AbortSignal) => api<T>(url, {
  method:'POST',signal,
  ...(data===undefined ? {} : data instanceof FormData ? {body:data} : {
    headers:{'Content-Type':'application/json'}, body:JSON.stringify(data)
  })
})
export const remove = (url:string)=>api(url,{method:'DELETE'})

export function download(e:ExportInfo) {
  const link = document.createElement('a')
  link.href='/api/exports/'+e.id
  link.download=e.filename
  document.body.appendChild(link)
  link.click()
  link.remove()
}
export type Exporter = (ids:number[],type:'zip'|'image')=>Promise<void>
