<script setup lang="ts">
import ProductLink from "./ProductLink.vue"
import { ref, computed } from 'vue'
import { api, type CommerceResult } from '../api'
const props = defineProps<{ result: CommerceResult; busy: boolean }>()
const emit = defineEmits<{ ask: [message: string] }>()
const opening = ref(false), browserMessage = ref('')
const reveal=ref(false)
const action=(kind:string,item:any)=>window.dispatchEvent(new CustomEvent("advisor",{detail:{kind,item}}))
const visible=computed(()=>props.result.products.filter(p=>reveal.value||p.rating?.visible!==false||p.rating?.show_low))
const details = computed(() => visible.value.filter(p => p.detail_verified))
const leads = computed(() => visible.value.filter(p => !p.detail_verified))
const groups = computed(() => [
  { label: '已核对详情', items: details.value },
  { label: '待核实', items: leads.value },
].filter(g => g.items.length))
const time = (value: string) => new Date(value).toLocaleString('zh-CN', { hour12: false })
const needsHelp = computed(() => !['ok', 'empty'].includes(props.result.status))
async function openBrowser() {
 opening.value = true
 try { browserMessage.value = (await api<CommerceResult>('/commerce/browser/open', { method: 'POST' })).message }
 catch(e) { browserMessage.value = (e as Error).message }
 finally { opening.value = false }
}
</script>
<template>
<section class="product-results" aria-label="商品证据">
 <header><strong>商品资料</strong><span>本轮结果</span></header>
 <p class="product-result-note">{{ result.message }}</p>
 <div v-if="needsHelp" class="product-access-notice" role="status">
  <p>未更新报价。</p>
  <button v-if="result.status!=='access_blocked'&&result.report?.platform!=='pdd'" :disabled="busy || opening" @click="openBrowser">{{opening?'正在打开…':'打开京东'}}</button>
  <button v-if="result.status!=='access_blocked'&&result.report?.platform!=='pdd'" :disabled="busy" @click="emit('ask', result.query ? '我已检查京东窗口，请重新搜索：'+result.query : '我已检查京东窗口，请继续上次的商品查询。')">处理后重新查询</button>
  <p v-if="browserMessage">{{browserMessage}}</p>
 </div>
 <button v-if="visible.length<result.products.length||reveal" @click="reveal=!reveal">{{reveal?'隐藏低分候选':'查看低于展示门槛的候选 ('+(result.products.length-visible.length)+')'}}</button>
 <div v-for="group in groups" :key="group.label" class="product-group">
  <h4>{{group.label}}</h4>
  <article v-for="product in group.items" :key="product.sku" class="product-card">
   <b v-if="product.source==='pdd_ddk'" class="product-title">拼多多 · {{product.title}}</b>
   <a v-else :href="'https://item.jd.com/'+product.sku+'.html'" target="_blank" rel="noopener noreferrer" class="product-title">{{product.title}} ↗</a>
   <p v-if="product.detail_verified && product.assessment" class="assessment" :class="{over:product.assessment.includes('超出预算')}">{{product.assessment}}</p>
   <p class="product-shop">{{product.shop || '店铺信息未取得'}}<span v-if="product.source!=='pdd_ddk'"> · SKU {{product.sku}}</span></p>
   <details v-if="product.rating?.checks" class="product-limits"><summary>可信 {{product.rating.score??'未知'}} 分 · 完整度 {{product.rating.coverage}}% · {{product.rating.recommend?'达到推荐门槛':'仅供核查'}}</summary>
    <p v-for="(v,k) in product.rating.checks" :key="k">{{k}} · {{v}}</p>
    <p>缺少 {{product.rating.missing.join('、')||'无'}}　运费 {{product.freight==null?'未知':'¥'+product.freight/100}}　库存 {{product.stock==null?'未知':product.stock?'有货':'缺货'}}</p>
    <a v-for="f in product.official" :href="f.url" target="_blank" rel="noopener noreferrer">厂商 {{f.model}} · {{f.excerpt}}</a>
   </details>
   <ul class="product-prices">
    <li v-for="(price,i) in product.prices" :key="i"><strong>¥{{price.amount}}</strong><span>{{price.label}}</span><small v-if="price.condition">{{price.condition}}</small></li>
    <li v-if="!product.prices.length">价格未知，需进一步查询</li>
   </ul>
   <details v-if="product.specifications.length"><summary>查看 {{product.specifications.length}} 项规格</summary><dl><div v-for="(spec,i) in product.specifications" :key="i"><dt>{{spec.name}}</dt><dd>{{spec.value}}</dd></div></dl></details>
   <details v-if="product.reputation?.negative?.length" class="negative-feedback">
    <summary>低分与差评反馈 · {{product.reputation.negative.length}} 条节选</summary>
    <p v-for="(sample,j) in product.reputation.negative" :key="j">{{j+1}}. {{sample}}</p>
    <small>低分节选，可能含其他配置。</small>
   </details>
   <p v-else-if="product.reputation?.filter_state" class="product-limits">{{product.reputation.filter_state==='no_filter'?'页面未显示差评筛选':'未采到可确认的低分评价'}}。</p>
   <details v-if="product.reputation?.samples?.length"><summary>京东展示评价 · {{product.reputation.samples.length}} 条节选</summary>
    <p v-for="(sample,j) in product.reputation.samples" :key="j">{{sample}}</p><small>可能含其他配置。</small>
   </details>
   <p class="product-limits">{{product.reputation_status}}；{{product.quality_status}}</p>
   <footer><span>采集于 {{time(product.observed_at)}}</span><div>
    <ProductLink :sku="product.sku" :url="product.url" />
    <button @click="action('star',product)">收藏</button><button @click="action('watch',product)">追踪</button>
    <button v-if="product.source==='pdd_ddk'" :disabled="busy" @click="emit('ask','请核对这款拼多多商品的最新起价 '+product.sku)">核对起价</button>
    <button v-else :disabled="busy" @click="emit('ask','请核对这款京东商品的当前价格和具体配置，并判断是否适合我的需求：https://item.jd.com/'+product.sku+'.html')">核对／刷新</button>
   </div></footer>
  </article>
 </div>
</section>
</template>
