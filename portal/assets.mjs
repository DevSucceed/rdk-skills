export const project='DevSucceed/rdk-skills'
export const tag='skills-downloads'
const base='https://github.com/'+project+'/releases/download/'+tag+'/'
export const assetName=x=>x.name+'--'+x.sha.slice(0,8)+'.SKILL.md'
export const validId=id=>Number.isSafeInteger(id)&&id>0
function requireValid(ok){
 if(!ok)throw Error('拒绝构建 · Release 资产或统计无效')
}

// This tag is dedicated to Skill files. Accept only complete GitHub records.
// Never infer provenance from an eight-character suffix or trust a supplied URL.
export function catalogFor(items,rev,assets=[]){
 requireValid(typeof rev==='string'&&/^[a-f0-9]{40}$/.test(rev)&&Array.isArray(assets))
 const ids=new Set(), names=new Map(), counts=new Map()
 for(const a of assets){
  requireValid(a&&validId(a.id)&&!ids.has(a.id)&&typeof a.name==='string'&&!names.has(a.name))
  const match=/^([a-z0-9]+(?:-[a-z0-9]+)*)--([a-f0-9]{8})\.SKILL\.md$/.exec(a.name)
  requireValid(match&&match[1].length<=64&&a.state==='uploaded'&&
    typeof a.digest==='string'&&/^sha256:[a-f0-9]{64}$/.test(a.digest)&&
    a.digest.slice(7,15)===match[2]&&a.browser_download_url===base+a.name&&
    Number.isSafeInteger(a.download_count)&&a.download_count>=0)
  ids.add(a.id)
  names.set(a.name,a)
  const sum=(counts.get(match[1])||0)+a.download_count
  requireValid(Number.isSafeInteger(sum))
  counts.set(match[1],sum)
 }
 let totalDownloads=0
 const enriched=items.map(x=>{
  requireValid(typeof x.name==='string'&&x.name.length<=64&&/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(x.name)&&
    typeof x.file==='string'&&/^skills\/(?:[A-Za-z0-9_-]+\/)+SKILL\.md$/.test(x.file)&&
    x.file.split('/').at(-2)===x.name&&typeof x.sha==='string'&&/^[0-9a-f]{64}$/.test(x.sha))
  const filename=assetName(x),current=names.get(filename)
  if(current)requireValid(current.digest==='sha256:'+x.sha)
  const downloads=current?counts.get(x.name):0
  totalDownloads+=downloads
  requireValid(Number.isSafeInteger(totalDownloads))
  const downloadUrl=current?base+filename:'https://raw.githubusercontent.com/'+project+'/'+rev+'/'+x.file
  return {...x,downloads,downloadUrl,source:current?'release':'raw'}
 })
 return {items:enriched,totalDownloads}
}
