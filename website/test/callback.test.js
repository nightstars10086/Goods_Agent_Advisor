const test=require('node:test')
const assert=require('node:assert/strict')
const callback=require('../api/pdd/callback')
const start=require('../api/pdd/start')
function send(fn,url,cookie='',method='GET'){
 const r={headers:{},setHeader(k,v){this.headers[k]=v},status(n){this.n=n;return this},end(s){this.s=s;return this},json(s){return this.end(s)}}
 return fn({url,method,headers:{cookie,host:'demo.example'}},r)
}
test('registration endpoint and invalid requests',()=>{
 delete process.env.PDD_CLIENT_ID
 assert.equal(send(start,'/').n,503)
 assert.equal(send(callback,'/').n,200)
 assert.equal(send(callback,'/','','POST').n,405)
 assert.equal(send(callback,'/?code=bad').n,400)
})
test('browser-bound state, cancellation and duplicates',()=>{
 process.env.PDD_CLIENT_ID='test'
 process.env.PDD_SITE_ORIGIN='https://demo.example'
 const initial=send(start,'/')
 const url=new URL(initial.headers.Location)
 const cookie=initial.headers['Set-Cookie'].split(';')[0]
 const q='/?state='+url.searchParams.get('state')
 assert.equal(url.searchParams.get('redirect_uri'),'https://demo.example/api/pdd/callback')
 for(const suffix of ['','&error=denied','&code=1&code=2','&state=3&code=4']){
  assert.equal(send(callback,q+suffix,cookie).n,400)
 }
 assert.equal(send(callback,q+'&code=mock').n,400)
 const r=send(callback,q+'&code=example-secret',cookie)
 assert.equal(r.n,200)
 assert.ok(!r.s.includes('example-secret'))
 assert.match(r.headers['Set-Cookie'],/Max-Age=0/)
 assert.match(r.headers['Cache-Control'],/no-store/)
})
