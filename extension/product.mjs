import {metrics} from './reputation.mjs'
// Only return the small projection consumed by the Python domain parser.
const text = (v, n=600) => ['string','number'].includes(typeof v) ? String(v).slice(0,n) : ''
const money = v => /^\d{1,9}(\.\d{1,2})?$/.test(text(v)) ? text(v) : null
export function destination(t) {
  if (t.operation==='search' && typeof t.query==='string' && t.query.trim() && t.query.length<=240 &&
      Number.isInteger(t.limit) && t.limit>=1 && t.limit<=12)
    return 'https://search.jd.com/Search?keyword='+encodeURIComponent(t.query)+(t.ascending?'&psort=2':'')+(Number.isInteger(t.page)&&t.page>1&&t.page<=8?'&page='+(2*t.page-1):'')
  if (t.operation==='detail' && typeof t.sku==='string' && /^[0-9]{5,20}$/.test(t.sku))
    return 'https://item.jd.com/'+t.sku+'.html'
  throw Error('Invalid task')
}
export function matches(task, url) {
  const u=new URL(url)
  if(u.origin!=='https://api.m.jd.com') return false
  const id=u.searchParams.get('functionId')
  return task.operation==='search'
    ? id==='pc_search_searchWare' && u.searchParams.get('keyword')===task.query
    : id==='pc_detailpage_wareBusiness'
}
export function project(t, raw) {
  if(String(raw?.code)==='605'||raw?.disposal) return {status:'verification_required'}
  if(raw?.code!=null && String(raw.code)!=='0' && String(raw.code)!=='200') return {status:'access_blocked'}
  if(t.operation==='search'){
    const rows=raw?.data?.wareList
    if(!Array.isArray(rows)) return {status:'error'}
    const wareList=rows.slice(0,60).map(x=>({
      skuId:text(x.skuId||x.wareId,30),wareName:text(x.wareName),shopName:text(x.shopName,200),jdPrice:money(x.jdPrice),reputation:metrics(x,"search",text(x.skuId||x.wareId))
    }))
    return {status:'ok',data:{data:{wareList}}}
  }
  const p=raw?.price||{}, sku=text(raw?.pageConfigVO?.skuid||p.id)
  if(sku!==t.sku || (p.id && text(p.id)!==sku) || !text(raw?.skuHeadVO?.skuTitle)) return {status:'error'}
  const attributes={}
  for(const group of ['attributes','coreAttributes']){
    const rows=raw.productAttributeVO?.[group]
    attributes[group]=Array.isArray(rows)?rows.slice(0,80).map(x=>({
      labelName:text(x.labelName,120),labelValue:text(x.labelValue)
    })):[]
  }
  return {status:'ok',data:{
    reputation:metrics(raw.itemShopInfo,"shop",sku),pageConfigVO:{skuid:sku},skuHeadVO:{skuTitle:text(raw.skuHeadVO.skuTitle)},
    itemShopInfo:{shopName:text(raw.itemShopInfo?.shopName,200)},productAttributeVO:attributes,
    price:{regularPrice:money(p.regularPrice),finalPrice:{
      price:money(p.finalPrice?.price),priceContent:text(p.finalPrice?.priceContent,160)||null
    }}
  }}
}
