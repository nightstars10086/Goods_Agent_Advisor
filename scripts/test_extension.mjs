import {test} from 'node:test'
import assert from 'node:assert/strict'
import {destination,matches,project} from '../extension/product.mjs'
const t={operation:'search',query:'电脑 & 14',limit:6}
test('exact origin and keyword',()=>{
 const url='https://api.m.jd.com/api?functionId=pc_search_searchWare&keyword='+encodeURIComponent(t.query)
 assert.ok(matches(t,url))
 assert.ok(!matches(t,url+'x'))
 assert.ok(!matches(t,url.replace('jd.com','jd.com.invalid')))
 assert.equal(new URL(destination(t)).searchParams.get('keyword'),t.query)
 assert.throws(()=>destination({operation:'detail',sku:'../other'}))
})
test('blocked and missing data do not become zero products',()=>{
 assert.equal(project(t,{code:605}).status,'verification_required')
 assert.equal(project(t,{}).status,'error')
 assert.equal(project(t,{data:{wareList:[]}}).status,'ok')
})
test('no unrelated fields, no ambiguous prices',()=>{
 const r=project(t,{data:{wareList:[{wareId:'12345',wareName:'test',secret:'hidden'}]}})
 assert.ok(!JSON.stringify(r).includes('hidden'))
 const detail={operation:'detail',sku:'12345'}
 const raw={pageConfigVO:{skuid:'12345'},skuHeadVO:{skuTitle:'test'},price:{p:'99',regularPrice:'129',finalPrice:{price:'109',priceContent:'领券'}}}
 const d=project(detail,raw).data
 assert.equal(d.price.finalPrice.priceContent,'领券')
 assert.equal(d.price.p,undefined)
 raw.price.id='45678'
 assert.equal(project(detail,raw).status,'error')
})
