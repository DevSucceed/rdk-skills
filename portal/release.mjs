import fs from 'node:fs'
import {fileURLToPath} from 'node:url'
import {execFileSync} from 'node:child_process'
import {collect} from './build.mjs'
import {project,tag,assetName,catalogFor,validId} from './assets.mjs'

const api='https://api.github.com/repos/'+project
const uploads='https://uploads.github.com/repos/'+project
const lookup=api+'/releases/tags/'+tag
function ensure(ok){
 if(!ok)throw Error('Release response could not be verified')
}
async function request(url,body){
 const headers={Accept:'application/vnd.github+json','X-GitHub-Api-Version':'2022-11-28'}
 if(process.env.GITHUB_TOKEN)headers.Authorization='Bearer '+process.env.GITHUB_TOKEN
 if(body)headers['Content-Type']=Buffer.isBuffer(body)?'text/markdown':'application/json'
 const res=await fetch(url,{method:body?'POST':'GET',body,headers,redirect:'error',signal:AbortSignal.timeout(30000)})
 if(res.status!==(body?201:200))throw Object.assign(Error('GitHub HTTP '+res.status),{status:res.status})
 return res.json()
}
async function find(get){
 try{
  const r=await get(lookup)
  ensure(r!==null)
  return r
 }
 catch(e){if(e.status===404)return null;throw e}
}
async function list(get,id){
 const assets=[]
 for(let page=1;page<=1000;page++){
  const rows=await get(api+'/releases/'+id+'/assets?per_page=100&page='+page)
  ensure(Array.isArray(rows)&&rows.length<=100)
  assets.push(...rows)
  if(rows.length<100)return assets
 }
 throw Error('Asset pagination limit')
}
function verifyRelease(r){
 ensure(r&&validId(r.id)&&r.tag_name===tag&&r.draft===false&&
  r.html_url==='https://github.com/'+project+'/releases/tag/'+tag)
 return r.id
}
// POST conflicts are never treated as success without reading the winner back.
export async function synchronize(items,rev,write=false,get=request){
 catalogFor(items,rev)
 let r=await find(get)
 if(r===null){
  if(!write)return []
  try{
   r=await get(api+'/releases',JSON.stringify({tag_name:tag,target_commitish:rev,name:'Skill downloads',make_latest:'false'}))
  }catch(e){
   if(![409,422].includes(e.status))throw e
   r=await find(get)
  }
 }
 const id=verifyRelease(r)
 let assets=await list(get,id)
 const snapshot=()=>catalogFor(items,rev,assets).items
 const pending=snapshot().filter(x=>x.source==='raw')
 if(!write)return assets
 for(const x of pending){
  const name=assetName(x)
  try{
   const uploaded=await get(uploads+'/releases/'+id+'/assets?name='+encodeURIComponent(name),Buffer.from(x.text))
   ensure(uploaded?.name===name)
   assets.push(uploaded)
  }catch(e){
   if(![409,422].includes(e.status))throw e
   assets=await list(get,id)
  }
  ensure(snapshot().some(y=>y.name===x.name&&y.source==='release'))
 }
 ensure(verifyRelease(await find(get))===id)
 assets=await list(get,id)
 ensure(snapshot().every(x=>x.source==='release'))
 return assets
}
if(process.argv[1]&&fs.realpathSync(process.argv[1])===fileURLToPath(import.meta.url)){
 const root=fileURLToPath(new URL('..',import.meta.url))
 const rev=execFileSync('git',['rev-parse','HEAD'],{cwd:root,encoding:'utf8'}).trim()
 const {GITHUB_REPOSITORY,GITHUB_EVENT_NAME,GITHUB_REF,GITHUB_SHA,GITHUB_TOKEN}=process.env
 const mode=process.argv[2]
 ensure(['sync','stats'].includes(mode))
 if(mode==='sync')ensure(GITHUB_TOKEN&&GITHUB_REPOSITORY===project&&GITHUB_REF==='refs/heads/main'&&
   ['push','workflow_dispatch'].includes(GITHUB_EVENT_NAME)&&GITHUB_SHA===rev)
 const assets=await synchronize(collect(root),rev,mode==='sync')
 if(mode==='stats')process.stdout.write(JSON.stringify(assets)+'\n')
 else console.log('Verified release assets:',assets.length)
}
