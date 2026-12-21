const $=id=>document.getElementById(id)
const prices=[799,799,779,789,789,759,749,749,765,765,789,779,749,729,729,749,749,735,735,759,749,729,729,719,729,739,719,719,709,699]
const slider=document.querySelector('input')
let values
function xy(i){return [8+i*384/(values.length-1),15+(799-values[i])*1.23]}
function show(i){
 const [x,y]=xy(i),delta=values[0]-values[i]
 $('point').setAttribute('cx',x)
 $('point').setAttribute('cy',y)
 $('cursor').setAttribute('d','M'+x+' '+y+'V150')
 $('price').textContent=values[i]
 $('diff').textContent=delta?(delta>0?'↓ ':'↑ ')+'¥'+Math.abs(delta):'期初价'
 const d=new Date(2026,11,13-values.length+i)
 $('date').textContent=(d.getMonth()+1)+' 月 '+d.getDate()+' 日'
 slider.value=i
 slider.setAttribute('aria-valuetext',$('date').textContent+'，'+values[i]+' 元')
}
function draw(n){
 values=prices.slice(-n)
 const path='M'+values.map((_,i)=>xy(i).join(' ')).join(' L')
 $('line').setAttribute('d',path)
 $('fill').setAttribute('d',path+' V150 H8 Z')
 $('start').textContent=n===7?'12/06':'11/13'
 $('mid').textContent=n===7?'12/09':'11/28'
 slider.max=n-1
 document.querySelectorAll('[data-days]').forEach(b=>b.setAttribute('aria-pressed',String(+b.dataset.days===n)))
 show(n-1)
}
document.querySelectorAll('[data-days]').forEach(b=>b.onclick=()=>draw(+b.dataset.days))
slider.oninput=()=>show(+slider.value)
slider.onpointermove=e=>{if(e.pointerType==='mouse')show(Math.max(0,Math.min(+slider.max,Math.round(e.offsetX/slider.clientWidth*slider.max))))}
slider.onpointerleave=()=>{if(document.activeElement!==slider)show(+slider.max)}
draw(30)
