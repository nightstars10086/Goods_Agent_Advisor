import {test} from 'node:test'
import assert from 'node:assert/strict'
import {capture} from '../extension/body.mjs'

test('stream assembles Chinese text across early and late blocks without relying on retained body',async()=>{
  const raw={data:{wareList:[{wareName:'笔记本电脑'}]}}
  const bytes=Buffer.from(JSON.stringify(raw))
  const offset=bytes.indexOf('笔')+1
  const calls=[]
  const cap=capture(async method=>{
    calls.push(method)
    if(method!=='Network.streamResourceContent')throw Error('No resource with given identifier found')
    return {bufferedData:bytes.subarray(0,offset).toString('base64')}
  },'x')
  cap.add(bytes.subarray(offset,offset+2).toString('base64'))
  cap.add(bytes.subarray(offset+2).toString('base64'))
  assert.deepEqual(await cap.read(),raw)
  assert.deepEqual(calls,['Network.streamResourceContent'])
})
test('unsupported stream command and truncated stream fall back to retained body',async()=>{
  for(const partial of [false,true]){
    const cap=capture(async method=>{
      if(method==='Network.getResponseBody')return {body:Buffer.from('{"ok":true}').toString('base64'),base64Encoded:true}
      if(partial)return {bufferedData:'ew=='}
      throw Error('unsupported')
    },'x')
    assert.deepEqual(await cap.read(),{ok:true})
  }
})
test('unavailable body never becomes an empty search',async()=>{
  const cap=capture(async()=>{throw Error('missing')},'x')
  await assert.rejects(cap.read(),/missing/)
})
