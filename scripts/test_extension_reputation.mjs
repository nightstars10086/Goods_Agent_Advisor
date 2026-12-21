import {test} from 'node:test'
import assert from 'node:assert/strict'
import {commentRequest,metrics} from '../extension/reputation.mjs'
test('comment endpoint bound to selected sku',()=>{
 const url='https://api.m.jd.com/?functionId=getLegoWareDetailComment&body='+encodeURIComponent(JSON.stringify({sku:12345}))
 assert.ok(commentRequest(url,'12345'))
 assert.ok(!commentRequest(url,'67890'))
})
test('ignore personal fields, cross-SKU data and individual ratings',()=>{
 const m=metrics({result:{goodRateShow:98,commentCount:'5万+',comments:[
 {nickname:'private',score:5,content:'屏幕很清晰，电话13800000000'},
 {referenceId:'98765',content:'另一款的内容不应出现'}
 ]}},'comments','12345')
 assert.equal(m.samples.length,1)
 assert.ok(!JSON.stringify(m).includes('private'))
 assert.ok(!JSON.stringify(m).includes('13800000000'))
 assert.equal(m.rate,'98%')
 assert.equal(m.count,'5万+')
 assert.equal(m.shop_score,undefined)
})
test('ambiguous fields cannot imply a shop score or rate',()=>{
 const m=metrics({good:1,followCount:4500,isYearFiveStarTab:true,score:5},'shop')
 assert.equal(m.shop_score,undefined)
 assert.equal(m.rate,undefined)
 assert.equal(metrics({shopScore:'4.9'},'shop').shop_score,'4.9')
})
test('shop service dimensions never become an overall score',()=>{
 const m=metrics({afterSaleScore:'4.8',customServiceScore:4.7,logisticsScore:0},'shop')
 assert.deepEqual(m.dimensions,{afterSaleScore:'4.8',customServiceScore:'4.7'})
 assert.equal(m.shop_score,undefined)
})

import {lowStars,relatedReviews} from '../extension/feedback.mjs'
test('only low ratings with comment context, SKU isolation and a bounded sample',()=>{
 const first={commentScore:1,commentData:'这款电脑风扇噪音很大',skuId:'12345'}
 const out=lowStars({comments:[first,first,{...first,commentScore:5,commentData:'这个的质量非常好'},
 {...first,skuId:'67890',commentData:'其他商品的问题'}, {score:1,content:'无评价标识内容'},
 ...Array.from({length:15},(_,i)=>({commentScore:2,content:'屏幕问题13800000000！'+i}))]},'12345')
 assert.equal(out.length,8)
 assert.deepEqual(out.filter(x=>!x.startsWith('屏幕')),['这款电脑风扇噪音很大'])
 assert.ok(!JSON.stringify(out).includes('13800000000'))
 const url='https://api.m.jd.com/?functionId=commentList&body='+encodeURIComponent(JSON.stringify({skuId:'12345'}))
 assert.ok(relatedReviews(url,'12345'))
 assert.ok(!relatedReviews(url,'23456'))
})
test('shop aggregate can exceed five but individual dimensions cannot stand in',()=>{
 assert.equal(metrics({overallScore:'9.2'},'shop').shop_score,'9.2')
 assert.equal(metrics({evaluateScore:'9.2'},'shop').shop_score,undefined)
})

import {aggregateLabel} from '../extension/feedback.mjs'
test('only accept explicit shop labels, either side of the amount',()=>{
 assert.deepEqual(aggregateLabel('店铺综合体验分：9.7'),{score_label:'店铺综合体验分',shop_score:'9.7'})
 assert.equal(aggregateLabel('4.8分 店铺星级').shop_score,'4.8')
 for(const text of ['售后 8.9 客服 10.0','店铺评分98%','店铺评分9.9%','店铺评分11.1'])assert.deepEqual(aggregateLabel(text),{})
})
test('POST reviews must identify the requested SKU before reading',()=>{
 const url='https://api.m.jd.com/?functionId=pcCommentList'
 const data=new URLSearchParams({body:JSON.stringify({skuId:'12345'})}).toString()
 assert.ok(relatedReviews(url,'12345',data))
 assert.ok(!relatedReviews(url,'54321',data))
 assert.ok(!relatedReviews(url.replace('api.m.jd.com','other.example'),'12345',data))
 assert.deepEqual(lowStars({commentInfo:{commentScore:1,commentData:'触摸板时常突然失灵'}},'12345'),['触摸板时常突然失灵'])
})
