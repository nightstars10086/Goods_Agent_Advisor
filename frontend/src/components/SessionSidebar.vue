<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref } from 'vue'
import { api, type Session } from '../api'
interface Section { section_id: string; name: string }
const props = defineProps<{sessions: Session[]; activeId: string|null; busy: boolean}>()
const emit = defineEmits<{open:[id:string];new:[];changed:[];updated:[session:Session];deleted:[id:string]}>()
const sections = ref<Section[]>([]), filter = ref(''), saving = ref(false), notice = ref('')
const menu = ref<{session:Session;x:number;y:number}|null>(null), moving = ref(false)
const menuEl = ref<HTMLElement|null>(null), field = ref<HTMLInputElement|null>(null), dialogEl=ref<HTMLElement|null>(null)
const dialog = ref<{kind:'rename'|'create'|'manage'|'section-rename'|'section-delete'|'delete'; session?:Session; section?:Section}|null>(null)
const value = ref(''), dialogError = ref('')
const matches = computed(()=>props.sessions.filter(s=>s.title.toLowerCase().includes(filter.value.toLowerCase())))
const pinned = computed(()=>matches.value.filter(s=>s.is_pinned))
const grouped = computed(()=>[
 ...sections.value.map(s=>({id:s.section_id,name:s.name,items:matches.value.filter(x=>!x.is_pinned&&x.section_id===s.section_id)})),
 {id:'',name:'未分区',items:matches.value.filter(x=>!x.is_pinned&&!x.section_id)}
].filter(g=>!filter.value||g.items.length))
const dialogTitle = computed(()=>({
 rename:'重命名会话',create:'新建分区',manage:'管理分区',
 'section-rename':'重命名分区','section-delete':'删除分区？',delete:'删除这段会话？'
}[dialog.value?.kind||'manage']))
const date=(s:Session)=>s.updated_at?new Date(s.updated_at).toLocaleDateString('zh-CN',{month:'short',day:'numeric'}):'历史会话'
const sectionName=(s:Session)=>sections.value.find(x=>x.section_id===s.section_id)?.name||'未分区'
const isSectionLocked=(id:string)=>props.sessions.some(s=>s.section_id===id&&s.is_locked)
async function loadSections(){sections.value=(await api<{sections:Section[]}>('/sections')).sections}
function dismiss(){menu.value=null;moving.value=false}
async function showMenu(event:MouseEvent,session:Session){
 if(props.busy||saving.value)return
 event.preventDefault();notice.value='';moving.value=false
 menu.value={session,x:event.clientX,y:event.clientY}
 await fitMenu(); await nextTick()
 menuEl.value?.querySelector<HTMLButtonElement>('button:not(:disabled)')?.focus()
}
async function fitMenu(){
 await nextTick()
 if(!menu.value||!menuEl.value)return
 const rect=menuEl.value.getBoundingClientRect()
 menu.value={...menu.value,x:Math.max(8,Math.min(menu.value.x,window.innerWidth-rect.width-8)),
  y:Math.max(8,Math.min(menu.value.y,window.innerHeight-rect.height-8))}
}
function keyboardMenu(event:KeyboardEvent,session:Session){
 if(event.key==='ContextMenu'||(event.shiftKey&&event.key==='F10')){
  event.preventDefault(); const r=(event.currentTarget as HTMLElement).getBoundingClientRect()
  void showMenu(new MouseEvent('contextmenu',{clientX:r.left+20,clientY:r.bottom}),session)
 }
}
function more(event:MouseEvent,session:Session){
 const r=(event.currentTarget as HTMLElement).getBoundingClientRect()
 void showMenu(new MouseEvent('contextmenu',{clientX:r.right,clientY:r.bottom}),session)
}
function menuKeys(event:KeyboardEvent){
 if(event.key==='Tab'){dismiss();return}
 if(!['ArrowDown','ArrowUp','Home','End'].includes(event.key))return
 event.preventDefault()
 const buttons=Array.from(menuEl.value?.querySelectorAll<HTMLButtonElement>('button:not(:disabled)')||[])
 if(!buttons.length)return
 const index=buttons.indexOf(document.activeElement as HTMLButtonElement)
 const next=event.key==='Home'?0:event.key==='End'?buttons.length-1:
  (index+(event.key==='ArrowDown'?1:-1)+buttons.length)%buttons.length
 buttons[next]?.focus()
}
async function openDialog(kind:NonNullable<typeof dialog.value>['kind'],session?:Session,section?:Section){
 dialog.value={kind,session,section};value.value=kind==='rename'?session?.title||'':kind==='section-rename'?section?.name||'':''
 dialogError.value='';dismiss();await nextTick()
 if(field.value){field.value.focus();field.value.select()}
 else dialogEl.value?.querySelector<HTMLButtonElement>('button:not(:disabled)')?.focus()
}
function closeDialog(){if(!saving.value)dialog.value=null}
function trapFocus(event:KeyboardEvent){
 if(event.key!=='Tab')return
 const elements=Array.from(dialogEl.value?.querySelectorAll<HTMLElement>('input,button:not(:disabled)')||[])
 if(!elements.length)return
 const first=elements[0],last=elements[elements.length-1]
 if(event.shiftKey&&document.activeElement===first){event.preventDefault();last.focus()}
 else if(!event.shiftKey&&document.activeElement===last){event.preventDefault();first.focus()}
}
async function patchSession(session:Session,changes:Record<string,unknown>){
 const updated=await api<Session>('/sessions/'+encodeURIComponent(session.session_id),{
  method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify(changes)})
 emit('updated',updated);emit('changed');return updated
}
async function quickChange(changes:Record<string,unknown>){
 const target=menu.value?.session;if(!target)return
 dismiss();saving.value=true;notice.value=''
 try{await patchSession(target,changes)}catch(e){notice.value=(e as Error).message}
 finally{saving.value=false}
}
async function submit(){
 const current=dialog.value;if(!current||saving.value)return
 saving.value=true;dialogError.value=''
 try{
  if(current.kind==='rename'&&current.session)await patchSession(current.session,{title:value.value.trim()})
  if(current.kind==='create'){
   const section=await api<Section>('/sections',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name:value.value.trim()})})
   await loadSections()
   if(current.session){
    try{await patchSession(current.session,{section_id:section.section_id})}
    catch(e){notice.value='分区已创建，但移动会话失败：'+(e as Error).message}
   }
  }
  if(current.kind==='section-rename'&&current.section){
   await api('/sections/'+current.section.section_id,{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify({name:value.value.trim()})})
   await loadSections()
  }
  if(current.kind==='section-delete'&&current.section){
   await api('/sections/'+current.section.section_id,{method:'DELETE'})
   await loadSections();emit('changed')
  }
  if(current.kind==='delete'&&current.session){
   await api('/sessions/'+encodeURIComponent(current.session.session_id),{method:'DELETE'})
   emit('deleted',current.session.session_id);emit('changed')
  }
  dialog.value=null
 }catch(e){dialogError.value=(e as Error).message}
 finally{saving.value=false}
}
function outside(event:PointerEvent){if(menu.value&&!menuEl.value?.contains(event.target as Node))dismiss()}
function escape(event:KeyboardEvent){
 if(event.key==='Escape'){dismiss();closeDialog()}
}
onMounted(async()=>{
 document.addEventListener('pointerdown',outside);document.addEventListener('keydown',escape)
 window.addEventListener('resize',dismiss);window.addEventListener('blur',dismiss)
 try{await loadSections()}catch(e){notice.value=(e as Error).message}
})
onUnmounted(()=>{
 document.removeEventListener('pointerdown',outside);document.removeEventListener('keydown',escape)
 window.removeEventListener('resize',dismiss);window.removeEventListener('blur',dismiss)
})
</script>
<template>
<aside class="sidebar">
 <a class="brand" href="/" aria-label="Goods Agent Advisor 首页"><img src="/assets/goods.png" alt="" width="36" height="36" style="border-radius:10px"><div>goods advisor<small>让需求先变清楚</small></div></a>
 <button class="new-chat" @click="emit('new')" :disabled="busy||saving"><span>＋</span>新的咨询</button>
 <div class="section-title">你的会话 <span>{{sessions.length}}</span></div>
 <label class="search"><span>⌕</span><input v-model="filter" placeholder="查找会话" aria-label="查找会话"/></label>
 <p v-if="notice" class="sidebar-notice" role="alert">{{notice}}</p>
 <div class="session-list">
  <section v-if="pinned.length" class="session-group">
   <h3 class="session-group-heading">置顶 <span>{{pinned.length}}</span></h3>
   <div v-for="session in pinned" :key="session.session_id" class="session-row" :class="{selected:activeId===session.session_id,locked:session.is_locked}" @contextmenu.prevent="showMenu($event,session)" @keydown="keyboardMenu($event,session)">
    <button class="session-open" :disabled="busy||saving" @click="emit('open',session.session_id)"><span class="session-name">{{session.title}}</span><small><span class="session-badge">置顶</span><span v-if="session.is_locked" class="session-badge">锁定</span>{{sectionName(session)}} · {{date(session)}}</small></button>
    <button class="session-more" :disabled="busy||saving" :aria-label="'会话操作：'+session.title" @click="more($event,session)">⋯</button>
   </div>
  </section>
  <section v-for="group in grouped" :key="group.id" class="session-group">
   <h3 class="session-group-heading">{{group.name}} <span>{{group.items.length}}</span></h3>
   <div v-for="session in group.items" :key="session.session_id" class="session-row" :class="{selected:activeId===session.session_id,locked:session.is_locked}" @contextmenu.prevent="showMenu($event,session)" @keydown="keyboardMenu($event,session)">
    <button class="session-open" :disabled="busy||saving" @click="emit('open',session.session_id)"><span class="session-name">{{session.title}}</span><small><span v-if="session.is_locked" class="session-badge">锁定</span>{{date(session)}}</small></button>
    <button class="session-more" :disabled="busy||saving" :aria-label="'会话操作：'+session.title" @click="more($event,session)">⋯</button>
   </div>
   <p v-if="!group.items.length" class="group-empty">暂无会话</p>
  </section>
  <p v-if="!sessions.length" class="sidebar-empty">第一段对话，会从这里留下。</p>
  <p v-else-if="!matches.length" class="sidebar-empty">没有找到匹配的会话</p>
 </div>
 <button class="section-manager" :disabled="busy||saving" @click="openDialog('manage')">▤ 管理分区</button>
 <div class="sidebar-footer"><span class="local-dot"></span>数据保存在本机<small>右键会话可整理、置顶或锁定</small></div>
</aside>
<Teleport to="body">
 <div v-if="menu" ref="menuEl" class="session-context-menu" role="menu" aria-label="会话操作菜单" :style="{left:menu.x+'px',top:menu.y+'px'}" @keydown="menuKeys" @contextmenu.prevent>
  <div class="context-caption">{{menu.session.title}}</div>
  <button role="menuitem" :disabled="menu.session.is_locked" @click="openDialog('rename',menu.session)">重命名</button>
  <button role="menuitem" :disabled="menu.session.is_locked" @click="quickChange({is_pinned:!menu.session.is_pinned})">{{menu.session.is_pinned?'取消置顶':'置顶会话'}}</button>
  <button role="menuitem" :disabled="menu.session.is_locked" @click="moving=!moving;fitMenu()">移动到分区 <span>›</span></button>
  <div v-if="moving" class="context-sections" role="group" aria-label="选择分区">
   <button role="menuitem" @click="quickChange({section_id:null})"><span>{{!menu.session.section_id?'✓':'　'}}</span>未分区</button>
   <button v-for="section in sections" :key="section.section_id" role="menuitem" @click="quickChange({section_id:section.section_id})"><span>{{menu.session.section_id===section.section_id?'✓':'　'}}</span>{{section.name}}</button>
   <button role="menuitem" @click="openDialog('create',menu.session)">＋ 新建分区并移入</button>
  </div>
  <button role="menuitem" @click="quickChange({is_locked:!menu.session.is_locked})">{{menu.session.is_locked?'解锁会话':'锁定会话'}}</button>
  <div class="context-divider"></div>
  <button role="menuitem" @click="openDialog('manage')">管理分区</button>
  <button role="menuitem" class="context-danger" :disabled="menu.session.is_locked" @click="openDialog('delete',menu.session)">删除会话</button>
  <p v-if="menu.session.is_locked" class="context-hint">已锁定：可查看历史，解锁后可修改和续聊。</p>
 </div>
 <div v-if="dialog" class="modal-backdrop" @click.self="closeDialog">
  <section ref="dialogEl" class="modal session-dialog" role="dialog" aria-modal="true" aria-labelledby="session-dialog-title" @keydown="trapFocus">
   <h2 id="session-dialog-title">{{dialogTitle}}</h2>
   <template v-if="dialog.kind==='manage'">
    <p>删除分区会把会话移至“未分区”，不会删除聊天内容。</p>
    <div class="section-management-list">
     <div v-for="section in sections" :key="section.section_id"><span>{{section.name}}</span><button @click="openDialog('section-rename',undefined,section)">改名</button><button :disabled="isSectionLocked(section.section_id)" :title="isSectionLocked(section.section_id)?'分区内有锁定会话，请先解锁':''" @click="openDialog('section-delete',undefined,section)">删除</button></div>
     <p v-if="!sections.length">还没有分区，可以先新建一个。</p>
    </div>
    <div class="dialog-actions"><button @click="openDialog('create')">＋ 新建分区</button><button @click="closeDialog">完成</button></div>
   </template>
   <form v-else @submit.prevent="submit">
    <label v-if="['rename','create','section-rename'].includes(dialog.kind)" class="session-dialog-label">{{dialog.kind==='rename'?'会话名称':'分区名称'}}<input ref="field" v-model="value" :maxlength="dialog.kind==='rename'?200:40" :disabled="saving" required :aria-label="dialog.kind==='rename'?'会话名称':'分区名称'"/></label>
    <p v-if="dialog.kind==='section-delete'">删除“{{dialog.section?.name}}”？其中的会话会移到“未分区”，聊天内容会保留。</p>
    <p v-if="dialog.kind==='delete'">聊天记录与需求摘要会一并删除，无法从界面恢复。</p>
    <p v-if="dialogError" class="dialog-error" role="alert">{{dialogError}}</p>
    <div class="dialog-actions"><button type="button" :disabled="saving" @click="closeDialog">取消</button><button type="submit" :class="{danger:dialog.kind==='delete'||dialog.kind==='section-delete'}" :disabled="saving||(['rename','create','section-rename'].includes(dialog.kind)&&!value.trim())">{{saving?'正在保存…':dialog.kind==='delete'||dialog.kind==='section-delete'?'确认删除':'保存'}}</button></div>
   </form>
  </section>
 </div>
</Teleport>
</template>
