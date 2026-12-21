// Only project public aggregates and short de-identified comments.
const scalar=v=>['number','string'].includes(typeof v)?String(v).trim():''
export function commentRequest(url,sku){
  const u=new URL(url)
  if(u.origin!=='https://api.m.jd.com'||u.searchParams.get('functionId')!=='getLegoWareDetailComment')return false
  try{
    const q=JSON.parse(u.searchParams.get('body')||'{}')
    return scalar(q.sku??q.skuId??q.wareId)===sku
  }catch{return false}
}
export function metrics(data,kind,sku){
  const out={fields:[],samples:[]}
  let visited=0
  function walk(obj,depth=0,inReview=false,inShop=false){
    if(!obj||typeof obj!=='object'||depth>8||visited++>800)return
    if(Array.isArray(obj)){
      for(const item of obj.slice(0,15))walk(item,depth+1,inReview,inShop)
      return
    }
    if(kind==='comments' && [obj.skuId,obj.sku,obj.wareId,obj.referenceId].some(id=>/^\d{5,20}$/.test(scalar(id))&&scalar(id)!==sku))return
    for(const [key,value] of Object.entries(obj)){
      if(/user|nick|author|image|avatar|video|reply|address|recommend|hotCates|personal|token|cookie/i.test(key))continue
      const v=scalar(value)
      const shop=inShop||/shop|vender|store/i.test(key)
      const review=inReview||/comments?|evaluat|feedback/i.test(key)
      if(/^[a-zA-Z]{1,45}$/.test(key)&&/good|comment|score|rate|evaluate|star|satisf/i.test(key)&&out.fields.length<30&&!out.fields.includes(key))out.fields.push(key)
      if(!shop && /^(goodRateShow|goodRate|good|goodRateText|goodRatePercent|positiveRate)$/i.test(key)){
        const m=v.match(/^(?:好评率\s*)?(\d{1,3}(?:\.\d+)?)\s*%$/)
        if(m && Number(m[1])<=100)out.rate=m[1]+'%'
        else if(/^(goodRateShow|goodRatePercent)$/i.test(key)&&/^\d{1,3}(\.\d+)?$/.test(v)&&Number(v)>1&&Number(v)<=100)out.rate=v+'%'
      }
      if(!shop&&/^(commentCount|commentCountStr|commentCountShow|commentNumStr|comment|totalCommentCount|commentCountText)$/i.test(key)&&/^\d+(\.\d+)?[万亿wW]?\+?(条评价|条评论)?$/.test(v))out.count??=v
      // A seller's service dimensions are distinct from product stars.
      if(kind==='shop' && ['evaluateScore','afterSaleScore','customServiceScore','logisticsScore'].includes(key)
          && /^\d{1,3}(\.\d{1,2})?分?$/.test(v) && parseFloat(v)>0 && parseFloat(v)<=100){
        out.dimensions??={}
        out.dimensions[key]=v.replace('分','')
      }
      if((shop||kind==='shop')&&/^(shopScore|shopRating|comprehensiveScore|overallScore|venderScore|storeScore)$/i.test(key)&&/^(?:10|[0-9])(\.\d{1,2})?分?$/.test(v)&&parseFloat(v)>0&&parseFloat(v)<=10)out.shop_score=v.replace('分','')
      if(kind==='comments'&&review&&/^(content|commentContent|commentData|commentText|evaluateContent)$/i.test(key)&&v.length>=6&&out.samples.length<3){
        const sample=v.replace(/<[^>]*>/g,'').replace(/https?:\/\/\S+|\S+@\S+|\d{7,}/g,'…').replace(/\s+/g,' ').slice(0,120)
        if(!out.samples.includes(sample))out.samples.push(sample)
      }
      if(typeof value==='object'&&(kind==='comments'||kind==='shop'||review||shop||/summary|goodRate/i.test(key)))walk(value,depth+1,review,shop)
    }
  }
  walk(data,0,kind==='comments'&&Array.isArray(data),kind==='shop')
  return out
}

// Run only on the matching product page; the full page text never leaves the tab.
export function publicLabels(sku){
  if(location.hostname!=='item.jd.com'||location.pathname!=='/'+sku+'.html')return {}
  const text=document.body?.innerText||''
  const result={}
  const rate=text.match(/好评率\s*[:：]?\s*(\d{1,3}(?:\.\d+)?)%|(\d{1,3}(?:\.\d+)?)%\s*好评率/)
  if(rate)result.rate=(rate[1]||rate[2])+'%'
  const count=text.match(/(?:用户评价|商品评价|累计评价)\s*[（(]?\s*(\d+(?:\.\d+)?[万亿]?\+?)/)
  if(count)result.count=count[1]
  return result
}
