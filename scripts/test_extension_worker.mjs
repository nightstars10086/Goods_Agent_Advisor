import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import {createHash} from 'node:crypto'

test('worker lifecycle, tab isolation and manual verification', async()=>{
 const manifest=JSON.parse(await readFile(new URL('../extension/manifest.json',import.meta.url)))
 const id=createHash('sha256').update(Buffer.from(manifest.key,'base64')).digest('hex').slice(0,32).replace(/./g,c=>String.fromCharCode(97+parseInt(c,16)))
 const backend=await readFile(new URL('../backend/app/services/extension.py',import.meta.url),'utf8')
 assert.ok(backend.includes('chrome-extension://'+id))
 const noop=()=>{}
 const listener=()=>({addListener(fn){this.fn=fn},removeListener(){delete this.fn}})
 const onEvent=listener(), onDetach=listener()
 let socket, response, reads=0, closed=0, detached=0, active=false
 globalThis.WebSocket=class {
  constructor(){socket=this;this.readyState=1}
  send(v){response=JSON.parse(v)}
 }
 globalThis.chrome={
  action:{onClicked:listener(),setBadgeText:noop,setTitle:noop},
  runtime:{onStartup:listener(),onInstalled:listener()},alarms:{onAlarm:listener(),create:noop},
  debugger:{onEvent,onDetach,attach:async()=>{},detach:async()=>{detached++},
   async sendCommand(target,method){
    if(method==='Network.getResponseBody'){
      reads++
      return {body:JSON.stringify({data:{wareList:[{wareId:'12345',wareName:'test'}]}})}
    }
   }},
  tabs:{create:async()=>({id:77}),remove:async()=>{closed++},
   async update(tabId,opts){
    if(opts.active){active=true;return}
    for(const id of [12,77]){
     const url='https://api.m.jd.com/api?functionId=pc_search_searchWare&keyword=pc'
     await onEvent.fn({tabId:id},'Network.requestWillBeSent',{requestId:'pre',request:{method:'OPTIONS'}})
     await onEvent.fn({tabId:id},'Network.responseReceived',{requestId:'pre',response:{url,status:200}})
     await onEvent.fn({tabId:id},'Network.loadingFinished',{requestId:'pre'})
     await onEvent.fn({tabId:id},'Network.responseReceived',{requestId:'r',response:{url,status:closed?403:200}})
     await onEvent.fn({tabId:id},'Network.loadingFinished',{requestId:'r'})
    }
   }}
 }
 await import('../extension/worker.js')
 const msg={data:JSON.stringify({operation:'search',query:'pc',limit:1,id:'a'.repeat(32)})}
 await socket.onmessage(msg)
 assert.equal(response.status,'ok')
 assert.equal(reads,1)
 assert.equal(closed,1)
 await socket.onmessage(msg)
 assert.equal(response.status,'access_blocked')
 assert.ok(active)
 assert.equal(closed,1)
 assert.equal(detached,2)
 assert.equal(onEvent.fn,undefined)
 chrome.debugger.attach=async()=>{throw Error('private error')}
 await socket.onmessage(msg)
 assert.equal(response.stage,'ATT')
 assert.equal(JSON.stringify(response).includes('private'),false)
})
