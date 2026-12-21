<script setup lang="ts">
import ProductLink from "./ProductLink.vue"
import {computed,ref,onMounted,onUnmounted,watch} from 'vue'
import {api} from '../api'
import ModelSettings from './ModelSettings.vue'
import ShoppingSettings from './ShoppingSettings.vue'
import RuleSettings from './RuleSettings.vue'
import FavoriteDialog from './FavoriteDialog.vue'
defineProps<{connected:boolean;busy:boolean}>()
const emit=defineEmits<{modelSaved:[],mode:[mode:string]}>()
const pages=['模型服务','检索平台','追踪偏好','优惠资格','系统设置']
const page=ref(pages[0]),board=ref<HTMLElement>(),star=ref<any>()
function openSettings(name:string){
 page.value=name
 collapsed.value=false
 tab.value='设置'
}
function openModels(){openSettings('模型服务')}
function saveRules(value:any){settings.value=value;toast('已保存')}
async function savedFavorite(name:string){
 star.value=null
 folder.value=name
 toast('已保存到「'+name+'」')
 await load()
}
import PricePlot from './PricePlot.vue'
import ProductResults from './ProductResults.vue'
const tab=ref(location.hash.startsWith('#notifications')?'消息':'导购')
async function clearArchive(){
 if(!current.value||current.value.state!=='deleted'||!confirm('永久清除此已归档任务的全部版本、报价和提醒？此操作无法撤销。'))return
 await call('/watches/'+picked.value+'/archive','DELETE')
 picked.value=''
 await load()
 toast('已清理归档任务')
}
const nav=[['导购','M4 4h16v12H9l-5 4Z M8 9h8 M8 12h5'],['收藏','M12 3l3 6 7 1-5 5 1 7-6-4-6 4 1-7-5-5 7-1Z'],['价格','M3 3v18h18M6 15l5-6 4 3 6-8'],['任务','M3 12a9 9 0 1 0 18 0 9 9 0 1 0-18 0M12 7v5l4 2'],['消息','M5 10a7 7 0 0 1 14 0v5l2 3H3l2-3ZM10 21h4'],['设置','M4 6h16M4 12h16M4 18h16M8 4v4M16 10v4M10 16v4']]
const jobs=ref<any[]>([]),fav=ref<any[]>([]),notes=ref<any[]>([]),runs=ref<any[]>([]),versions=ref<any[]>([])
const picked=ref(''),version=ref(0),days=ref(30),settings=ref<any>(),card=ref<any>(),draft=ref<any>(),detail=ref<any>(),quotes=ref<any[]>([])
const folder=ref(''),collapsed=ref(false),hint=ref(''),saving=ref(false)
// Local demonstration only. Never sent to the scheduler or included in live data.
const fan={id:'demo-fan',version:1,state:'demo',spec:{name:'家用静音落地扇',platform:'jd',hard:['直流变频','遥控','落地式'],hours:24,target:14900,inclusive:true}}
const demo=computed(()=>picked.value===fan.id)
const demoRuns=Array.from({length:30},(_,i)=>{
 const day=new Date()
 day.setDate(day.getDate()-30+i)
 day.setHours(10,0,0,0)
 const ts=Math.floor(day.getTime()/1000)
 const price=[219,219,219,209,209,209,209,199,199,199,209,209,209,199,199,199,189,189,189,189,179,179,189,189,189,179,179,179,169,169][i]
 const cut=[20,20,25,20,20,25,30,25,25,30,25,25,30,30,25,25,20,20,30,30,30,40,30,25,25,20,20,25,20,20][i]
 const offer=(value:number,condition='')=>({total:value*100,condition,shop:'清风家电 · 模拟店铺',title:fan.spec.name})
 return {ts,id:'sample-'+i,v:1,status:'ok',report:{observed:{normal:offer(price),conditional:offer(price-cut,'店铺券减 '+cut+' 元')},message:'家用静音落地扇 · 模拟报价'}}
}).reverse()
const jobsView=computed(()=>jobs.value.filter(j=>tab.value==='价格'||j.state!=='deleted'))
const current=computed(()=>demo.value?fan as any:jobsView.value.find(w=>w.id===picked.value))
const isPddVersion=computed(()=>versions.value.find(v=>v.v===version.value)?.spec.platform==='pdd')
const active=computed(()=>['价格','任务'].includes(tab.value))
const folders=computed(()=>[...new Set(['',...fav.value.map(f=>f.folder)])])
const priceLabels:Record<string,string>={normal:'普通价',conditional:'优惠价',single:'单买起价',group:'拼团起价'}
const kinds:any={create:'创建',update:'修改',delete:'删除',resume:'恢复',pause:'暂停'}
const states:any={demo:'模拟完成',active:'运行中',paused:'已暂停',blocked:'等待验证',deleted:'已归档',ok:'已完成',queued:'排队中',running:'采集中',empty:'无结果',error:'失败',skipped:'已跳过',unavailable:'暂不可用',access_blocked:'访问受限',verification_required:'等待验证',login_required:'待登录'}
const levels:any={display:'商品展示',recommend:'智能推荐',track:'核实比价',alert:'降价提醒'}
const benefits=['会员','优惠券','补贴','以旧换新','新人']
const time=(t:number)=>new Date(t*1000).toLocaleString('zh-CN',{hour12:false})
const money=(v:number)=>v==null?'—':'¥'+(v/100).toFixed(2)
const copy=(obj:any)=>JSON.parse(JSON.stringify(obj))
let delay=0,timer=0,token=0
function toast(text:string){hint.value=text;clearTimeout(delay);delay=window.setTimeout(()=>hint.value='',4500)}
function call(path:string,method='GET',data?:any){
 return api<any>(path,{method,headers:{'Content-Type':'application/json'},body:data?JSON.stringify(data):undefined})
}
async function safely(fn:()=>Promise<any>){try{await fn()}catch(e){toast((e as Error).message)}}
async function history(){
 const key=++token,id=picked.value
 if(!active.value||!id)return
 if(id===fan.id){
  versions.value=[{v:1,spec:fan.spec,effective:demoRuns[29].ts}]
  runs.value=tab.value==='价格'&&days.value?demoRuns.slice(0,days.value):demoRuns
  return
 }
 if(tab.value==='任务'){
  const log=await call('/watches/'+id+'/runs')
  if(token===key)runs.value=log
  return
 }
 const [info,list]=await Promise.all([call('/watches/'+id),call('/watches/'+id+'/prices?days='+days.value+'&version='+version.value)])
 if(token===key){versions.value=info.versions;runs.value=list}
}
async function load(){
 const [w,f,n]=await Promise.all([call('/watches'),call('/favorites'),call('/notifications')])
 jobs.value=w;fav.value=f;notes.value=n
 if(!folders.value.includes(folder.value))folder.value=""
 if(!current.value){picked.value=jobsView.value[0]?.id||fan.id;version.value=current.value?.version||1}
 await history()
}
function choose(w:any){picked.value=w.id;version.value=w.version;runs.value=[];void safely(history)}
watch(tab,()=>{detail.value=null;runs.value=[];void safely(load)})
watch([tab,page,picked],()=>board.value?.scrollTo(0,0),{flush:'post'})
function edit(w?:any,item?:any){
 const spec=w?copy(w.spec):{name:item?.title.slice(0,90)||'',sku:item?.sku||'',query:'',hours:6,target:0,hard:[],inclusive:true,eligible:null,track:null,alert:null}
 spec.platform??=spec.sku.startsWith('pdd_')?'pdd':'jd'
 draft.value={id:w?.id||'',spec,terms:spec.hard.join('，'),price:spec.target/100}
}
async function preview(op:string,id='',spec?:any){
 card.value=await call('/watch-actions','POST',{op,id,watch:spec})
 draft.value=null
}
async function submit(){
 const d=draft.value,s=d.spec
 s.hard=d.terms.split(/[,，、;；]/).map((x:string)=>x.trim()).filter(Boolean)
 s.target=Math.round(d.price*100)
 await preview(d.id?'update':'create',d.id,s)
}
async function decide(yes:boolean){
 if(saving.value)return
 saving.value=true
 try{
 const r=await call('/watch-actions/'+card.value.action_id+(yes?'/confirm':'/cancel'),'POST')
 card.value=null
 if(yes){picked.value=r.id;tab.value='任务';await load();if(current.value)choose(current.value);toast('已保存')}
 }finally{saving.value=false}
}
async function showRun(r:any){
 quotes.value=demo.value?[]:await call('/quotes?run='+r.id);detail.value=r
}
async function read(n:any){
 await call('/notifications/'+n.id,'PATCH')
 n.seen=1
 const r=(await call('/watches/'+n.wid+'/runs')).find((v:any)=>v.id===n.run)
 if(r)await showRun(r)
}
function onAction(e:Event){
 const {kind,item}= (e as CustomEvent).detail
 if(kind==='preview')card.value=item
 if(kind==='watch')edit(undefined,item)
 if(kind==='star')star.value=item
}
function hash(){
 if(!location.hash.startsWith('#notifications'))return
 tab.value='消息'
 const record=notes.value.find(n=>n.run===location.hash.split('/')[1])
 if(record)void safely(()=>read(record))
}
onMounted(()=>{
 window.addEventListener("open-model-settings",openModels)
 window.addEventListener('advisor',onAction);window.addEventListener('hashchange',hash)
 void safely(async()=>{settings.value=await call('/settings/desktop');await load();hash()})
 timer=window.setInterval(()=>void safely(load),15000)
})
onUnmounted(()=>{window.removeEventListener('open-model-settings',openModels);clearInterval(timer);window.removeEventListener('advisor',onAction);window.removeEventListener('hashchange',hash)})
</script>
<template>
<div class="desktop" :class="{fold:collapsed}">
<nav class="rail">
 <button class="logo" @click="collapsed=!collapsed" title="展开或收起侧栏"><img src="/assets/goods.png" width="41" height="41" alt="智选导购助手" style="border-radius:13px"></button>
 <button v-for="[label,path] in nav" :key="label" :class="{chosen:tab===label}" @click="tab===label?collapsed=!collapsed:(collapsed=false,tab=label)">
  <svg viewBox="0 0 24 24"><path :d="path"/></svg>{{label}}<i v-if="label==='消息'&&notes.some(n=>!n.seen)"></i>
 </button>
</nav>
<div v-show="tab==='导购'" class="host"><slot :open-platform="()=>openSettings('检索平台')"/></div>
<div v-if="tab!=='导购'" class="desk">
 <aside class="shelf">
 <h2>{{tab==='价格'?'价格中心':tab==='消息'?'消息中心':tab}}</h2>
 <template v-if="active">
 <button class="primary" v-if="tab==='任务'" @click="edit()">＋ 新建追踪</button>
 <button class="demo-fan" :class="{chosen:demo}" @click="choose(fan)"><span>模拟示例</span> 家用静音落地扇<small>30 天 · 每日一次</small></button>
 <button v-for="w in jobsView" :key="w.id" :class="{chosen:picked===w.id}" @click="choose(w)">{{w.spec.name}}<small>{{w.spec.platform==='pdd'?'拼多多':'京东'}} · {{w.spec.sku?'指定商品':'条件追踪'}} · {{states[w.state]}}</small></button>
 </template>
 <button v-if="tab==='收藏'" v-for="f in folders" :key="f" :class="{chosen:folder===f}" @click="folder=f">{{f||"全部收藏"}}</button>
 <template v-if="tab==='设置'">
  <button v-for="name in pages" :key="name" class="section-tab" :class="{chosen:page===name}" :aria-current="page===name?'page':undefined" @click="page=name">{{name}}</button>
 </template>
 <small v-if="tab==='消息'">{{notes.filter(n=>!n.seen).length}} 条未读</small>
 </aside>
 <main ref="board" class="board" :class="{preferences:tab==='设置'}">
 <div v-if="tab!=='设置'" class="line"><span class="cap">GOODS ADVISOR　/　{{tab}}</span><button @click="safely(load)">刷新</button></div>
 <template v-if="active">
 <section v-if="!current" class="empty">
  <h2>{{tab==='任务'?'还没有追踪任务':'暂无价格记录'}}</h2>
  <button v-if="tab==='任务'" class="primary" @click="edit()">创建第一条追踪</button>
  <button v-else class="primary" @click="tab='任务'">前往任务</button>
 </section>
 <template v-else>
 <div class="line"><h1 style="flex:1">{{current.spec.name}} <span v-if="demo" class="sim">模拟数据</span></h1>
  <button v-if="tab==='任务'" @click="tab='价格'">查看走势 ↗</button>
  <button v-else-if="current.state!=='deleted'" @click="tab='任务'">管理任务 ↗</button>
 </div>
 <template v-if="tab==='任务'">
 <section class="record plan">
  <div><small>状态</small><strong>{{states[current.state]}}</strong></div>
  <div><small>采集间隔</small><strong>每 {{current.spec.hours}} 小时</strong></div>
  <div v-if="demo"><small>已模拟采集</small><strong>30 次</strong></div>
  <div v-else><small>下次采集</small><strong>{{current.state==='active'?time(current.due):'—'}}</strong></div>
  <div><small>到价提醒</small><strong>{{current.spec.platform==='pdd'?'仅记录起价':current.spec.target?(current.spec.inclusive?'≤ ':'< ')+money(current.spec.target):'关闭'}}</strong></div>
 </section>
 <p>{{demo?'模拟店铺 · 清风家电':current.spec.platform==='pdd'?'拼多多 · '+(current.spec.sku?'指定商品':current.spec.query):current.spec.sku?'京东 SKU '+current.spec.sku:current.spec.query}} · {{current.spec.hard.join(' · ')||'指定商品'}}</p>
 <section v-if="demo" class="record demo-review"><b>30 天回顾</b><p>普通价从 ¥219 降到 ¥169，券后最低 ¥139，最近一次券后 ¥149。此示例不执行采集或通知。</p><button @click="edit()">新建我的追踪</button></section>
 <div v-else class="line">
  <button @click="edit(current)">修改条件</button>
  <button @click="safely(()=>preview(current.state==='active'?'pause':'resume',current.id))">{{current.state==='active'?'暂停':'恢复'}}</button>
  <button :disabled="current.state!=='active'" @click="safely(async()=>{await call('/watches/'+picked+'/run','POST');await load();toast('已加入队列')})">立即采集</button>
  <button @click="safely(()=>preview('delete',picked))">删除任务</button>
 </div>
 <h3>执行记录</h3>
 <p v-if="!runs.length">等待首次采集</p>
 <button class="record" v-for="r in runs" :key="r.id" @click="safely(()=>showRun(r))">
  <b>{{states[r.status]||r.status}}</b> · {{time(r.ts)}} · V{{r.v}}
  <small v-if="demo">普通价 {{money(r.report.observed.normal.total)}}　优惠价 {{money(r.report.observed.conditional.total)}}</small>
  <small v-if="r.report.gap">补查</small>
  <small v-if="!['ok','queued','running'].includes(r.status)">{{r.report.message}}</small>
 </button>
 </template>
 <template v-else>
 <button v-if="current.state==='deleted'" @click="safely(clearArchive)">永久清理此归档</button>
 <div class="line">
  <select v-model="version" @change="safely(history)"><option v-for="v in versions" :key="v.v" :value="v.v">V{{v.v}} · {{time(v.effective)}} 起</option></select>
  <select v-model="days" @change="safely(history)"><option v-for="d in [7,30,90,365,0]" :key="d" :value="d">{{d?'近 '+d+' 天':'全部时间'}}</option></select>
 </div>
 <small>{{versions.find(v=>v.v===version)?.spec.hard.join(' · ')}}</small>
 <PricePlot :reference="isPddVersion" :key="String(isPddVersion)+picked+version+':'+days" :runs="runs" @pick="r=>safely(()=>showRun(r))"/>
 <h3 v-if="runs.length">历史报价</h3>
 <button class="record price-row" v-for="r in runs" :key="r.id" @click="safely(()=>showRun(r))">
  <span>{{time(r.ts)}}</span>
  <span v-for="k in (isPddVersion?['single','group']:['normal','conditional'])" :key="k">{{priceLabels[k]}} {{money(r.report.observed?.[k]?.total)}}<small>{{r.report.observed?.[k]?.shop}} {{r.report.observed?.[k]?.condition}}</small></span>
 </button>
 </template></template></template>
 <template v-if="tab==='收藏'"><h1>我的收藏</h1><p>{{fav.length?'':'在商品卡片上点击「收藏」'}}</p>
 <section class="record" v-for="f in fav.filter(v=>!folder||folder===v.folder)" :key="f.sku"><b v-if="f.sku.startsWith('pdd_')">拼多多 · {{f.name}}</b><a v-else :href="'https://item.jd.com/'+f.sku+'.html'" target="_blank">{{f.name}} ↗</a>
 <small>{{f.folder}}</small><div class="line"><ProductLink :sku="f.sku" />
<button @click="edit(undefined,{title:f.name,sku:f.sku})">追踪</button><button @click="safely(async()=>{quotes=await call('/quotes?sku='+f.sku);detail={report:{message:quotes.length?f.name:'暂无报价'}}})">历史报价</button><button @click="star=f">移动分组</button><button @click="safely(async()=>{await call('/favorites/'+(f.sku.startsWith('pdd_')?'pdd':'jd')+'/'+f.sku,'DELETE');await load()})">取消收藏</button></div></section></template>
 <template v-if="tab==='消息'"><h1>消息中心</h1><p v-if="!notes.length">价格提醒和任务异常会出现在这里。</p><button class="record" v-for="n in notes" :key="n.id" @click="safely(()=>read(n))">{{n.seen?'':'● '}}{{n.message}}<small>{{time(n.ts)}}</small></button></template>
 <template v-if="tab==='设置'&&settings">
 <ModelSettings v-show="page==='模型服务'" @saved="emit('modelSaved')"/>
 <ShoppingSettings v-show="page==='检索平台'" :connected="connected" :busy="busy" @mode="emit('mode',$event)" @saved="toast('已保存')"/>
 <RuleSettings v-show="pages.indexOf(page)>=2" :page="page" :settings="settings" @saved="saveRules"/>
 </template>
 </main>
</div>
<FavoriteDialog v-if="star" :item="star" :favorites="fav" @close="star=null" @saved="name=>safely(()=>savedFavorite(name))"/>
<div class="veil" v-if="draft||card||detail">
 <section class="sheet">
 <template v-if="card">
  <h2>确认{{kinds[card.op]}}追踪</h2>
  <section v-for="(s,i) in [card.before?.spec,card.watch].filter(Boolean)" :key="i" class="record">
   <strong>{{card.op==='update'?(i?'修改后 · ':'原计划 · '):''}}{{s.name}}</strong>
   <p>{{s.platform==='pdd'?'拼多多 · '+(s.sku?'指定商品':s.query):s.sku?'京东 SKU '+s.sku:s.query}} · {{s.hard.join(' / ')}}</p>
   <p>每 {{s.hours}} 小时 · {{s.target?(s.inclusive?'不高于':'低于')+money(s.target)+' 时通知':'不提醒'}} · {{s.eligible?.join('、')??'继承全局优惠资格'}}</p>
   <p v-if="s.track">核实比价门槛 {{s.track.score}} 分 / {{s.track.coverage}}%</p>
   <p v-if="s.alert">提醒门槛 {{s.alert.score}} 分 / {{s.alert.coverage}}%</p>
  </section>
  <p>{{card.op==='delete'?'停止采集，保留价格历史。':'确认后生效'}}</p>
  <div class="line"><button @click="safely(()=>decide(false))">取消</button>
  <button v-if="card.watch" @click="safely(async()=>{const a=card;await decide(false);edit({id:a.before?.id,spec:a.watch})})">修改配置</button>
  <button class="primary" :disabled="saving" @click="safely(()=>decide(true))">确认{{kinds[card.op]}}</button></div>
 </template>
 <form v-else-if="draft" @submit.prevent="safely(submit)">
  <h2>{{draft.id?'修改':'新建'}}追踪</h2>
  <label>名称<input v-model.trim="draft.spec.name" required maxlength="120"></label>
  <label>检索平台 <select v-model="draft.spec.platform" @change="draft.spec.sku='';draft.price=0"><option value="jd">京东</option><option value="pdd">拼多多</option></select></label>
  <p v-if="draft.spec.platform==='pdd'">{{draft.spec.sku?'已绑定拼多多商品':'按条件搜索拼多多'}} · 仅记录单买和拼团起价</p>
  <label v-else>指定京东 SKU（留空则按条件搜索）<input v-model.trim="draft.spec.sku" pattern="[0-9]{5,20}" placeholder="商品链接中的数字"></label>
  <label v-if="!draft.spec.sku">搜索词<input v-model.trim="draft.spec.query" required placeholder="2TB 固态硬盘"></label>
  <label>硬性条件，逐项用逗号分隔<input v-model="draft.terms" :required="!draft.spec.sku" placeholder="固态硬盘，2TB，QLC，全新"></label>
  <div class="line"><label>间隔（小时）<input v-model.number="draft.spec.hours" type="number" min="1" max="720" required></label>
  <label v-if="draft.spec.platform!=='pdd'">目标价（元，0 关闭）<input v-model.number="draft.price" type="number" min="0" step=".01" required></label></div>
  <template v-if="draft.spec.platform!=='pdd'">
  <label><input type="checkbox" v-model="draft.spec.inclusive">等于目标价也提醒</label>
  <label><input type="checkbox" :checked="!!draft.spec.eligible" @change="draft.spec.eligible=draft.spec.eligible?null:[...settings.eligible]">单独设置优惠资格</label>
  <div v-if="draft.spec.eligible"><label v-for="b in benefits" :key="b"><input type="checkbox" :value="b" v-model="draft.spec.eligible">{{b}}</label></div>
  </template>
  <div v-for="k in (draft.spec.platform==='pdd'?['track']:['track','alert'])" :key="k"><label><input type="checkbox" :checked="!!draft.spec[k]" @change="draft.spec[k]=draft.spec[k]?null:copy(settings[k])">单独设置{{levels[k]}}门槛</label>
  <div v-if="draft.spec[k]" class="line"><label>评分<input type="number" min="0" max="100" v-model.number="draft.spec[k].score"></label><label>完整度 %<input type="number" min="0" max="100" v-model.number="draft.spec[k].coverage"></label></div></div>
  <div class="line"><button type="button" @click="draft=null">取消</button><button class="primary">预览任务 →</button></div>
 </form>
 <template v-else-if="detail"><button @click="detail=null">关闭</button><h2>历史报价</h2>
 <small v-if="detail.ts">{{time(detail.ts)}}{{demo?' · 模拟数据':''}}</small>
 <div v-for="(v,k) in detail.report.observed" :key="k" class="record">
  <strong>{{priceLabels[k]}} {{money(v.total)}}</strong>　{{v.condition}}
  <small>{{v.title}} · {{v.shop||'店铺未提供'}}</small>
 </div>
 <p v-if="detail.report.best?.alert">可用提醒价 {{money(detail.report.best.alert.total)}} · {{detail.report.best.alert.shop}} · {{detail.report.best.alert.condition}}</p>
 <p v-if="!quotes.length&&!Object.keys(detail.report.observed||{}).length">{{detail.report.message||"暂无报价"}}</p>
 <ProductResults v-if="quotes.length" :result="{status:'ok',query:null,observed_at:null,message:detail.ts?'采集时的商品资料':detail.report.message,products:quotes.map(q=>({...q.data,rating:{...q.data.rating,visible:true}}))}" :busy="true"/>
 </template>
 </section></div>
<div class="toast" v-if="hint">{{hint}}</div>
</div>
</template>
<style>
.desktop{height:100dvh;display:flex;overflow:hidden;--ink:#153d35;--edge:#d9e3dc}
.host,.desk{flex:1;min-width:0}.rail{display:flex;flex-direction:column;background:#102f2b;padding:12px 7px;width:68px;gap:7px;flex:none}
.rail button{background:none;color:#bbcec7;display:grid;justify-items:center;gap:5px;padding:12px 4px;border:none;font-size:12px;border-radius:12px;position:relative}
.rail button:hover,.rail .chosen{background:#305a4d;color:#dcf7ad}.rail button i{position:absolute;top:8px;right:9px;background:#ffac75;width:8px;height:8px;border-radius:50%}
.rail .logo{font:700 29px Georgia;color:#ddf6bb;margin-bottom:16px}.rail button:last-child{margin-top:auto}
.rail svg{width:21px;height:21px;fill:none;stroke:currentColor;stroke-width:1.65;stroke-linejoin:round;stroke-linecap:round}
.desk{display:flex;color:var(--ink);background:#f5f7f3}.desk button,.sheet button{border:1px solid var(--edge);padding:9px 14px;border-radius:10px;background:white;color:var(--ink);cursor:pointer}
.desk button:hover,.sheet button:hover{border-color:#90b6a0;background:#eef6ee}
.desk .primary,.sheet .primary{background:#175747;color:white}.desk .primary:hover,.sheet .primary:hover{background:#277760}
.desk .shelf{width:242px;flex:none;overflow:auto;background:#e9efe9;padding:24px 14px}
.shelf button,.shelf a{display:block;width:100%;text-align:left;margin:8px 0;padding:14px;overflow-wrap:anywhere;line-height:1.6;text-decoration:none;color:inherit}
.shelf .chosen{border-color:#74a48b;box-shadow:0 2px 5px #1232}.board small,.desk small,.sheet small{display:block;color:#657971;margin-top:6px}
.board{overflow:auto;padding:32px clamp(20px,4vw,70px) 80px;flex:1;min-width:0}
.board h1{font-size:27px;overflow-wrap:anywhere}.board h3{margin-top:30px}.board p,.sheet p,.limits{line-height:1.75;font-size:14px;color:#52665d}
.line{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin:14px 0}.cap{margin-right:auto;font-size:12px;color:#577567;letter-spacing:2px}
.board .record,.sheet .record,.plot{display:block;text-align:left;width:100%;background:white;border:1px solid var(--edge);border-radius:15px;padding:18px;margin:12px 0;line-height:1.65;overflow-wrap:anywhere}
.plotstats{display:flex;gap:14px}.plotstats>div{flex:1;padding:14px 18px;border-radius:12px;background:#f4f7f4}.plotstats strong{font-size:26px;font-weight:600}.plot svg{width:100%;max-height:340px}.plot strong{margin-right:auto}.empty{text-align:center;padding:70px 20px}
.veil{position:fixed;inset:0;background:#102a2470;display:grid;place-items:center;z-index:1000}
.sheet{width:min(630px,95vw);max-height:90dvh;overflow:auto;background:#fbfcf9;border-radius:22px;padding:28px;color:var(--ink)}
.desk label,.sheet label{display:inline-block;margin:8px 15px 8px 0;font-size:14px}.sheet form>label:has(input:not([type=checkbox])){display:block}
.desk input:not([type=checkbox]),.desk select,.sheet input:not([type=checkbox]){font:inherit;border-radius:8px;background:white;border:1px solid #cad9d0;padding:10px;color:#23483c;max-width:100%}
.sheet input:not([type=checkbox]){width:100%;display:block;margin-top:6px}.limits{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;max-width:530px;align-items:center}
.desktop .toast{position:fixed;bottom:22px;left:50%;transform:translateX(-50%);background:#183e38;color:white;padding:14px 23px;border-radius:14px;z-index:2000}
.fold .shelf,.fold .workspace .sidebar{display:none}.fold .workspace{grid-template-columns:minmax(320px,1fr) 288px}
@media(max-width:1000px){.desktop .workspace .insights{display:none}.desktop .workspace{grid-template-columns:185px minmax(0,1fr);grid-template-rows:1fr}.desktop.fold .workspace{grid-template-columns:1fr}.desktop.fold .conversation{grid-column:1}.desk .shelf{width:183px}}
.desk .section-tab{background:transparent;border-color:transparent;margin:3px 0;font-size:15px}
.desk .section-tab.chosen{background:#fff;border-color:#ccded1;color:#175747;font-weight:600}
.preferences>*{max-width:780px;margin:0 auto}
.preferences h1{margin:0 0 22px}
.board .plan,.board .price-row{display:grid;gap:16px;align-items:center;grid-template-columns:repeat(auto-fit,minmax(140px,1fr))}
.plan strong{font-size:15px}.plan small{margin:0 0 5px}.board .price-row{font-size:14px}
.demo-fan span,.sim{background:#e1eee5;color:#315f50;font-size:12px;font-weight:600;padding:4px 7px;border-radius:6px;vertical-align:middle;white-space:nowrap}
.demo-fan span{display:block;width:fit-content;margin-bottom:6px}.board .demo-review{background:#f2f7f3}
</style>



