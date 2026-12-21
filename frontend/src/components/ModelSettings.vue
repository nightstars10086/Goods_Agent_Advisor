<script setup lang="ts">
import {computed,onMounted,ref} from 'vue'
import {api} from '../api'
type Profile={provider:string;base_url:string;model:string;has_key?:boolean;thinking?:boolean}
type Config={active:string;profiles:Record<string,Profile>;warning:string}
const emit=defineEmits<{saved:[]}>()
const vendors:Record<string,[string,string,string]>={
 deepseek:['DeepSeek','https://api.deepseek.com','deepseek-v4-flash'],
 openai:['OpenAI','https://api.openai.com/v1',''],
 qwen:['通义千问 · 百炼','',''],
 compatible:['自定义 · OpenAI 兼容','',''],
 ollama:['Ollama · 本机','http://127.0.0.1:11434/v1','']
}
const config=ref<Config>(),draft=ref<Profile>({provider:'deepseek',base_url:'',model:''})
const key=ref(''),busy=ref(''),message=ref(''),failed=ref(false)
const local=computed(()=>draft.value.provider==='ollama')
const savedKey=computed(()=>{
 const stored=config.value?.profiles[draft.value.provider]
 return stored?.has_key&&stored.base_url===draft.value.base_url.trim().replace(/\/+$/,'')
})
const complete=computed(()=>draft.value.base_url.trim()&&draft.value.model.trim()&&(local.value||savedKey.value||key.value.trim()))
function select(id:string){
 const [,url,model]=vendors[id],known=config.value?.profiles[id]
 draft.value={provider:id,base_url:known?.base_url??url,model:known?.model??model,thinking:known?.thinking??false}
 key.value='';message.value='';failed.value=false
}
function init(c:Config){
 config.value=c;select(c.active)
 message.value=c.warning;failed.value=!!c.warning
}
onMounted(async()=>{
 try{init(await api<Config>('/settings/model'))}
 catch{failed.value=true;message.value='无法读取模型设置，请检查桌面服务版本。'}
})
async function submit(action:'save'|'test'|'clear'){
 if(busy.value)return
 if(action==='clear'&&!confirm('清除当前服务在应用中保存的密钥？聊天将停用，原有会话仍保留。'))return
 busy.value=action;message.value='';failed.value=false
 try{
 const initRequest={headers:{'Content-Type':'application/json'},method:action==='test'?'POST':action==='clear'?'DELETE':'PUT',
 body:action==='clear'?undefined:JSON.stringify({...draft.value,api_key:key.value.trim()})}
 if(action==='test'){
 const response=await api<{message:string}>('/settings/model/test',initRequest)
 message.value=response.message
 }else{
 init(await api<Config>('/settings/model',initRequest))
 message.value=action==='save'?'已保存，下次发送消息时生效。':'密钥已清除。'
 emit('saved')
 }
 }catch(e){failed.value=true;message.value=(e as Error).message}
 finally{busy.value=''}
}
</script>
<template>
<section id="model">
 <h1>模型服务</h1>
 <div v-if="config" class="profileBadge"><span>正在使用</span><b>{{vendors[config.active][0]}}</b><code>{{config.profiles[config.active].model}}</code><span>{{config.profiles[config.active].has_key?'已配置密钥':config.active==='ollama'?'本地连接':'待配置'}}</span></div>
 <form @submit.prevent="submit('save')" @input="message=''">
  <fieldset :disabled="!!busy||!config">
   <label>服务商<select :value="draft.provider" @change="select(($event.target as HTMLSelectElement).value)"><option v-for="(v,k) in vendors" :key="k" :value="k">{{v[0]}}</option></select></label>
   <label>模型名称<input required v-model.trim="draft.model" placeholder="服务商提供的模型 ID" maxlength="160" spellcheck="false"></label>
   <label class="wide">API 根地址<input required type="url" v-model.trim="draft.base_url" @input="key=''" :placeholder="draft.provider==='qwen'?'粘贴百炼控制台提供的兼容模式地址，结尾为 /compatible-mode/v1':'https://…/v1'" spellcheck="false" autocomplete="off"></label>
   <label class="wide">API Key {{local?'（本地可留空）':''}}<input v-model="key" type="password" autocomplete="new-password" maxlength="2048" :placeholder="savedKey?'已配置 · 留空保留原密钥':'输入该服务商的密钥'"></label>
   <label v-if="draft.provider==='deepseek'" class="wide"><input type="checkbox" v-model="draft.thinking">启用深度思考</label>
   <p class="wide">对话将发送至所选服务。测试连接可能产生费用。</p>
   <div class="wide line">
    <button class="primary" :disabled="!complete">{{busy==='save'?'保存中…':'保存并启用'}}</button>
    <button type="button" :disabled="!complete" @click="submit('test')">{{busy==='test'?'测试中…':'测试连接'}}</button>
    <button type="button" v-if="savedKey&&draft.provider===config?.active" @click="submit('clear')">清除密钥</button>
   </div>
  </fieldset>
  <p v-if="message" role="status" :class="{failed}">{{message}}</p>
 </form>
</section>
</template>
<style scoped>
#model{margin-bottom:32px;scroll-margin-top:12px}
.profileBadge{display:flex;gap:12px;flex-wrap:wrap;align-items:center;background:#e3efe7;color:#295b49;padding:15px 20px;border-radius:14px 14px 0 0;font-size:14px;overflow-wrap:anywhere}
.profileBadge span:last-child{margin-left:auto}
form{border:1px solid #d9e3dc;border-radius:0 0 14px 14px;padding:20px;background:white}
fieldset{border:0;margin:0;padding:0;display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:15px;min-width:0}
#model label{margin:0;font-weight:500;min-width:0}
#model input:not([type=checkbox]),#model select{width:100%;display:block;margin-top:6px}
.wide{grid-column:1/-1}fieldset p,fieldset .line{margin:0}#model .failed{color:#a82a28}#model button:disabled{opacity:.55;cursor:not-allowed}
</style>
