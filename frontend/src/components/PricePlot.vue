<script setup lang="ts">
import {computed,ref,watch} from 'vue'
const props=defineProps<{runs:any[];reference?:boolean}>()
const emit=defineEmits<{pick:[r:any]}>()
const focus=ref<any>()
watch(()=>props.runs,()=>focus.value=undefined)
const series=computed(()=>[
 {key:props.reference?'single':'normal',label:props.reference?'单买起价':'普通价',color:'#126b5a'},
 {key:props.reference?'group':'conditional',label:props.reference?'拼团起价':'优惠价',color:'#b95a20'}])
const rows=computed(()=>props.runs.slice().reverse())
const point=(r:any,k:string)=>r?.report.observed?.[k]
const money=(v?:number)=>v?'¥'+(v/100).toFixed(2):'—'
const date=(t:number)=>new Date(t*1000).toLocaleDateString('zh-CN',{month:'numeric',day:'numeric'})
const stamp=(t:number)=>new Date(t*1000).toLocaleString('zh-CN',{hour12:false})
const stats=computed(()=>series.value.map(s=>{
 const prices=props.runs.map(r=>point(r,s.key)).filter(Boolean)
 const low=prices.reduce((a,b)=>!a||b.total<a.total?b:a,undefined)
 return {...s,last:prices[0],low,count:prices.length}
}))
const range=computed(()=>{
 const amounts=rows.value.flatMap(r=>series.value.map(s=>point(r,s.key)?.total)).filter(Number.isFinite)
 if(!amounts.length)return []
 let lo=Math.min(...amounts),hi=Math.max(...amounts)
 const step=Math.max(1,Math.ceil((hi-lo)/4))
 const bottom=Math.max(0,Math.floor((lo+hi)/2)-2*step)
 return [bottom,bottom+4*step]
})
function x(r:any){
 const a=rows.value[0].ts,b=rows.value.at(-1).ts
 return a===b?408:82+652*(r.ts-a)/(b-a)
}
function y(n:number){const [lo,hi]=range.value;return 200-174*(n-lo)/(hi-lo)}
function path(k:string){
 let last:any=null,d=''
 for(const r of rows.value){
  const n=point(r,k)?.total
  if(n)d+=(last&&last.v===r.v&&!r.report.gap?'L':'M')+x(r)+' '+y(n)+' '
  last=n?r:null
 }
 return d
}
const ticks=computed(()=>{
 const a=rows.value[0]?.ts,b=rows.value.at(-1)?.ts
 if(!a)return []
 const count=a===b?1:Math.min(rows.value.length,6)
 return Array.from({length:count},(_,i)=>{
   const t=count===1?a:a+(b-a)*i/(count-1)
   return {ts:t,label:b-a<86400?new Date(t*1000).toLocaleTimeString('zh-CN',{hour:'2-digit',minute:'2-digit',hour12:false}):date(t)}
 })
})
const selected=computed(()=>focus.value||props.runs.find(r=>series.value.some(s=>point(r,s.key))))
</script>
<template>
<div class="plot">
 <div class="line topline"><strong>{{reference?'商品起价走势':'页面报价走势'}}</strong><span>每次采集取各类最低报价 · 未含运费</span></div>
 <div class="plotstats">
  <div v-for="s in stats" :key="s.key" :class="{warm:s.key==='group'||s.key==='conditional'}">
   <span :style="{color:s.color}">● {{s.label}} · 最近一次</span>
   <strong :style="{color:s.color}">{{money(s.last?.total)}}</strong>
   <small v-if="s.count">区间最低 {{money(s.low.total)}}　·　{{s.count}} 次报价</small><small v-else>暂无此类报价</small>
  </div>
 </div>
 <svg v-if="range.length" viewBox="0 0 760 236" role="group" aria-label="按时间绘制的报价曲线，点击数据点查看报价">
  <g v-for="k in [0,1,2,3,4]" :key="k"><path :d="'M82 '+(26+k*43.5)+' H734'" stroke="#dde7e2" stroke-dasharray="4 4"/><text x="72" text-anchor="end" :y="31+k*43.5">{{money(range[1]-(range[1]-range[0])*k/4)==='—'?'¥0':money(range[1]-(range[1]-range[0])*k/4)}}</text></g>
  <text v-for="t in ticks" :key="t.ts" :x="x(t)" y="226" text-anchor="middle">{{t.label}}</text>
  <line v-if="selected" :x1="x(selected)" :x2="x(selected)" y1="19" y2="201" stroke="#78978c" stroke-dasharray="3 3"/>
  <g v-for="s in series" :key="s.key">
   <path :d="path(s.key)" fill="none" :stroke="s.color" stroke-width="2.6" stroke-linejoin="round"/>
   <template v-for="r in rows" :key="r.id"><circle v-if="point(r,s.key)" :cx="x(r)" :cy="y(point(r,s.key).total)" :r="selected?.id===r.id?6:4" :fill="s.color" stroke="white" tabindex="0" role="button" :aria-label="stamp(r.ts)+s.label+money(point(r,s.key).total)" @mouseenter="focus=r" @focus="focus=r" @click="emit('pick',r)" @keydown.enter="emit('pick',r)"><title>{{stamp(r.ts)}} · {{s.label}} {{money(point(r,s.key).total)}} {{point(r,s.key).shop}} {{point(r,s.key).condition}}</title></circle></template>
  </g>
 </svg>
 <div v-if="selected" class="readout"><b>{{stamp(selected.ts)}}</b><div v-for="s in series" :key="s.key"><b :style="{color:s.color}">{{s.label}} {{money(point(selected,s.key)?.total)}}</b><small>{{point(selected,s.key)?.shop}} {{point(selected,s.key)?.condition}}</small></div></div>
 <p v-else>还没有采集到价格。成功采集后会在这里绘图。</p>
</div>
</template>
<style scoped>
.topline{margin:0 0 14px;font-size:13px;color:#586d65}.topline strong{color:#183e38;font-size:17px}
.plotstats>div.warm{background:#fdf5ed}.plotstats>div{min-width:0;font-size:13px}.plotstats strong{display:block;font-variant-numeric:tabular-nums}
svg{display:block;margin:10px 0}text{font-size:13px;fill:#61776e}circle{cursor:pointer}circle:focus{outline:2px solid #334e43}
.readout{display:grid;grid-template-columns:repeat(3,1fr);align-items:center;gap:12px;padding:14px 4px 0;border-top:1px solid #e1eae3;font-size:13px}
</style>
