<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted, nextTick, watch } from 'vue'
import { marked } from 'marked'
import DOMPurify from 'dompurify'
import Desktop from './components/Desktop.vue'
import SessionSidebar from './components/SessionSidebar.vue'
import ProductResults from './components/ProductResults.vue'
import { api, streamChat, type Session, type Message, type Requirement, type History, type Status, type TraceInfo } from './api'
const mode=ref("auto")
const sessions = ref<Session[]>([]), messages = ref<Message[]>([]), requirements = ref<Requirement[]>([])
const selected = ref<string|null>(null), draft = ref('')
const busy = ref(false), loading = ref(false), error = ref(''), phase = ref(''), runId = ref('')
const warnings = ref<string[]>([]), status = ref<Status|null>(null), lastTime = ref<number|null>(null)
const chatPane = ref<HTMLElement|null>(null), input = ref<HTMLTextAreaElement|null>(null)
const drafts = new Map<string,string>()
let controller: AbortController|null = null
const traceInfo = ref<TraceInfo|null>(null), traceLoading=ref(false)
let traceVersion=0
const traceUrl = computed(()=>{
 const value=traceInfo.value?.trace_url
 if(!value)return ''
 try{const url=new URL(value);return ['https:','http:'].includes(url.protocol)?url.href:''}catch{return ''}
})
const traceMessage=computed(()=>{
 if(busy.value)return '本轮执行中，结束后可获取详情链接'
 if(traceLoading.value)return '正在向 LangSmith 确认详情链接…'
 if(!status.value?.tracing_enabled)return (status.value?.tracing_status||'正在检查追踪配置')+'；配置后发送新消息即可记录'
 return traceInfo.value?.message||'发送消息或打开已有会话后，可查看最近记录的一轮'
})
function resetTrace(){traceVersion++;traceInfo.value=null;traceLoading.value=false}
async function loadTrace(id:string){
 const version=++traceVersion;traceInfo.value=null
 if(!status.value?.tracing_enabled){traceLoading.value=false;return}
 traceLoading.value=true
 try{
  const data=await api<TraceInfo>('/sessions/'+encodeURIComponent(id)+'/trace')
  if(version===traceVersion&&selected.value===id){traceInfo.value=data;runId.value=data.run_id||runId.value}
 }catch{
  if(version===traceVersion)traceInfo.value={session_id:id,run_id:null,trace_id:null,trace_url:null,status:'unavailable',message:'暂时无法获取详情，稍后可重试'}
 }finally{if(version===traceVersion)traceLoading.value=false}
}


const selectedLocked = computed(()=>sessions.value.find(s=>s.session_id===selected.value)?.is_locked||false)
const title = computed(()=>sessions.value.find(s=>s.session_id===selected.value)?.title || '新的购买咨询')
const labels = {hard:'硬性条件',preference:'偏好',unknown:'待确认'}
const groups = computed(()=>(['hard','preference','unknown'] as const).map(key=>({key,label:labels[key],items:requirements.value.filter(r=>r.priority===key)})).filter(g=>g.items.length))
const examples = ['查一下全新 2TB QLC 固态硬盘的最低价。','宿舍想买一台安静的风扇，预算 200 元。','帮我梳理买笔记本前需要明确的需求。']
const plain = (value: Message['content']) => typeof value === 'string' ? value : JSON.stringify(value,null,2)
const render = (value: Message['content']) => DOMPurify.sanitize(marked.parse(plain(value),{async:false}) as string,{FORBID_TAGS:["img","iframe","form","style"]})
const followBottom=ref(true)
let lastChatTop=0
const scroll=async(force=false)=>{
 await nextTick()
 if(chatPane.value&&(force||followBottom.value)){
  chatPane.value.scrollTo({top:chatPane.value.scrollHeight,behavior:'auto'})
  lastChatTop=chatPane.value.scrollTop
 }
}
function onChatScroll(){
 const pane=chatPane.value;if(!pane)return
 if(pane.scrollHeight-pane.scrollTop-pane.clientHeight<80)followBottom.value=true
 else if(pane.scrollTop<lastChatTop)followBottom.value=false
 lastChatTop=pane.scrollTop
}
watch(()=>messages.value.map(m=>plain(m.content)).join(''),()=>scroll())
async function refreshSessions(){sessions.value=(await api<{sessions:Session[]}>('/sessions')).sessions}
function saveDraft(){drafts.set(selected.value||'__new',draft.value)}
function newChat(){
 if(busy.value||loading.value)return
 saveDraft();resetTrace();followBottom.value=true;selected.value=null;messages.value=[];requirements.value=[];warnings.value=[];error.value='';runId.value='';lastTime.value=null
 draft.value=drafts.get('__new')||'';nextTick(()=>input.value?.focus())
}
async function openSession(id:string){
 if(busy.value||loading.value)return
 saveDraft();resetTrace();followBottom.value=true;loading.value=true;error.value=''
 try{
  const h=await api<History>('/sessions/'+encodeURIComponent(id)+'/messages')
  selected.value=id;messages.value=h.messages;requirements.value=h.requirements;warnings.value=h.warnings
  draft.value=drafts.get(id)||'';runId.value='';lastTime.value=null;await scroll(true);void loadTrace(id)
 }catch(e){error.value=(e as Error).message}finally{loading.value=false}
}
async function reloadHistory(){
 if(selected.value)await openSession(selected.value)
 try{await refreshSessions()}catch(e){error.value=(e as Error).message}
}
function sessionUpdated(session:Session){sessions.value=sessions.value.map(s=>s.session_id===session.session_id?session:s)}
function sessionDeleted(id:string){
 drafts.delete(id)
 if(selected.value===id){resetTrace();selected.value=null;messages.value=[];requirements.value=[];draft.value='';warnings.value=[];runId.value='';lastTime.value=null;error.value=''}
}
function askProduct(message:string){if(busy.value||selectedLocked.value)return;draft.value=message;void send()}
async function openShoppingBrowser(){
 try{const data=await api<{message:string}>('/commerce/browser/open',{method:'POST'});warnings.value=[data.message]}catch(e){error.value=(e as Error).message}
}
async function send(){
 const text=draft.value.trim();if(!text||busy.value||loading.value||selectedLocked.value||!status.value?.model_ready)return
 resetTrace();followBottom.value=true;busy.value=true;error.value='';warnings.value=[];phase.value='正在连接';runId.value='';lastTime.value=null
 const originalId=selected.value
 messages.value.push({role:'user',content:text},{role:'assistant',content:''})
 const replyIndex=messages.value.length-1
 draft.value='';drafts.delete(originalId||'__new');controller=new AbortController()
 try{
  await streamChat(text,originalId,controller.signal,(event,data)=>{
   if(event==='start'){selected.value=data.session_id;runId.value=data.run_id}
   if(event==='status')phase.value=data.message
   if(event==='action_preview')window.dispatchEvent(new CustomEvent('advisor',{detail:{kind:'preview',item:data}}))
   if(event==='commerce'){messages.value[replyIndex].commerce=data;if(data.status==='access_blocked')jdPaused.value=true}
   if(event==='delta')messages.value[replyIndex].content=plain(messages.value[replyIndex].content)+data.text
   if(event==='done'){
    messages.value[replyIndex].content=data.answer;requirements.value=data.requirements;warnings.value=data.warnings
    messages.value[replyIndex].commerce=data.commerce
    lastTime.value=data.elapsed_seconds;phase.value='已保存'
   }
  })
 }catch(e){
  messages.value[replyIndex].interrupted=true;draft.value=text
  error.value=(e as Error).name==='AbortError'?'已停止接收。后端将尽力取消；再次发送前请刷新历史，确认已保存内容。':(e as Error).message+'。请先核对历史，系统不会自动重发。'
 }finally{
  busy.value=false;controller=null
  try{await refreshSessions()}catch{warnings.value.push('会话列表未刷新，可稍后手动刷新')}
  await scroll();input.value?.focus({preventScroll:true});if(selected.value)void loadTrace(selected.value)
 }
}
function compose(event:KeyboardEvent){
 if(event.key==='Enter'&&!event.shiftKey&&!event.isComposing){event.preventDefault();void send()}
}
async function syncModel(){status.value=await api<Status>('/status')}
function modelSettings(){window.dispatchEvent(new Event("open-model-settings"))}
const jdPaused=ref(false)
async function checkCommerce(){
 const s=await api<{ready:boolean;paused?:boolean}>('/commerce/status')
 jdPaused.value=!!s.paused
 if(status.value)status.value.commerce_ready=s.ready
}
async function resumeJD(){
 if(!confirm('确认京东已恢复正常？解除后到期任务可能自动执行。被单独暂停的任务仍需在任务页恢复。'))return
 try{await api('/commerce/resume',{method:'POST'});await checkCommerce()}
 catch(e){error.value=(e as Error).message}
}
let statusTimer:number|undefined
onUnmounted(()=>window.clearInterval(statusTimer))
onMounted(async()=>{
 void api<{platforms:string[],trigger:string}>('/settings/shopping').then(s=>{mode.value=s.platforms.length?(s.platforms.includes('jd')?'':'pdd-')+s.trigger:'off'}).catch(()=>{})
 statusTimer=window.setInterval(async()=>{
  if(document.hidden||!status.value)return
  try{await checkCommerce()}
  catch{if(status.value)status.value.commerce_ready=false}
 },5000)
 try{status.value=await api<Status>('/status');await refreshSessions();await checkCommerce()}
 catch(e){error.value='无法连接后端：'+(e as Error).message}
})
</script>
<template>
<Desktop :connected="!!status?.commerce_ready" :busy="busy" @model-saved="syncModel" @mode="mode=$event" v-slot="{openPlatform}"><div class="workspace">
 <SessionSidebar :sessions="sessions" :active-id="selected" :busy="busy||loading" @open="openSession" @new="newChat" @changed="refreshSessions" @updated="sessionUpdated" @deleted="sessionDeleted"/>
 <main class="conversation">
  <header class="topbar"><div><span class="eyebrow">PERSONAL SHOPPING ASSISTANT</span><h1>{{title}}</h1></div><button type="button" class="text-button" style="white-space:nowrap" @click="openPlatform">检索平台</button></header>
  <div v-if="status&&!status.model_ready" class="notice warning">尚未连接模型。<button class="text-button" @click="modelSettings">前往设置 → 模型服务</button></div>
  <div ref="chatPane" class="chat-scroll" role="region" tabindex="0" @scroll="onChatScroll" aria-label="聊天记录" :aria-busy="busy||loading">
   <div v-if="jdPaused&&!mode.startsWith('pdd-')&&mode!=='off'" class="notice warning" style="position:sticky;top:0;z-index:2">京东访问受限，查询已暂停。 <button class="text-button" @click="resumeJD" :disabled="busy">已确认恢复，解除暂停</button></div>
   <div v-if="mode!=='off'&&!mode.startsWith('pdd-')&&status&&!status.commerce_ready"  class="notice warning">请在 Edge 中启用京东扩展。</div>
   <div v-if="!messages.length" class="welcome">
    <div class="welcome-icon">✳</div><span class="eyebrow">从一个真实的需求开始</span><h2>先聊清楚，<br/><em>再做选择。</em></h2>
    <p>想买什么？说说预算和用途。</p>
    <div class="suggestions"><button v-for="example in examples" :key="example" :disabled="busy||loading" @click="draft=example;input?.focus()">{{example}}<span>↗</span></button></div>
    <div class="scope-note">{{mode==='off'?'商品检索已关闭':mode.endsWith('explicit')?'按要求查价':'需求明确后自动查价'}}</div>
   </div>
   <div v-else class="message-list">
    <article v-for="(message,i) in messages" :key="i" class="message" :class="message.role">
     <div class="message-avatar">{{message.role==='user'?'你':'g·'}}</div>
     <div class="message-body"><div class="message-label">{{message.role==='user'?'你':'Goods Advisor'}}<span v-if="message.interrupted" class="interrupted">本轮未完成</span></div>
      <div v-if="message.role==='assistant'" class="markdown" v-html="render(message.content)"></div><div v-else class="user-text">{{plain(message.content)}}</div>
      <ProductResults v-if="message.role==='assistant'&&message.commerce" :result="message.commerce" :busy="busy||loading||selectedLocked||mode==='off'" @ask="askProduct"/>
      <span v-if="busy&&i===messages.length-1&&!plain(message.content)" class="thinking">{{phase}}<i></i></span>
     </div>
    </article>
    <div v-if="busy&&messages.length&&plain(messages[messages.length-1].content)" class="phase"><span class="pulse-dot"></span>{{phase}}</div>
    <div v-if="lastTime!==null" class="completion">✓ 本轮已保存 · {{lastTime}} 秒</div>
   </div>
  </div>
  <div class="composer-area">
   <div v-if="selectedLocked" class="notice locked-notice" role="status">此会话已锁定，可查看历史；右键会话选择“解锁会话”后可继续。</div>
   <div v-if="error" class="notice error" role="alert">{{error}} <button v-if="selected&&!busy" @click="reloadHistory">刷新历史</button></div>
   <div v-for="warning in warnings" :key="warning" class="notice warning" role="status">{{warning}}</div>
   <form class="composer" @submit.prevent="send">
    <textarea ref="input" v-model="draft" :disabled="loading||selectedLocked" maxlength="5000" rows="2" placeholder="说说你想买什么，或者补充一个条件……" aria-label="输入消息" @keydown="compose"></textarea>
    <div class="composer-bottom"><span>{{busy?phase:'Enter 发送 · Shift + Enter 换行'}}</span><button v-if="busy" type="button" class="stop-button" @click="controller?.abort()">■ 停止</button><button v-else class="send-button" type="submit" :disabled="!draft.trim()||!status?.model_ready||loading||selectedLocked">发送 <span>↑</span></button></div>
   </form><p class="composer-note">回答可能存在错误；当前价格、库存与规格请以实际核验为准。</p>
  </div>
 </main>
 <aside class="insights">
  <div class="insights-header"><span class="eyebrow">YOUR REQUIREMENTS</span><h2>逐渐清晰的需求 <span>✧</span></h2><p>来自你的表达，随对话更新。</p></div>
  <div class="requirements-content" aria-live="polite">
   <div v-if="!requirements.length" class="requirements-empty"><div class="outline-shapes"><span></span><span></span><span></span></div><h3>好的选择，从了解自己开始。</h3><p>预算、使用场景和在意的细节<br/>会在这里逐一整理。</p><span class="tag">尚未确认需求</span></div>
   <section v-for="group in groups" :key="group.key" class="requirement-group"><h3><span :class="group.key" class="priority-dot"></span>{{group.label}}<span>{{group.items.length}}</span></h3>
    <div v-for="item in group.items" :key="item.key" class="requirement-card"><small>{{item.label}}</small><p>{{item.value}}</p><details><summary>查看原话</summary><blockquote>{{item.source}}</blockquote></details></div>
   </section>
  </div>
  <div class="insight-bottom"><button v-if="!mode.startsWith('pdd-')" class="trace-retry" :disabled="busy||loading||!status?.commerce_ready||mode==='off'" @click="openShoppingBrowser">{{mode==="off"?"京东查询已关闭":status?.commerce_ready ? "打开京东／处理登录验证" : "京东未连接"}}</button><a v-if="traceUrl&&!busy&&!traceLoading" class="trace-link" :href="traceUrl" target="_blank" rel="noopener noreferrer">查看本轮 Trace ↗</a>
   <button v-else class="trace-retry" type="button" :disabled="!selected||!status?.tracing_enabled||busy||traceLoading" @click="selected&&loadTrace(selected)">{{traceLoading?'正在获取 Trace…':status?.tracing_enabled?'获取最近一轮 Trace':'LangSmith 未开启'}}</button>
   <div class="trace-message" role="status">{{traceMessage}}</div>
   <button v-if="traceUrl&&!busy" class="text-button" :disabled="traceLoading" @click="selected&&loadTrace(selected)">↻ 重新获取链接</button>
<div class="trace-state"><span class="local-dot" :class="{muted:!status?.tracing_enabled}"></span>{{status?.tracing_enabled?'LangSmith 追踪已配置':'LangSmith 追踪未开启'}}</div><p>{{status?.tracing_enabled?'消息与需求将发送至 LangSmith。':'聊天内容保存在本机；对话发送到所选模型服务。'}}</p><details v-if="runId"><summary>本轮诊断编号</summary><code>{{runId}}</code></details><button class="text-button" :disabled="busy||loading" @click="reloadHistory">↻ 刷新会话数据</button></div>
 </aside>

</div></Desktop>
</template>
