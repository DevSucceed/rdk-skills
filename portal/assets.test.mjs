import assert from 'node:assert/strict'
import test from 'node:test'
import {createHash} from 'node:crypto'
import {assetName,catalogFor,tag,project} from './assets.mjs'
import {synchronize} from './release.mjs'

const rev='a'.repeat(40)
const skill=(name,text=name)=>({name,text,sha:createHash('sha256').update(text).digest('hex'),file:'skills/core/'+name+'/SKILL.md'})
const a=skill('dev-a'),b=skill('dev-ab'),old=skill(a.name,'v1')
const release='https://github.com/'+project+'/releases/'
const record=(x,id,download_count=id)=>({id,name:assetName(x),download_count,state:'uploaded',
 digest:'sha256:'+x.sha,browser_download_url:release+'download/'+tag+'/'+assetName(x)})
const status=n=>{throw Object.assign(Error('HTTP '+n),{status:n})}

test('exact version rollup, prefix isolation, missing current and raw fallback',()=>{
 const rows=[record(old,1),record(a,2),record(b,3,90)]
 const {items,totalDownloads}=catalogFor([a,b],rev,rows)
 assert.equal(totalDownloads,93)
 assert.deepEqual(items.map(x=>x.downloads),[3,90])
 assert.equal(items[0].downloadUrl,rows[1].browser_download_url)
 for(const snapshot of [[],[rows[0],rows[2]]]){
  const [x]=catalogFor([a],rev,snapshot).items
  assert.equal(x.downloads,0)
  assert.equal(x.downloadUrl,'https://raw.githubusercontent.com/'+project+'/'+rev+'/'+a.file)
 }
})
test('untrusted statistics, digest collisions, URL injection and overflow fail closed',()=>{
 const row=record(a,1)
 for(const bad of [{id:0},{download_count:-1},{download_count:'9'},{download_count:0.1},{state:'starter'},
   {name:'../'+row.name},{name:'a;echo'},{digest:null},{digest:'sha256:'+a.sha.slice(0,8)+'0'.repeat(56)},
   {browser_download_url:'javascript:alert(1)'},{browser_download_url:row.browser_download_url+'?redirect=1'}]){
  assert.throws(()=>catalogFor([a],rev,[{...row,...bad}]))
 }
 for(const rows of [null,{},[null],[row,record(b,1)],[row,record(a,2)],[row,record(old,2,Number.MAX_SAFE_INTEGER)],[row,record(b,2,Number.MAX_SAFE_INTEGER)]]){
  assert.throws(()=>catalogFor([a,b],rev,rows))
 }
})
function fake(rows=[],exists=true){
 const calls=[]
 const r={tag_name:tag,id:123,draft:false,html_url:release+'tag/'+tag}
 const get=async (url,body)=>{
  calls.push({url,body})
  const u=new URL(url)
  assert(['api.github.com','uploads.github.com'].includes(u.host))
  assert(u.pathname.startsWith('/repos/'+project+'/releases'))
  if(!body){
   if(url.endsWith('/tags/'+tag))return exists?r:status(404)
   const start=(Number(u.searchParams.get('page'))-1)*100
   assert(u.pathname.endsWith('/123/assets'))
   return rows.slice(start,start+100)
  }
  if(typeof body==='string'){
   assert.equal(JSON.parse(body).target_commitish,rev)
   exists=true
   if(get.race)status(422)
   return r
  }
  assert.equal(u.host,'uploads.github.com')
  const x=[a,b].find(x=>assetName(x)===u.searchParams.get('name'))
  assert(body.equals(Buffer.from(x.text)))
  if(x===b&&get.fail)status(502)
  const row=record(x,rows.length+1,0)
  rows.push(row)
  if(get.race)status(422)
  return row
 }
 return {get,calls,r,writes:()=>calls.filter(x=>x.body).length}
}
test('first publication and concurrent create/upload conflicts verify before reuse',async()=>{
 for(const race of [false,true]){
  const {get,writes}=fake([],false)
  get.race=race
  assert.equal((await synchronize([a,b],rev,true,get)).length,2)
  assert.equal(writes(),3)
  await synchronize([a,b],rev,true,get)
  assert.equal(writes(),3)
 }
})
test('read-only missing tag, pagination, no writes during schedule',async()=>{
 const missing=fake([],false)
 assert.deepEqual(await synchronize([a],rev,false,missing.get),[])
 assert.equal(missing.writes(),0)
 const rows=Array.from({length:100},(_,i)=>record(skill('dev-s'+i),i+1))
 rows.push(record(a,101))
 const {get,writes}=fake(rows)
 assert.equal((await synchronize([a,b],rev,false,get)).length,101)
 await synchronize([a],rev,true,get)
 assert.equal(writes(),0)
})
test('partial failure leaves first asset intact and retry uploads only the missing bytes',async()=>{
 const {get,writes}=fake()
 get.fail=true
 await assert.rejects(synchronize([a,b],rev,true,get),/502/)
 get.fail=false
 const rows=await synchronize([a,b],rev,true,get)
 assert.equal(writes(),3)
 assert.deepEqual(rows,[record(a,1,0),record(b,2,0)])
})
test('refuse unverified origin, permission errors, malformed asset, and ambiguous conflicts',async()=>{
 for(const n of [401,403,429,500]){
  let calls=0
  await assert.rejects(synchronize([a],rev,true,()=>{calls++;status(n)}))
  assert.equal(calls,1)
 }
 for(const change of [{digest:null},{digest:'sha256:'+b.sha.slice(0,8)+'f'.repeat(56)}]){
  const {get,writes}=fake([{...record(b,1),...change}])
  await assert.rejects(synchronize([a,b],rev,true,get))
  assert.equal(writes(),0)
 }
 const {get,r,writes}=fake()
 await assert.rejects(synchronize([a],rev,true,(url,body)=>body?status(422):get(url)))
 r.html_url='https://example.org'
 await assert.rejects(synchronize([a],rev,true,get))
 assert.equal(writes(),0)
})
test('reject injected names and paths before the first API call, and malformed tag lookup before POST',async()=>{
 const mock=fake()
 for(const edit of [{file:'skills/../dev-a/SKILL.md'},{name:'dev-a;id'},{file:'skills/core/dev-b/SKILL.md'},{sha:'a'.repeat(8)}]){
  await assert.rejects(synchronize([{...a,...edit}],rev,true,mock.get))
 }
 assert.equal(mock.calls.length,0)
 let calls=0
 await assert.rejects(synchronize([a],rev,true,()=>{calls++;return null}))
 assert.equal(calls,1)
})
