<script setup lang="ts">
import {computed,ref,watch} from 'vue'
import {api} from '../api'
const props=defineProps<{page:string;settings:any}>()
const emit=defineEmits<{saved:[settings:any]}>()
const levels={display:'商品展示',recommend:'智能推荐',track:'核实比价',alert:'降价提醒'}
const perks=['会员','优惠券','补贴','以旧换新','新人']
const draft=ref<any>({}),saving=ref(false),error=ref('')
const keys=computed(()=>props.page==='追踪偏好'?[...Object.keys(levels),'show_low','pages','details']:
 props.page==='优惠资格'?['eligible']:['auto_edge','toast','interval_seconds','max_per_ten_minutes','cache_seconds'])
draft.value=JSON.parse(JSON.stringify(props.settings))
watch(()=>props.page,()=>{error.value=''})
async function save(){
 if(saving.value)return
 saving.value=true
 const update=Object.fromEntries(keys.value.map(k=>[k,draft.value[k]]))
 try{
  const saved=await api<any>('/settings/desktop',{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({...props.settings,...update})})
  emit('saved',saved)
 }catch(e){error.value=(e as Error).message}
 finally{saving.value=false}
}
</script>
<template>
<form @submit.prevent="save">
 <h1>{{page}}</h1>
 <template v-if="page==='追踪偏好'">
  <section class="record">
   <h2>筛选门槛</h2><small>采集到的报价都会记录。核实比价与到价提醒单独判断。</small>
   <div class="limits"><b>用途</b><b>可信评分</b><b>完整度 %</b>
    <template v-for="(label,key) in levels" :key="key"><span>{{label}}</span>
     <input required type="number" min="0" max="100" :aria-label="label+'评分'" v-model.number="draft[key].score">
     <input required type="number" min="0" max="100" :aria-label="label+'完整度'" v-model.number="draft[key].coverage">
    </template>
   </div>
   <label><input type="checkbox" v-model="draft.show_low"> 显示低分候选</label>
  </section>
  <section class="record"><h2>比价范围</h2>
   <label>最多搜索页数 <input required v-model.number="draft.pages" type="number" min="1" max="8"></label>
   <label>最多核实商品数 <input required v-model.number="draft.details" type="number" min="1" max="20"></label>
  </section>
 </template>
 <section v-else-if="page==='优惠资格'" class="record">
  <h2>用于到价提醒</h2>
  <label class="perk" v-for="p in perks" :key="p"><input type="checkbox" v-model="draft.eligible" :value="p"> {{p}}</label>
 </section>
 <template v-else>
  <section class="record"><h2>后台运行</h2>
   <label><input type="checkbox" v-model="draft.auto_edge"> 任务到期自动启动 Edge</label>
   <label><input type="checkbox" v-model="draft.toast"> Windows 通知</label>
  </section>
  <section class="record"><h2>京东访问频率</h2>
   <label class="param">最短间隔（秒）<input required v-model.number="draft.interval_seconds" type="number" min="10" max="60"></label>
   <label class="param">每 10 分钟最多打开（页）<input required v-model.number="draft.max_per_ten_minutes" type="number" min="1" max="12"></label>
   <label class="param">聊天缓存（秒，0 关闭）<input required v-model.number="draft.cache_seconds" type="number" min="0" max="900"></label>
   <small>导购和追踪共用额度。</small>
  </section>
 </template>
 <p v-if="error" role="alert">{{error}}</p>
 <button class="primary" :disabled="saving">{{saving?'保存中…':'保存设置'}}</button>
</form>
</template>
<style scoped>
h2{font-size:16px;margin:0 0 16px}input{accent-color:#175747}input[type=number]{width:92px}.limits input[type=number]{width:100%}
.desk .param,.desk .perk{display:flex;align-items:center;gap:10px;padding:9px 0;margin:0;max-width:495px;cursor:pointer}
.param{justify-content:space-between}.perk+.perk{border-top:1px solid #edf0ed}[role=alert]{color:#993c32}
</style>
