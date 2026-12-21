// CDP may deliver dataReceived before the stream command resolves.
// Decode each base64 block independently, preserving split UTF-8 characters.
function decode(blocks) {
  const decoder=new TextDecoder('utf-8',{fatal:true})
  let text=''
  for(const block of blocks){
    if(block) text+=decoder.decode(Uint8Array.from(atob(block),c=>c.charCodeAt(0)),{stream:true})
  }
  return text+decoder.decode()
}

export function capture(send,requestId){
  const chunks=[]
  const prefix=send('Network.streamResourceContent',{requestId})
    .then(r=>r?.bufferedData).catch(()=>undefined)
  let length=0
  return {
    add(block){
      if(!block)return
      length+=block.length
      if(length>16*1024*1024)throw Error('oversize')
      chunks.push(block)
    },
    async read(){
      const first=await prefix
      if(typeof first==='string'){
        try{
          const text=decode([first,...chunks])
          if(text.trim())return JSON.parse(text)
        }catch{/* The browser may have retained a complete copy. */}
      }
      const {body,base64Encoded}=await send('Network.getResponseBody',{requestId})
      if(!body)throw Error('empty')
      return JSON.parse(base64Encoded?decode([body]):body)
    }
  }
}
