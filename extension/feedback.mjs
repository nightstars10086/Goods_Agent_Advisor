// Only inspect the selected product and its own shop header.
export function shopPoint(sku,shopName){
  if(!shopName||location.origin!=='https://item.jd.com'||location.pathname!=='/'+sku+'.html')return null
  for(const n of document.querySelectorAll('a,span,strong,div')){
    if(n.childElementCount>2||n.textContent.trim()!==shopName)continue
    const r=n.getBoundingClientRect(),x=r.left+r.width/2,y=r.top+r.height/2
    if(r.width>0&&r.height>0&&x>=0&&y>=0&&y<innerHeight&&x<innerWidth&&n.contains(document.elementFromPoint(x,y)))return {x,y}
  }
  return null
}

export function aggregateLabel(text){
  const label='(店铺综合体验分|店铺综合评分|综合体验分|店铺体验分|店铺评分|店铺星级|综合评分)'
  const amount='(10(?:\\.0{1,2})?|[0-9](?:\\.\\d{1,2})?)'
  const direct=text.match(new RegExp(label+'\\s*[:：]?\\s*'+amount+'(?![\\d.%万千+])'))
  if(direct)return {score_label:direct[1],shop_score:direct[2]}
  const before=text.match(new RegExp('(?:^|\\n)\\s*'+amount+'\\s*分?\\s*'+label))
  return before?{score_label:before[2],shop_score:before[1]}:{}
}

// Works in the product tab. Only expand JD's existing read-only review controls.
export async function inspectFeedback(sku, shopName, readScore){
  const onItem=()=>location.origin==='https://item.jd.com' && location.pathname==='/'+sku+'.html'
    && !/请完成验证|拖动滑块|安全验证|访问过于频繁/.test(document.body?.innerText||'')
  const pause=ms=>new Promise(resolve=>setTimeout(resolve,ms))
  const result={filter_state:'not_seen',negative:[]}
  const visible=e=>e?.getClientRects().length && getComputedStyle(e).visibility!=='hidden'
  function find(pattern,root=document){
    return Array.from(root.querySelectorAll('span,button,div,a,li,label,strong,b'))
      .find(e=>e.childElementCount<4 && e.textContent.length<52 && pattern.test(e.textContent.replace(/\s/g,'')) && visible(e))
  }
  function usable(el){
    return el && onItem() && !el.closest('form,[contenteditable=true],a[href]:not([href="#"]):not([href^="javascript:void"])')
  }
  function selected(el){
    for(let i=0;el&&i<3;i++,el=el.parentElement){
      if(el.innerText?.length>35)return false
      if(el.getAttribute('aria-selected')==='true'||el.getAttribute('aria-checked')==='true'
        ||/(?:^|[-_\s])(active|selected|checked)(?:$|[-_\s])/i.test(el.className)
        ||el.querySelector('input:checked'))return true
    }
    return false
  }
  if(!onItem())return result
  const shop=shopName && Array.from(document.querySelectorAll('span,a,div,strong'))
    .find(e=>e.textContent.trim()===shopName && visible(e))
  result.shop_seen=!!shop
  if(shop){
    for(const type of ['mouseover','mouseenter'])shop.dispatchEvent(new MouseEvent(type,{bubbles:true}))
    await pause(400)
    const blocks=[]
    for(let n=shop,i=0;n&&i<7;i++,n=n.parentElement){
      const text=n.innerText||''
      if(text.length>900||text.includes('买家评价'))break
      blocks.push(text)
    }
    for(const n of document.querySelectorAll('[role=tooltip],[class*="shop" i],[class*="popover" i]')){
      if(!visible(n))continue
      const text=n.innerText||''
      if(text.length<=900&&text.includes(shopName))blocks.push(text)
    }
    for(const text of blocks){
      const score=readScore(text)
      if(score.shop_score){Object.assign(result,score);break}
    }
  }
  const all=find(/^(查看)?全部评价(?:[（(]?\d+(\.\d+)?万?\+?[）)]?)?$/)
  if(!usable(all))return result
  all.click()
  await pause(900)
  const badPattern=/^差评(?:[（(]?\d+(\.\d+)?万?\+?[）)]?)?$/
  const current=find(/^当前商品$/)
  let bad=find(badPattern)
  for(let i=0;!bad && i<3;i++){await pause(350);bad=find(badPattern)}
  if(!usable(bad)){
    result.filter_state=current?'no_filter':'not_seen'
    return result
  }
  // Keep the public review panel as a strict boundary. Never scan unrelated page text.
  let panel=bad
  while(panel && panel!==document.body && !(panel.innerText?.includes('好评') && panel.innerText?.includes('最新')))panel=panel.parentElement
  if(!panel||panel===document.body)return result
  let root=panel
  while(root.parentElement&&root.parentElement!==document.body && !root.querySelector('img[alt*="star"],[class*="comment-item" i],[class*="commentItem" i]')){
    if(root.parentElement.innerText?.includes('加入购物车'))break
    root=root.parentElement
  }
  const content=()=>{
    const found=new Set()
    const nodes=root.querySelectorAll('p,span,div')
    for(const n of nodes){
      if(n.childElementCount>3||!visible(n))continue
      const text=n.innerText?.trim()
      if(!text||text.length<10||text.length>1800||/京东鼓励|评价规则|举报|[年月日]\s*\d+[:：]|展开全部评价|评价须知|商品评价|隐私政策|条评价|全部评价|加入购物车/.test(text))continue
      if(n.closest('[class*="user" i],[class*="reply" i],[class*="nick" i],[class*="author" i],[class*="header" i],[class*="footer" i],[class*="merchant" i]'))continue
      const c=String(n.className)+' '+String(n.parentElement?.className)
      if(!/content|commentText|comment-text|comment_data|evaluateText|description|detailText|commentDetail|comment-detail/i.test(c))continue
      if(!n.closest('[class*="comment" i],[class*="review" i],[class*="evaluate" i],[class*="feedback" i]'))continue
      if(text.includes('\n')||!/[一-龥]{3}/.test(text))continue
      found.add(text)
    }
    return found
  }
  const previous=content()
  if(usable(current)&&panel.contains(current)&&!selected(current)){
    current.click()
    await pause(950)
    bad=find(badPattern)
    if(!usable(bad)){result.filter_state='no_filter';return result}
    for(const s of content())previous.add(s)
  }
  if(!selected(bad))bad.click()
  result.filter_state='requested'
  for(let round=0;round<6;round++){
    await pause(550)
    if(!onItem())return result
    const active=find(badPattern)
    if(!active||!selected(active))continue
    result.filter_state='selected'
    for(const text of content()){
      if(previous.has(text))continue
      const sample=text.replace(/https?:\/\/\S+|\S+@\S+|[\d-]{7,}/g,'…').replace(/\s+/g,' ').slice(0,200)
      if(!result.negative.includes(sample))result.negative.push(sample)
      if(result.negative.length>=8)break
    }
    if(result.negative.length)break
  }
  return result
}

// Only read product comment responses associated with the requested SKU.
export function relatedReviews(url,sku,postData=""){
  const u=new URL(url)
  if(u.origin!=='https://api.m.jd.com'||!/comment|wareReview/i.test(u.searchParams.get('functionId')||''))return false
  try{
    const form=new URLSearchParams(postData)
    const body=u.searchParams.get('body')||form.get('body')||(postData.startsWith('{')?postData:'{}')
    const q=JSON.parse(body)
    const ids=[q.skuId,q.sku,q.wareId,q.productId,q.skuID,q.productSkuId,q.param?.skuId,
      u.searchParams.get('skuId'),u.searchParams.get('productId'),form.get('skuId')]
    return ids.some(v=>String(v)===sku)
  }catch{return false}
}

export function lowStars(raw,sku){
  const found=new Set()
  let count=0
  function walk(node,depth){
    if(!node||typeof node!=='object'||depth>9||count++>1200||found.size>=8)return
    const ids=[node.skuId,node.sku,node.wareId,node.referenceId].filter(x=>/^\d{5,20}$/.test(String(x)))
    if(ids.some(id=>String(id)!==sku))return
    const rating=Number(node.commentScore??node.score??node.commentInfo?.commentScore)
    const text=node.commentData?.content??node.commentData?.commentContent??node.commentData??node.commentContent??node.content??node.commentInfo?.commentData
    if([1,2].includes(rating)&&typeof text==='string'&&text.trim().length>=6 &&
       (node.commentId||node.commentScore||node.creationTime||node.commentInfo?.commentScore)){
      const clean=text.replace(/<[^>]*>/g,'').replace(/https?:\/\/\S+|\S+@\S+|[\d-]{7,}/g,'…').replace(/\s+/g,' ').trim()
      found.add(clean.slice(0,200))
    }
    for(const [key,val] of Object.entries(node)){
      if(!/user|reply|image|author|address|nick|recommend|video/i.test(key))walk(val,depth+1)
    }
  }
  walk(raw,0)
  return [...found]
}
