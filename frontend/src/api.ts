export interface Requirement {
  key: string; label: string; value: string;
  priority: 'hard' | 'preference' | 'unknown'; source: string;
}
export interface Session { session_id: string; title: string; created_at: string | null; updated_at: string | null; section_id: string | null; is_pinned: boolean; is_locked: boolean }
export interface Message { role: string; content: string | unknown[]; interrupted?: boolean; commerce?: CommerceResult|null }
export interface History { session_id: string; messages: Message[]; requirements: Requirement[]; warnings: string[] }
export interface Status { model_ready: boolean; model: string; tracing_enabled: boolean; tracing_status: string; commerce_ready: boolean }
export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, init)
  if (!response.ok) {
    const body = await response.json().catch(() => ({}))
    const detail = body.detail
    throw new Error(typeof detail === 'string' ? detail : detail?.message ||
      (Array.isArray(detail) ? detail.map((x: {msg: string}) => x.msg).join('；') : '请求失败（' + response.status + '）'))
  }
  return response.json()
}
export async function streamChat(
  message: string, sessionId: string | null, signal: AbortSignal,
  onEvent: (event: string, data: any) => void,
) {
  const response = await fetch('/chat/stream', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, signal,
    body: JSON.stringify({ message, session_id: sessionId }),
  })
  if (!response.ok) {
    const body = await response.json().catch(() => ({}))
    throw new Error(typeof body.detail === 'string' ? body.detail : '请求被拒绝（' + response.status + '）')
  }
  if (!response.body) throw new Error('浏览器没有收到流式响应')
  const reader = response.body.getReader(), decoder = new TextDecoder()
  let buffer = '', completed = false
  const dispatch = (frame: string) => {
    let event = 'message'
    const data: string[] = []
    for (const line of frame.split('\n')) {
      if (line.startsWith('event:')) event = line.slice(6).trim()
      if (line.startsWith('data:')) data.push(line.slice(5).trimStart())
    }
    if (!data.length) return
    const payload = JSON.parse(data.join('\n'))
    onEvent(event, payload)
    if (event === 'done') completed = true
    if (event === 'error') throw new Error(payload.message || '生成中断')
  }
  try {
    while (true) {
      const { value, done } = await reader.read()
      buffer += decoder.decode(value, { stream: !done }).replace(/\r\n/g, '\n')
      let boundary: number
      while ((boundary = buffer.indexOf('\n\n')) >= 0) {
        dispatch(buffer.slice(0, boundary)); buffer = buffer.slice(boundary + 2)
      }
      if (done) break
    }
    if (!completed) throw new Error('连接已结束，但本轮尚未确认完成，请核对保存的历史')
  } finally { await reader.cancel().catch(() => {}); reader.releaseLock() }
}

export interface TraceInfo {
  session_id: string; run_id: string|null; trace_id: string|null; trace_url: string|null;
  status: 'disabled'|'no_trace'|'pending'|'ready'|'unavailable'; message: string;
}

export interface ProductEvidence {
 rating?:any;official?:any[];freight?:number|null;stock?:boolean|null;
 reputation?:{samples?:string[];negative?:string[];filter_state?:string}; assessment?:string; sku:string; title:string; url:string; shop:string; observed_at:string; source:string; detail_verified:boolean;
 prices:{amount:string;currency:string;label:string;condition:string|null;source_field:string}[];
 specifications:{name:string;value:string;group:string}[]; reputation_status:string;quality_status:string;
}
export interface CommerceResult {
 report?:{platform?:string};
 status:'ok'|'empty'|'login_required'|'verification_required'|'access_blocked'|'unavailable'|'error';
 message:string; query:string|null;products:ProductEvidence[];observed_at:string|null;
}
