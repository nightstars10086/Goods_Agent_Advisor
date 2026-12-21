<script setup lang="ts">
import {computed, nextTick, onMounted, ref} from 'vue'
import {api} from '../api'
const props=defineProps<{item:any; favorites:any[]}>()
const emit=defineEmits<{close:[],saved:[folder:string]}>()
const dialog=ref<HTMLDialogElement>(), input=ref<HTMLInputElement>()
const existing=computed(()=>props.favorites.find(f=>f.sku===props.item.sku))
const groups=computed(()=>Array.from(new Set<string>(['默认',...props.favorites.map(f=>f.folder)])))
const chosen=ref(existing.value?.folder||'默认'), name=ref(''), error=ref(''), saving=ref(false)
const destination=computed(()=>chosen.value||name.value.trim())
async function add(){
 chosen.value=''
 await nextTick()
 input.value?.focus()
}
async function save(){
 if(!destination.value||saving.value)return
 saving.value=true
 error.value=''
 try{
  await api('/favorites/'+(props.item.sku.startsWith('pdd_')?'pdd':'jd')+'/'+props.item.sku+'?folder='+encodeURIComponent(destination.value),
   existing.value?{method:'PATCH'}:{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify(props.item)})
  emit('saved',destination.value)
 }catch(e){error.value=(e as Error).message}
 finally{saving.value=false}
}
onMounted(()=>dialog.value?.showModal())
</script>
<template>
<dialog ref="dialog" aria-labelledby="group-title" @cancel.prevent="!saving&&emit('close')" @click.self="!saving&&emit('close')">
 <form @submit.prevent="save">
  <h2 id="group-title">{{existing?'移动分组':'收藏到'}}</h2>
  <p>{{item.title||item.name}}</p>
  <fieldset :disabled="saving">
   <label v-for="g in groups" :key="g">
    <svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6"><path d="M3 19V5h7l2 3h9v11Z"/></svg>
    <span>{{g}}</span><input type="radio" name="group" v-model="chosen" :value="g">
   </label>
   <button v-if="chosen" type="button" @click="add">＋ 新建分组</button>
   <input v-else ref="input" v-model="name" maxlength="30" type="text" placeholder="分组名称" aria-label="分组名称" required>
  </fieldset>
  <small v-if="error" role="alert">{{error}}</small>
  <footer><button type="button" :disabled="saving" @click="emit('close')">取消</button>
   <button class="ok" :disabled="!destination||saving">{{existing?'确认移动':'确认收藏'}}</button></footer>
 </form>
</dialog>
</template>
<style scoped>
dialog{padding:0;width:min(425px,92vw);border:0;border-radius:20px;color:#193f36;background:#fafcf9;box-shadow:0 24px 80px #142a2433}
dialog::backdrop{background:#102f2b60;backdrop-filter:blur(3px)}
form{padding:26px}h2{margin:0;font-size:21px}p{font-size:14px;color:#637870;line-height:1.6;overflow-wrap:anywhere;max-height:68px;overflow:auto}
fieldset{border:0;margin:18px 0;padding:2px;max-height:43vh;overflow:auto;display:grid;gap:8px;min-width:0}
label,button,input[type=text]{font:inherit;font-size:14px;cursor:pointer;background:white;color:#225448;border:1px solid #dbe6df;padding:12px 14px;border-radius:11px}
input[type=text]{cursor:text;width:100%}label,footer{display:flex;align-items:center;gap:10px}span{flex:1;overflow-wrap:anywhere}
input{accent-color:#175747}label:has(:checked),label:hover{background:#e7f3ea;border-color:#86b19d}
fieldset button{border-style:dashed;text-align:left}footer{justify-content:flex-end}.ok{background:#175747;color:white}button:disabled{opacity:.5}small{color:#953525}
</style>
