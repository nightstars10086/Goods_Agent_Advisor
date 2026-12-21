<script setup lang="ts">
import { computed, ref, nextTick, watch } from 'vue'
import { api } from '../api'

const props = defineProps<{sku:string; url?:string}>()
const busy = ref(false), error = ref(''), generated = ref('')
const anchor = ref<HTMLAnchorElement>()
const direct = computed(() => {
  if (/^\d{5,20}$/.test(props.sku)) return 'https://item.jd.com/'+props.sku+'.html'
  return /^https:\/\/mobile\.yangkeduo\.com\/goods\.html\?goods_id=\d{1,22}$/.test(props.url || '') ? props.url : ''
})
watch(() => props.sku, () => { generated.value = ''; error.value = '' })
async function resolveLink(){
  if(busy.value) return
  busy.value=true
  error.value=''
  const sku=props.sku
  try {
    const {url}=await api<{url:string}>('/commerce/pdd/products/'+encodeURIComponent(sku)+'/link',{method:'POST'})
    if (sku !== props.sku) return
    const u=new URL(url)
    if(u.protocol!=='https:' || !/(^|\.)(yangkeduo|pinduoduo)\.com$/.test(u.hostname)) throw new Error('商品链接无效')
    generated.value=url
    await nextTick()
    anchor.value?.click()
  } catch(e) {error.value=(e as Error).message}
  finally {busy.value=false}
}
</script>
<template>
  <a v-if="direct || generated" ref="anchor" class="original" :href="direct || generated" target="_blank" rel="noopener noreferrer" :title="direct?'在浏览器查看商品':'通过多多进宝推广链接打开'">查看原商品 ↗</a>
  <button v-else :disabled="busy" title="通过多多进宝推广链接打开" @click="resolveLink">{{busy?'获取链接…':'查看原商品 ↗'}}</button>
  <span v-if="error" class="link-error" role="status">{{error}}</span>
</template>
<style scoped>
a.original{display:inline-flex;align-items:center;color:var(--accent,#126049);font-size:13px;font-weight:600;padding:5px 8px;white-space:nowrap;text-decoration:none}
a.original:hover,a.original:focus-visible{text-decoration:underline}
.link-error{font-size:12px;color:#a14725;overflow-wrap:anywhere}
</style>
