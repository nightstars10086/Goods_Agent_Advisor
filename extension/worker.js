import {commentRequest,metrics,publicLabels} from './reputation.mjs'
import {shopPoint,aggregateLabel,inspectFeedback,relatedReviews,lowStars} from './feedback.mjs'
import {capture} from './body.mjs'
import {destination, matches, project} from './product.mjs'

let socket, heartbeat, busy=false, cancel
const badge=text=>chrome.action.setBadgeText({text})
const ignore=()=>{}
const stages={
  TAB:'创建临时标签页失败', ATT:'无法附加调试器，请检查 Edge 权限和调试提示',
  NET:'启用网络监听失败', PAGE:'启用页面监听失败', NAV:'无法打开京东页面',
  OFF:'本机助手未连接', DET:'调试连接被中断', TIME:'没有收到匹配的商品响应',
  BODY:'读取商品响应正文失败', JSON:'响应不是有效 JSON', DATA:'商品字段缺失或 SKU 不匹配',
  EVT:'页面事件处理失败', RED:'页面跳转到其他站点', ERR:'查询未完成',
  ON:'已连接本机助手'
}
function show(code){
  badge(code)
  chrome.action.setTitle({title:'京东查询 · '+(stages[code]||code)+' · 点击重连'})
}
async function run(task) {
  if(task.operation==='open_browser'){
    await chrome.tabs.create({url:'https://www.jd.com/',active:true})
    return {status:'ok'}
  }
  const url=destination(task)
  let tab
  try{tab=await chrome.tabs.create({url:'about:blank',active:false})}catch{return {status:'error',stage:'TAB'}}
  const target={tabId:tab.id}
  const send=(method,args={})=>chrome.debugger.sendCommand(target,method,args)
  const preflights=new Set()
  const low=new Set(), reviewBodies=new Map(), reviewRequests=new Set()
  let expanded=false
  let commentId, commentBody, commentStats, detail, timer
  let commentState='not_seen'
  async function complete(){
    if(!detail)return
    const product=detail
    detail=null
    clearTimeout(timer)
    const reputation=product.data.reputation
    if(commentStats){
      reputation.fields=[...new Set([...reputation.fields,...commentStats.fields])].slice(0,40)
      reputation.samples=commentStats.samples
      for(const key of ['rate','count'])if(commentStats[key])reputation[key]=commentStats[key]
    }
    reputation.comment_state=commentState
    try{
      const labels=await send('Runtime.evaluate',{
        expression:'('+publicLabels.toString()+')('+JSON.stringify(task.sku)+')',
        returnByValue:true,timeout:800
      })
      for(const key of ['rate','count']){
        const value=labels?.result?.value?.[key]
        if(typeof value==='string'&&value.length<20)reputation[key]??=value
      }
    }catch{/* Observing a label is optional. */}
    try {
      const shipping = await send('Runtime.evaluate',{
        expression:'('+shippingFacts.toString()+')('+JSON.stringify(task.sku)+')',returnByValue:true,timeout:800
      })
      product.data.shipping=shipping?.result?.value||{}
    }catch{}
    expanded=true
    try{
      const args=[task.sku,product.data.itemShopInfo.shopName].map(x=>JSON.stringify(x)).join(',')
      try{
        const point=await send('Runtime.evaluate',{
          expression:'('+shopPoint.toString()+')('+args+')',returnByValue:true,timeout:700
        })
        const pos=point?.result?.value
        if(Number.isFinite(pos?.x)&&Number.isFinite(pos?.y)){
          await send('Input.dispatchMouseEvent',{type:'mouseMoved',x:pos.x,y:pos.y})
        }
      }catch{/* CSS-only hover is optional. */}
      const probe=await send('Runtime.evaluate',{
        expression:'('+inspectFeedback.toString()+')('+args+',('+aggregateLabel.toString()+'))',awaitPromise:true,returnByValue:true,timeout:10500
      })
      const data=probe?.result?.value||{}
      if(data.shop_score && data.score_label){
        reputation.shop_score=data.shop_score
        reputation.score_label=data.score_label
      }
      reputation.fields.push(data.shop_seen?'ShopHeaderFound':'ShopHeaderMissing')
      if(data.score_label)reputation.fields.push('ExplicitShopLabel')
      if(probe?.exceptionDetails)reputation.fields.push('ReviewPanelError')
      reputation.filter_state=data.filter_state||'not_seen'
      if(data.filter_state==='selected'&&Array.isArray(data.negative)){
        for(const sample of data.negative)low.add(sample)
      }
    }catch{reputation.filter_state='not_seen'}
    reputation.fields.push(reviewBodies.size?'MatchedReviewResponse':'NoReviewResponse')
    reputation.fields.push(low.size?'HasLowSamples':'NoLowSamples')
    reputation.negative=[...low].slice(0,8)
    reputation.samples=(reputation.samples||[]).filter(s=>!reputation.negative.some(n=>n.startsWith(s))).slice(0,2)
    finish(product)
  }
  let body, finish, request, attached=false, result, leaveOpen=false
  const response=new Promise(resolve=>{finish=resolve})
  let stage='ATT'
  const timeout=setTimeout(()=>finish({status:'error',stage:'TIME'}),22000)
  const detached=source=>{
    if(source.tabId===tab.id) finish({status:'error',stage:'DET'})
  }
  cancel=()=>finish({status:'error'})
  async function event(source,method,p) {
    if(source.tabId!==tab.id || source.sessionId) return
    let step='EVT'
    try{
      if(method==='Page.frameNavigated' && !p.frame.parentId && p.frame.url.startsWith('http')){
        const host=new URL(p.frame.url).hostname
        if(host==='passport.jd.com') finish({status:'login_required'})
        else if(!['search.jd.com','item.jd.com'].includes(host)){
          leaveOpen=true
          finish({status:host.endsWith('.jd.com')?'verification_required':'error',stage:'RED'})
        }
      }
      // OPTIONS can use the same URL as the actual JD query but has no product body.
      if(method==='Network.requestWillBeSent' && p.request.method==='OPTIONS'){
        preflights.add(p.requestId)
        return
      }
      if(p.type==='Preflight' || preflights.has(p.requestId))return
      if(task.operation==='detail'){
        if(expanded){
          try{
            if(method==='Network.requestWillBeSent' && relatedReviews(p.request.url,task.sku,p.request.postData))
              reviewRequests.add(p.requestId)
            if(method==='Network.responseReceived' && p.response.status===200 && reviewBodies.size<5
               && new URL(p.response.url).origin==="https://api.m.jd.com" && (reviewRequests.has(p.requestId)||relatedReviews(p.response.url,task.sku)))reviewBodies.set(p.requestId,capture(send,p.requestId))
            const stream=reviewBodies.get(p.requestId)
            if(stream&&method==='Network.dataReceived')stream.add(p.data)
            if(stream&&method==='Network.loadingFinished'){
              const raw=await stream.read()
              if(!raw?.disposal)for(const sample of lowStars(raw,task.sku))low.add(sample)
            }
          }catch{/* optional reviews cannot invalidate product data */}
        }
        if(method==='Network.responseReceived' && !commentId && commentRequest(p.response.url,task.sku)){
          commentId=p.requestId
          if(p.response.status!==200){commentState='unavailable';return}
          commentState='pending'
          commentBody=capture(send,commentId)
        }
        if(commentBody && p.requestId===commentId){
          try{
            if(method==='Network.dataReceived')commentBody.add(p.data)
            if(method==='Network.loadingFinished'){
              const raw=await commentBody.read()
              if(raw && !raw.disposal && [undefined,0,'0',200,'200'].includes(raw.code)){
                commentStats=metrics(raw,'comments',task.sku)
                for(const sample of lowStars(raw,task.sku))low.add(sample)
                commentState='received'
              }else commentState='unavailable'
            }
          }catch{commentState='unreadable'}
          return
        }
      }
      if(method==='Network.responseReceived' && matches(task,p.response.url)){
        if([401,403,429].includes(p.response.status)) return finish({status:'access_blocked'})
        if(p.response.status===200 && !request){
          request=p.requestId
          body=capture(send,request)
        }
      }
      if(!request || p.requestId!==request)return
      if(method==='Network.dataReceived')body.add(p.data)
      if(method==='Network.loadingFailed')return finish({status:'error',stage:'BODY'})
      if(method==='Network.loadingFinished'){
        step='BODY'
        const raw=await body.read().catch(error=>{
          if(error instanceof SyntaxError)step='JSON'
          throw error
        })
        step='DATA'
        const data=project(task,raw)
        if(task.operation==='detail' && data.status==='ok'){
          detail=data
          timer=setTimeout(complete,2200)
        }else finish(data.status==='error'?{status:'error',stage:step}:data)
      }
    }catch{finish({status:'error',stage:step})}
  }
  try{
    await chrome.debugger.attach(target,'1.3')
    attached=true
    chrome.debugger.onEvent.addListener(event)
    chrome.debugger.onDetach.addListener(detached)
    stage='NET'
    await send('Network.enable',{maxTotalBufferSize:33554432,maxResourceBufferSize:8388608})
    stage='PAGE'
    await send('Page.enable')
    stage='NAV'
    await chrome.tabs.update(tab.id,{url})
    result=await response
    return result
  }catch{
    return {status:'error',stage}
  }finally{
    cancel=null
    clearTimeout(timeout)
    clearTimeout(timer)
    chrome.debugger.onEvent.removeListener(event)
    chrome.debugger.onDetach.removeListener(detached)
    if(attached) await chrome.debugger.detach(target).catch(ignore)
    if(!attached || (result?.status==='ok' && !leaveOpen)) await chrome.tabs.remove(tab.id).catch(ignore)
    else if(!task.background && (!leaveOpen || result?.status==='verification_required')) await chrome.tabs.update(tab.id,{active:true}).catch(ignore)
  }
}

function shippingFacts(sku){
  if(location.hostname!=='item.jd.com'||location.pathname!=='/'+sku+'.html')return {}
  const nodes=document.querySelectorAll('#summary-stock,.summary-stock,[class*="stockInfo"],[class*="deliveryInfo"],[class*="freight"],[class*="stock-state"],#store-prompt')
  const lines=[...nodes].filter(n=>n.getClientRects().length).flatMap(n=>n.innerText.split('\n').map(t=>t.trim()))
  const fees=new Set()
  let stock=null
  for(const line of lines){
    if(/^(免运费|包邮|运费[:：]?\s*免运费)$/.test(line))fees.add(0)
    const m=line.match(/^运费[:：]?\s*[￥¥]?\s*(\d{1,5}(?:\.\d{1,2})?)元?$/)
    if(m)fees.add(Math.round(Number(m[1])*100))
    if(/^(无货|缺货|暂不支持配送)/.test(line))stock=false
    if(stock===null && /^(有货|现货)/.test(line))stock=true
  }
  return {stock,freight:fees.size===1?[...fees][0]:null}
}
function connect(){
  if(socket && socket.readyState<2)return
  const ws=socket=new WebSocket('ws://127.0.0.1:8000/commerce/extension')
  ws.onopen=()=>{
    show('ON')
    ws.send(JSON.stringify({capability:'paging-v1'}))
    clearInterval(heartbeat)
    heartbeat=setInterval(()=>{if(ws.readyState===1)ws.send('ping')},20000)
  }
  ws.onclose=()=>{
    if(ws!==socket)return
    cancel?.()
    clearInterval(heartbeat)
    show('OFF')
    setTimeout(connect,5000)
  }
  ws.onmessage=async ({data})=>{
    if(data==='pong')return
    let task
    try{task=JSON.parse(data)}catch{return}
    if(!/^[a-f0-9]{32}$/.test(task?.id))return
    let result={status:'error'}
    if(!busy){
      busy=true
      badge('…')
      try{result=await run(task)}catch{}finally{busy=false;show(ws.readyState!==1?'OFF':result.status==='error'?(result.stage||'ERR'):'ON')}
    }
    if(ws.readyState===1)ws.send(JSON.stringify({id:task.id,...result}))
  }
}
chrome.action.onClicked.addListener(connect)
chrome.runtime.onStartup.addListener(connect)
chrome.runtime.onInstalled.addListener(connect)
chrome.alarms.onAlarm.addListener(connect)
chrome.alarms.create('reconnect',{periodInMinutes:1})
connect()
