<script setup lang="ts">
import {computed, onMounted, ref} from 'vue'
import {api} from '../api'

interface Options {
 platforms:string[]; trigger:'auto'|'explicit'; priority:'value'|'price'|'performance'
 shop:'any'|'prefer'|'only'; candidates:number; details:number; conditional:boolean; exclude:string
}
defineProps<{connected:boolean; busy:boolean}>()
const emit=defineEmits<{mode:[mode:string],saved:[]}>()
const defaults=():Options=>({platforms:['jd'],trigger:'auto',priority:'value',shop:'any',
 candidates:6,details:2,conditional:false,exclude:''})

const form=ref(defaults()), saving=ref(false), error=ref(''), loading=ref(false)
const enabled=computed(()=>form.value.platforms.length>0)
const defaultsPdd=()=>({client_id:'',secret:'',pid:'',sort:0,interval:5,ttl:300,with_coupon:false,sku_info:false,has_secret:false,warning:''})
const pdd=ref(defaultsPdd()),storedId=ref(''),testing=ref(false),notice=ref('')
const activePdd=computed(()=>form.value.platforms.includes('pdd'))
const stored=computed(()=>pdd.value.has_secret&&storedId.value===pdd.value.client_id)
function applyPdd(data:any){
 pdd.value={...defaultsPdd(),...data,secret:''}
 storedId.value=pdd.value.client_id
 notice.value=pdd.value.warning
}
function pddRequest(method:string){
 const {has_secret,warning,...body}=pdd.value
 return {method,headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}
}
async function testPdd(binding=false){
 testing.value=true;notice.value=''
 try{notice.value=(await api<{message:string}>('/settings/pdd/test'+(binding?'?check_binding=true':''),pddRequest('POST'))).message}
 catch(e){notice.value=(e as Error).message}
 finally{testing.value=false}
}
async function forget(){
 if(!confirm('清除本机多多进宝凭据并关闭拼多多检索？'))return
 saving.value=true
 try{
  const current=await api<Options>(url)
  current.platforms=current.platforms.filter(p=>p!=='pdd')
  await api(url,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify(current)})
  form.value=current;notify()
  applyPdd(await api('/settings/pdd',{method:'DELETE'}))
 }catch(e){error.value=(e as Error).message}
 finally{saving.value=false}
}
const url='/settings/shopping'
function notify(){
 emit('mode',enabled.value?(form.value.platforms.includes('jd')?'':'pdd-')+form.value.trigger:'off')
}
async function read(){
 loading.value=true;error.value=''
 try{form.value=await api<Options>(url);applyPdd(await api('/settings/pdd'));notify()}
 catch{error.value='无法读取导购设置，请检查本地服务后重试。'}
 finally{loading.value=false}
}
onMounted(read)
async function save(){
 if(testing.value)return
 saving.value=true;error.value=''
 try{
  if(activePdd.value)applyPdd(await api('/settings/pdd',pddRequest('PUT')))
  form.value=await api<Options>(url,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify(form.value)})
  notify()
  emit('saved')
 }catch(e){error.value=(e as Error).message}
 finally{saving.value=false}
}
</script>
<template>
<section class="shop-form">
 <h1>检索平台</h1>
 <form @submit.prevent="save">
  <div class="scroll">
   <p v-if="loading">正在读取设置…</p>
   <fieldset :disabled="saving||loading||testing">
    <legend>搜索平台</legend>
    <label class="switch"><span><b>京东</b><small>{{connected?'Edge 已连接':'Edge 未连接'}}</small></span>
     <input type="checkbox" role="switch" value="jd" v-model="form.platforms" aria-label="启用京东查询"/></label>
    <label class="switch"><span><b>拼多多</b><small>多多进宝官方接口 · {{stored?'已保存凭据':'待配置'}}</small></span>
     <input type="checkbox" role="switch" value="pdd" v-model="form.platforms" aria-label="启用拼多多查询"></label>
    <section v-if="activePdd" class="pdd" @input="notice='';error=''">
     <label>Client ID<input required v-model.trim="pdd.client_id" maxlength="128" autocomplete="off" placeholder="开放平台应用 ID"></label>
     <label>Client Secret<input :required="!stored" v-model="pdd.secret" type="password" autocomplete="new-password" :placeholder="stored?'已加密保存，留空保留':'输入应用密钥'"></label>
     <label>推广位 PID<input v-model.trim="pdd.pid" placeholder="已备案的 PID，例如 123_456"></label>
     <label>搜索排序<select v-model.number="pdd.sort"><option :value="0">综合</option><option :value="3">价格升序</option><option :value="9">券后价升序</option><option :value="6">销量降序</option></select></label>
     <label>请求间隔（秒）<input required type="number" min="2" max="120" v-model.number="pdd.interval"></label>
     <label>聊天缓存（秒）<input required type="number" min="0" max="1800" v-model.number="pdd.ttl"></label>
     <label><input type="checkbox" v-model="pdd.with_coupon"> 仅有券商品</label>
     <label><input type="checkbox" v-model="pdd.sku_info"> SKU 明细（需额外权限）</label>
     <div class="actions"><button type="button" @click="testPdd(true)" :disabled="testing||!pdd.pid||!pdd.client_id||(!stored&&!pdd.secret)">检查备案</button>
      <button type="button" @click="testPdd(false)" :disabled="testing||!pdd.client_id||(!stored&&!pdd.secret)">{{testing?'正在查询…':'测试连接'}}</button>
      <button type="button" v-if="pdd.has_secret" @click="forget" :disabled="testing">清除凭据</button></div>
     <small class="actions" role="status">{{notice||'拼多多直连官方 API，无需 Edge 扩展。保存后启用。'}}</small>
    </section>
   </fieldset>
   <fieldset :disabled="!enabled||saving||loading">
    <legend>何时查询</legend>
    <div class="choice"><label><input v-model="form.trigger" value="auto" type="radio"/>需求明确后自动查</label>
     <label><input v-model="form.trigger" value="explicit" type="radio"/>仅在明确要求时查</label></div>
   </fieldset>
   <fieldset :disabled="!enabled||saving||loading">
    <legend>推荐优先级</legend>
    <div class="choice"><label><input v-model="form.priority" value="value" type="radio"/>性价比</label>
     <label><input v-model="form.priority" value="price" type="radio"/>价格更低</label>
     <label><input v-model="form.priority" value="performance" type="radio"/>性能更强</label></div>
    <label v-if="form.platforms.includes('jd')" class="row">京东店铺<select v-model="form.shop"><option value="any">不限店铺</option><option value="prefer">京东自营优先</option><option value="only">仅京东自营</option></select></label>
    <label class="switch"><span>优惠价参与比较<small>含会员、补贴等优惠</small></span>
     <input type="checkbox" role="switch" v-model="form.conditional" aria-label="优惠价参与比较"/></label>
   </fieldset>
   <fieldset :disabled="!enabled||saving||loading">
    <legend>检索范围</legend>
    <label class="row">候选数量上限<input type="range" min="1" max="12" v-model.number="form.candidates" @input="form.details=Math.min(form.details,Number(($event.target as HTMLInputElement).value))"/><output>{{form.candidates}} 款</output></label>
    <label class="row">详情核对上限<input type="range" min="1" :max="Math.min(4,form.candidates)" v-model.number="form.details"/><output>{{form.details}} 款</output></label>
    <label class="terms">排除词<input v-model="form.exclude" maxlength="100" placeholder="例如 二手，翻新，展示机" /></label>
   </fieldset>
  </div>
  <div v-if="error" role="alert">{{error}} <button type="button" @click="read">重新读取</button></div>
  <footer><button type="button" :disabled="saving||loading" @click="form=defaults()">恢复默认</button>
   <button class="primary" :disabled="saving||loading||busy||testing">{{saving?'保存中…':busy?'请等待本轮结束':'保存设置'}}</button></footer>
 </form>
</section>
</template>
<style scoped>
form{background:white;border:1px solid #d9e3dc;border-radius:15px;padding:4px 22px;font-size:14px}
footer,.shop-form .switch,.shop-form .row{display:flex;align-items:center;justify-content:space-between;gap:10px}
.shop-form label{margin:0}
.shop-form input[type=range]{padding:0}
fieldset{border:0;border-bottom:1px solid #e9eadf;padding:17px 0;margin:0;min-width:0}
fieldset:disabled{opacity:.5}
fieldset:last-child{border:0}
legend{float:left;width:100%;margin-bottom:13px;font-weight:650}
legend+*{clear:both}
small{display:block;line-height:1.55;color:#687d72;font-size:12px;margin:5px 0}
label{cursor:pointer}
.choice{display:flex;gap:5px;flex-wrap:wrap}
.choice label{padding:10px 5px;flex:1;text-align:center;border:1px solid #dbe2d6;border-radius:9px;white-space:nowrap;font-size:13px}
.choice input{position:absolute;opacity:0;width:1px}
.choice label:has(:checked){background:#e6f1db;border-color:#659578;color:#214d3c;font-weight:600}
.choice label:focus-within{outline:2px solid #629984}
.row,.switch{margin:12px 0 8px}
select,.terms input{border:1px solid #dbe2d6;border-radius:8px;background:white;padding:8px;color:inherit;font:inherit}
input[role=switch]{appearance:none;flex:none;width:39px;height:22px;background:#cbd3cc;border-radius:20px;padding:3px;cursor:pointer}
input[role=switch]::before{content:"";display:block;width:16px;height:16px;background:white;border-radius:50%}
input[role=switch]:checked{background:#29614d}
input[role=switch]:checked::before{transform:translateX(17px)}
input:focus-visible{outline:2px solid #659578}
input[type=range]{width:43%;accent-color:#316550;margin-left:auto}
output{width:40px;text-align:right}
.terms{display:block;margin-top:14px}
.terms input{display:block;width:100%;margin-top:7px}
footer{border-top:1px solid #e4e7de;border-bottom:0;gap:4px;padding:13px 0}
footer button:first-child{margin-right:auto}

[role=alert]{padding:8px 24px;color:#9a412e}
@media(max-width:560px){.choice label{font-size:12px}.row{font-size:12px}}
.pdd{padding:18px;background:#f2f6f2;border-radius:13px;display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}
.pdd input:not([type=checkbox]),.pdd select{display:block;width:100%;margin-top:5px}
.pdd .actions{grid-column:1/-1;display:flex;gap:10px}
.pdd button:disabled{opacity:.5;cursor:default}
@media(max-width:920px){.pdd{grid-template-columns:1fr}}
</style>
