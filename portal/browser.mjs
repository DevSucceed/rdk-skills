import {spawn} from 'node:child_process'
import {existsSync,mkdirSync,mkdtempSync,realpathSync,writeFileSync,readFileSync,rmSync} from 'node:fs'
import {fileURLToPath} from 'node:url'
import {tmpdir} from 'node:os'
import assert from 'node:assert/strict'
import {createServer} from 'node:http'
import {once} from 'node:events'
import {join} from 'node:path'
import {assetName} from './assets.mjs'
import {build,collect} from './build.mjs'

// A classic vertical scrollbar occupies part of innerWidth, but not clientWidth.
export function pageFits({scrollWidth,clientWidth,innerWidth}){
 return Number.isFinite(scrollWidth)&&Number.isFinite(clientWidth)&&Number.isFinite(innerWidth)
  &&clientWidth>0&&scrollWidth===clientWidth&&clientWidth<=innerWidth
  &&innerWidth-clientWidth<=32
}
const rootWidths='('+function(){
 const {scrollWidth,clientWidth}=document.documentElement
 return {scrollWidth,clientWidth,innerWidth}
}+')()'

// Build genuine stand-alone pages in a temporary directory, never in skills/ or dist/.
function densePreview(dir,rev){
 const topics=[
  ['相机','camera','研发排障','采集','读取接口配置与帧率记录，标出异常通道'],
  ['项目','project','运营协作','协作','汇总项目进展和未决问题，列出待办与负责人'],
  ['模型','model','模型部署','推理','整理输入尺寸和量化参数，核对设备上的推理结果'],
  ['驱动','driver','系统调试','内核','对照启动日志与驱动配置，定位设备加载异常']
 ]
 const tasks=[
  ['基线核对','baseline','基线','与上次记录逐项比对。'],
  ['数据分析','analysis','分析','提取关键指标与变化趋势。'],
  ['异常复盘','review','复盘','按发生时间列出可复现步骤。'],
  ['报告整理','report','报告','生成供团队复查的摘要。'],
  ['版本对比','compare','版本','标记跨版本差异及影响范围。'],
  ['验收检查','check','验收','列出仍缺少的验收证据。']
 ]
 for(let i=0;i<24;i++){
  const [title,topic,flow,tag,description]=topics[i%4]
  const [task,slug,keyword,action]=tasks[Math.floor(i/4)]
  const name='dev-'+topic+'-'+slug
  const folder=join(dir,'skills','fixtures',String(i).padStart(2,'0'),name)
  const platform=i%3===2?'RDK-S100':'RDK-X5'
  const source=['---','name: '+name,'title: '+title+task,'author: 示例作者','workflow: '+flow,
   'description: '+description+'，'+action,'category: '+(Math.floor(i/4)%3?'domain':'core'),
   'platforms: '+platform,'triggers: '+[keyword,tag,platform,'示例','离线'].join(','),
   'always_link: '+(i<2),'---','# 仅供布局压测',''].join('\n')
  mkdirSync(folder,{recursive:true})
  writeFileSync(join(folder,'SKILL.md'),source,{mode:0o600})
 }
 const assets=collect(dir).map((x,i)=>({
  id:i+1,name:assetName(x),state:'uploaded',digest:'sha256:'+x.sha,download_count:(i*17)%9*19,
  browser_download_url:'https://github.com/DevSucceed/rdk-skills/releases/download/skills-downloads/'+assetName(x)
 }))
 return build(dir,rev,join(dir,'output'),assets,true)
}

async function runBrowser(){
const out=process.argv[3],data=JSON.parse(readFileSync('dist/catalog.json'))
if(out)mkdirSync(out,{recursive:true})
const profile=mkdtempSync(join(tmpdir(),'portal-test-'))
const fixture=join(profile,'synthetic')
const server=createServer((req,res)=>{
 const path=new URL(req.url,'http://127.0.0.1').pathname
 const file=path==='/dense/'?join(fixture,'output/index.html'):path==='/rdk-skills/'?'dist/index.html':null
 if(!file){res.writeHead(404);res.end();return}
 res.writeHead(200,{'Content-Type':'text/html; charset=utf-8','Cache-Control':'no-store'})
 res.end(readFileSync(file))
})
const proc=spawn(process.platform==='darwin'?'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome':'google-chrome',['--headless=new','--remote-debugging-pipe','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1','--disable-sync','--disable-extensions','--disable-background-networking','--no-first-run','--use-mock-keychain','--no-default-browser-check','--disable-component-update','--user-data-dir='+join(profile,'chrome'),'about:blank'],{stdio:['ignore','ignore','ignore','pipe','pipe']})
let id=0,sid,buf='',network=[],errors=0
const pending=new Map()
const send=(method,params={})=>new Promise((ok,err)=>{
 pending.set(++id,{ok,err})
 proc.stdio[3].write(JSON.stringify({id,method,params,sessionId:sid})+'\0')
})
proc.stdio[4].setEncoding('utf8')
proc.stdio[4].on('data',data=>{
 buf+=data
 let i
 while((i=buf.indexOf('\0'))>=0){
  let msg=JSON.parse(buf.slice(0,i));buf=buf.slice(i+1)
  if(msg.method==='Network.requestWillBeSent' && /^https?:/.test(msg.params.request.url)) network.push(msg.params.request.url)
  if(msg.method==='Runtime.exceptionThrown'||(msg.method==='Log.entryAdded'&&msg.params.entry.level==='error')||(msg.method==='Runtime.consoleAPICalled'&&msg.params.type==='error'))errors++
  if(pending.has(msg.id)){
   let p=pending.get(msg.id);pending.delete(msg.id)
   if(msg.error)p.err(new Error(msg.error.code))
   else p.ok(msg.result)
  }
 }
})
const wait=n=>new Promise(r=>setTimeout(r,n))
const evaluate=async expression=>{
 const {result,exceptionDetails}=await send('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true})
 if(exceptionDetails)throw Error('Evaluation failed: '+expression.slice(0,100))
 return result.value
}
const resize=(width,height,mobile=false)=>send('Emulation.setDeviceMetricsOverride',{width,height,deviceScaleFactor:out?2:1,mobile})
const shot=async file=>writeFileSync(file,Buffer.from((await send('Page.captureScreenshot',{format:'png'})).data,'base64'))
async function navigate(target){
 const n=await send('Page.navigate',{url:target})
 if(n.errorText)throw Error(n.errorText)
 for(let i=0;i<80;i++){
  if(await evaluate('document.readyState==="complete"&&typeof catalog==="object"&&location.href==='+JSON.stringify(target)))return
  await wait(150)
 }
 throw Error('Local page did not load')
}
try{
 server.listen(0,'127.0.0.1')
 await once(server,'listening')
 const origin='http://127.0.0.1:'+server.address().port
 const site=process.argv[2]||origin+'/rdk-skills/#catalog'
 assert.equal(new URL(site).hostname,'127.0.0.1')
 assert.equal(new URL(site).protocol,'http:')
 let {targetId}=await send('Target.createTarget',{url:'about:blank'})
 sid=(await send('Target.attachToTarget',{targetId,flatten:true})).sessionId
 for(let m of ['Network','Page','Runtime','Log'])await send(m+'.enable')
 await resize(1440,980)
 await navigate(site)
 await wait(500)

const at=async expr=>assert.equal(await evaluate(expr),true,'browser expectation '+expr.substring(0,80))
const checkPage=async()=>{
 const page=await evaluate(rootWidths)
 assert(pageFits(page),JSON.stringify(page))
}
const click=async selector=>{await evaluate('document.querySelector('+JSON.stringify(selector)+').click()');await wait(100)}
const key=async (key,code=key)=>{for(const type of ['keyDown','keyUp'])await send('Input.dispatchKeyEvent',{type,key,code,windowsVirtualKeyCode:key==='Escape'?27:191});await wait(120)}
const type=async q=>{await evaluate('search.value='+JSON.stringify(q)+';search.dispatchEvent(new Event("input"))')}
const snapshot=async n=>{if(out)await shot(out+'/'+n+'.png')}
const url=new URL(site)
const measure=async(width,height,expected,kind)=>{
 await resize(width,height,width<768)
 await evaluate('document.activeElement.blur();window.scrollTo(0,0)')
 await wait(180)
 const m=await evaluate('('+function(page){
  const rect=n=>n.getBoundingClientRect()
  const cards=[...grid.querySelectorAll('.card')]
  const top=rect(grid).top,first=rect(cards[0])
  const elements=[toolbar,...grid.querySelectorAll('.card,.headrow,.actions,.meta,.credit,.names')]
  return {
   width:innerWidth,height:innerHeight,scale:devicePixelRatio,
   columns:getComputedStyle(grid).gridTemplateColumns.split(' ').length,
   inRow:cards.filter(n=>rect(n).top===first.top).length,
   gridTop:top,cardWidth:first.width,maxHeight:Math.max(...cards.map(n=>rect(n).height)),
   complete:cards.filter(n=>rect(n).bottom<=innerHeight&&rect(n).top>=0).length,
   stickyHeight:rect(toolbar).height,stickyPercent:100*rect(toolbar).height/innerHeight,
   page,overflow:page.scrollWidth-page.clientWidth,
   inside:Math.max(...elements.map(n=>n.scrollWidth-n.clientWidth)),
   actions:cards.every(n=>[...n.querySelector('.actions').children].every(b=>rect(b).height<=33))
  }
 }+')('+rootWidths+')')
 console.log(kind,JSON.stringify(m))
 assert.equal(m.width,width);assert.equal(m.height,height);assert.equal(m.scale,out?2:1)
 assert.equal(m.columns,expected)
 assert.equal(m.inRow,Math.min(expected,kind==='live'?data.items.length:24))
 assert(pageFits(m.page),JSON.stringify(m.page));assert.equal(m.inside,0);assert(m.actions)
 assert(m.stickyPercent<12)
 if(width>=768)assert(m.maxHeight<=240&&m.maxHeight>=205)
 if(width===1440&&kind==='dense24')assert(m.gridTop<=380&&m.complete>=6)
}
const viewports=[[1920,1080,5],[1440,900,4],[1280,900,3],[1024,900,3],[768,1024,2],[390,844,1],[320,760,1]]
const change=async(selector,value)=>{
 await evaluate('('+function(s,v){
  const n=document.querySelector(s)
  n.value=v
  n.dispatchEvent(new Event('change',{bubbles:true}))
 }+')('+JSON.stringify(selector)+','+JSON.stringify(value)+')')
}
const firstRect=()=>evaluate('JSON.stringify(grid.querySelector(".card").getBoundingClientRect())')
const expectOrder=async sorted=>assert.deepEqual(await evaluate('visible.map(x=>x.name)'),sorted.map(x=>x.name))

const first=data.items.findIndex(x=>x.name==='dev-progress-tracker'),second=data.items.findIndex(x=>x.name==='dev-rdk-router')
const cards=()=>at('document.querySelectorAll(".card").length===catalog.items.length')
await at('location.hash==="#catalog"&&typeof catalog==="object"')
assert((await evaluate('JSON.stringify(catalog)'))===JSON.stringify(data),'catalog mismatch')
await cards()
await at('document.querySelector(".stat:last-child b").textContent===String(catalog.totalDownloads)&&items.every((x,i)=>document.querySelectorAll(".trail")[i].textContent.includes(x.downloads+" 次下载"))')
await at('(()=>{const f=markdown("<img src=x onerror=alert(1)>");return !f.querySelector("img")&&f.textContent.includes("<img")})()')
await checkPage()
console.log('Chrome', (await send('Browser.getVersion')).product, 'real items',data.items.length)
for(const dims of viewports){
 await measure(...dims,'live')
 if(dims[0]===1920)await snapshot('01-1920x1080-live-5col')
 if(dims[0]===390)await snapshot('07-390x844-live-1col')
}
await resize(1440,980)
await wait(150)
await at('document.querySelector(".results button").textContent==="全选结果"')
await at('document.querySelector(".hot button").textContent==="周报"&&document.querySelectorAll(".hot button").length<=6')
await at('[...document.querySelectorAll(".credit")].every(n=>!/[a-z0-9._%+-]+@[a-z0-9.-]+\\.[a-z]{2,}/i.test(n.textContent))')
await at('[...board.options].slice(1).map(o=>o.value).join()===Array.from(new Set(items.flatMap(x=>x.platform).filter(p=>p&&p!=="未限定"))).join()')
await change('.sort','updated')
await expectOrder([...data.items].sort((a,b)=>(b.updated||'').localeCompare(a.updated||'')))
await change('.sort','')
await expectOrder(data.items)

await send('Browser.grantPermissions',{permissions:['clipboardReadWrite','clipboardSanitizedWrite'],origin:url.origin})
for(const [i,x] of data.items.entries()){
 const card='document.querySelectorAll(".card")['+i+']'
 const info=await evaluate(card+'.querySelector(".credit").textContent')
 assert(info.includes(x.updated||'暂无记录'))
 for(const a of x.authors){
  assert(info.includes(a.name))
  if(a.handle)assert((await evaluate(card+'.querySelector(".credit").querySelector("a").rel'))==='noopener noreferrer')
 }
}
for(const a of data.items.flatMap(x=>[...x.authors,...x.contributors,...x.maintainers])){
 for(const term of [a.name,...(a.handle?['@'+a.handle]:[])]){
  await type(term.slice(0,6).toUpperCase())
  await at('visible.length>0&&visible.every(x=>[...x.authors,...x.contributors,...x.maintainers].some(a=>[a.name,"@"+a.handle].join(" ").toLowerCase().includes(search.value.toLowerCase()))||JSON.stringify(x).toLowerCase().includes(search.value.toLowerCase()))')
 }
}
await type('')
await type('no-skill-matches-888')
await at('!!document.querySelector(".empty")')
await click('.empty button')
await cards()
for(const q of ['周报','model zoo','skills/core/dev-rdk','设备排障','核心技能','dev-progress-tracker']){
 await type(q);await at('!!document.querySelector(".card")')
}
await type('')
await click('.hot button')
await at('search.value==="周报"&&visible.length>0')
await type('')
await click('.headrow input')
await type('no-skill-matches-888')
await at('!bar.hidden&&chosen.size===1')
await click('.empty button')
await click('.views .tab:nth-child(2)')
await at('document.querySelectorAll(".flow").length===new Set(catalog.items.map(x=>x.flow)).size')
await click('.views .tab')
await click('.filters .choice:nth-child(2)')
await at('visible.length===baseCount&&visible.every(x=>x.baseline)')
await click('.filters .choice:nth-child(3)')
await at('visible.length>0&&visible.every(x=>x.flow===state.type)')
await click('.filters .choice')
await click('.batch .reset')
await evaluate('document.querySelector(".top .outline").focus()')
await click('.top .outline')
await at('modal.open&&["Pull Request","作者","owner","邮箱"].every(term=>modal.textContent.includes(term))')
await key('Escape')
await at('!modal.open&&document.activeElement===document.querySelector(".top .outline")')
await click('.card .name')
await at('modal.open&&modal.querySelector(".raw pre").textContent===visible[0].text')
await key('Escape')
await click('.card:nth-child('+(second+1)+') .actions .textlink')
await at('modal.open&&modal.querySelector(".raw pre").textContent===items['+second+'].text')
const drawer=await evaluate('modal.querySelector(".credit").textContent')
const detail=data.items[second]
assert(drawer.includes('作者')&&drawer.includes(detail.authors[0].name))
assert.equal(drawer.includes('维护方'),detail.maintainers.length>0)
assert.equal(drawer.includes('其他贡献者'),detail.contributors.length>0)
for(const {name,handle} of [...detail.authors,...detail.contributors,...detail.maintainers]){
 assert(drawer.includes(name))
 if(handle)assert(!drawer.includes(name+'@'+name))
}
await at('[...modal.querySelectorAll(".credit a")].every(a=>a.href==="https://github.com/"+a.textContent.slice(1)&&a.rel==="noopener noreferrer")')
await click('dialog .validate')
await at('modal.querySelector(".verify output").textContent.includes("已复制")')
const phrase=await evaluate('navigator.clipboard.readText()')
assert(phrase.includes(data.items[second].sha)&&phrase.includes('只读')&&phrase.includes(data.items[second].name))
console.log('PASS credit, author and handle filtering, exact SHA prompt copied')
await click('.guide summary')
await at('!!modal.querySelector(".guide[open] .markdown")')
await key('Escape')
for(let i=0;i<data.items.length;i++){
 const x=data.items[i]
 const expected=x.source==='release'?'https://github.com/DevSucceed/rdk-skills/releases/download/skills-downloads/'+x.name+'--'+x.sha.slice(0,8)+'.SKILL.md':'https://raw.githubusercontent.com/DevSucceed/rdk-skills/'+data.rev+'/'+x.file
 assert.equal(await evaluate('document.querySelectorAll(".actions a")['+i+'].href'),expected)
}
await at('[...document.links].every(a=>a.target==="_blank"&&a.rel.includes("noreferrer")&&a.rel.includes("noopener"))')
await at('document.querySelector(".repolink").href===repo')
await click('.results button')
await at('chosen.size===catalog.items.length')
await click('.batch .primary')
await at('modal.open&&modal.querySelectorAll(".names .pill").length===catalog.items.length')
await send('Browser.grantPermissions',{permissions:['clipboardReadWrite','clipboardSanitizedWrite'],origin:url.origin})
const tools=['Codex','Claude Code','Antigravity','Cursor','DeepSeek Harness']
const dirs=['.agents/skills','.claude/skills','.gemini/config/skills','.cursor/skills','.dsh/skills']
async function checkTool(i,list,kind,mode="first"){
 const text=await evaluate('modal.querySelector("textarea").value')
 const expected=[data.rev,dirs[i].split('/'),list.map(x=>[x.name,x.file,x.sha,x.source]),mode]
 assert(text.includes('= '+JSON.stringify(expected)),kind+' payload')
 assert((await evaluate('modal.querySelector(".where").textContent')).includes('~/'+dirs[i]+'/<技能名>/SKILL.md'))
 for(const selector of ['dialog .picks [aria-pressed=true]','.toolrow [aria-pressed=true]','.batch .primary']){
  assert((await evaluate('document.querySelector('+JSON.stringify(selector)+').textContent')).endsWith(tools[i]))
 }
 await at('chosen.size===catalog.items.length')
 assert(text.includes('allowed = '+JSON.stringify([dirs[i].split('/'),list.map(x=>[x.name,x.file])])))
 assert.equal(await evaluate('modal.querySelector(".mode[aria-pressed=true]").textContent.includes("安全升级")'),mode==="upgrade")
 const copied=await evaluate('modal.querySelector(".feedback").textContent.includes("已复制")')
 if(copied)assert.equal(await evaluate('navigator.clipboard.readText()'),text)
 else await at('modal.querySelector("textarea").selectionEnd===modal.querySelector("textarea").value.length')
 console.log(tools[i],kind,mode,dirs[i],copied?'clipboard exact':'manual selection')
}
for(let i=0;i<5;i++){
 await click('dialog .picks button:nth-child('+(i+1)+')')
 await click('dialog .primary')
 await wait(180)
 await checkTool(i,data.items,'batch')
 await click('dialog .mode:last-child')
 await click('dialog .primary')
 await checkTool(i,data.items,'batch','upgrade')
 if(i<4)await click('dialog .mode:first-child')
}
await at('modal.getBoundingClientRect().bottom<bar.getBoundingClientRect().top')
await click('.timers summary')
await at('[...modal.querySelectorAll(".timers input")].every(n=>!n.checked)&&!modal.querySelector(".timers textarea").value')
await click('.timers input')
for(let i=1;i<=2;i++){
 await click('.systems button:nth-child('+i+')')
 await click('.timers .copybox button')
 const cmd=await evaluate('navigator.clipboard.readText()')
 assert(cmd.includes(i===1?'darwin':'linux')&&cmd.includes(data.items[0].name)&&!cmd.includes(data.items[1].name))
 await click('.timers .copybox:last-child button')
 const off=await evaluate('navigator.clipboard.readText()')
 assert(off.startsWith('python3 -I -c ')&&!off.includes('\n')&&off.includes('dsh'))
}
await click('dialog .picks button')
await at('!modal.querySelector(".timers input").checked&&!modal.querySelector(".timers textarea").value')
console.log('PASS scoped opt-in, both schedulers and single-line removal copied, reset on tool change')
await key('Escape')
for(let i=0;i<5;i++){
 await click('.toolrow .choice:nth-child('+(i+1)+')')
 assert((await evaluate('bar.querySelector(".primary").textContent')).endsWith(tools[i]))
 await click('.card:nth-child('+(first+1)+') .actions .primary')
 await wait(180)
 await checkTool(i,[data.items[first]],'single')
 await click('dialog .mode:last-child')
 await click('dialog .primary')
 await checkTool(i,[data.items[first]],'single','upgrade')
 await key('Escape')
}
await evaluate('Object.defineProperty(navigator,"clipboard",{value:undefined,configurable:true})')
await click('.card .name')
await click('dialog .validate')
await at('!modal.querySelector(".verify textarea").hidden&&modal.querySelector(".verify textarea").selectionEnd===modal.querySelector(".verify textarea").value.length')
await key('Escape')
await click('.actions .primary')
await wait(250)
await at('modal.querySelector(".feedback").textContent.includes("手动")&&modal.querySelector("textarea").selectionEnd===modal.querySelector("textarea").value.length')
console.log('PASS simulated clipboard unavailable, text selected')
await key('Escape')
await click('.batch .reset')
await click('.toolrow .choice')
await evaluate('document.activeElement.blur()')
for(const width of [390,320]){
 await resize(width,width===390?960:760,true)
 await evaluate('window.scrollTo(0,0)')
 await wait(220)
 async function bounds(kind){
  const [page,...inside]=await evaluate('['+rootWidths+',...Array.from(document.querySelectorAll("dialog[open],dialog[open] .scroll,.card,.toolbar,.actions,.batch:not([hidden])"),n=>n.scrollWidth-n.clientWidth)]')
  console.log(kind,'root widths, internal overflow',JSON.stringify(page),inside.join(','))
  assert.equal(page.innerWidth,width)
  assert(pageFits(page),JSON.stringify(page))
  assert(inside.every(n=>n<=0))
 }
 await bounds('catalog')
 await click('.actions .textlink')
 await bounds('drawer')
 await click('dialog .close')
 await click('.results button')
 await bounds('selected')
 await click('.batch .primary')
 await click('dialog .choice:last-child')
 await bounds('install')
 await click('.mode:last-child')
 await click('.timers summary')
 await click('.timers input')
 await bounds('upgrade + timers')
 await key('Escape')
 await click('.batch .reset')
}
// Exercise a synthetic alias and contributor only after the final screenshot.
await evaluate('items.push({...items[0],authors:[{name:"阿松",handle:"pine-38"}],contributors:[{name:"小夏",handle:"summer-07"}]})')
for(const q of ['阿松','@PINE-38','小夏','@SUMMER-07']){
 await type(q)
 await at('visible.length===1&&visible[0]===items.at(-1)')
}
await click('.card .name')
await at('modal.querySelector(".credit").textContent.includes("其他贡献者小夏@summer-07")')
await at('[...modal.querySelectorAll(".credit a")].every(a=>a.href==="https://github.com/"+a.textContent.slice(1)&&a.rel==="noopener noreferrer")')
await key('Escape')
await evaluate('items.pop()')
await type('')
await cards()
console.log('PASS isolated contributor and author alias search, safe profile links, unmodified screenshots')
console.log('PASS catalog, empty, search, classification, workflow, selection, full source, focus, Escape, contribution, download targets, batch, 320/390px')
console.log('HTTP(S) requests',network.length,'unexpected',network.filter(u=>u!==site.split('#')[0]).length,'console errors',errors)
assert.equal(errors,0)
assert.equal(network.filter(u=>u!==site.split('#')[0]).length,0)

// The original gates above cover only the unmodified production-format snapshot.
const dense=densePreview(fixture,data.rev)
assert.equal(dense.items.length,24)
const denseURL=origin+'/dense/#catalog'
const allowed=[site.split('#')[0],denseURL.split('#')[0]]
await resize(1440,900)
await navigate(denseURL)
assert.deepEqual(await evaluate('items.map(x=>x.name)'),dense.items.map(x=>x.name))
await at('document.querySelectorAll(".hot button").length===6&&document.querySelectorAll(".hot button")[1].textContent==="示例"')
await at('[...filter.querySelectorAll(".number")].map(n=>n.textContent).join()==="24,2,6,6,6,6"')
await at('board.options.length===3&&cat.options.length===3&&sort.options.length===4')
await at('[...grid.querySelectorAll(".names")].every(n=>n.children.length===4&&n.lastChild.textContent==="+2")')
await click('.names .extra')
await at('modal.open&&modal.querySelector(".names").children.length===5&&modal.textContent.includes("Release · "+items[0].sha.slice(0,8))')
await key('Escape')
const screenshots={
 1920:'02-1920x1080-dense24-5col',1440:'03-1440x900-dense24-4col',
 1024:'05-1024x900-dense24-3col',768:'06-768x1024-dense24-2col'
}
for(const dims of viewports){
 const [width]=dims
 await measure(...dims,'dense24')
 if(screenshots[width])await snapshot(screenshots[width])
 const initial=await firstRect()
 await click('.headrow input')
 assert.equal(await firstRect(),initial,'selecting a card changed its bounds')
 await at('chosen.size===1&&bar.getBoundingClientRect().bottom===innerHeight')
 await evaluate('window.scrollTo(0,document.documentElement.scrollHeight)')
 await at('grid.lastChild.getBoundingClientRect().bottom<=bar.getBoundingClientRect().top')
 await at('(()=>{const b=grid.lastChild.querySelector(".actions .primary"),r=b.getBoundingClientRect();return b.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2))})()')
 await evaluate('window.scrollTo(0,0)')
 await click('.batch .reset')
 assert.equal(await firstRect(),initial,'clearing selection changed card bounds')
 await evaluate('window.scrollTo(0,500)')
 await at('toolbar.getBoundingClientRect().top===0&&toolbar.getBoundingClientRect().height<innerHeight*.12')
 await key('/','Slash')
 await at('document.activeElement===search&&search.getBoundingClientRect().top>=0')
 await evaluate('search.blur();window.scrollTo(0,0)')
 await click('.views .tab:nth-child(2)')
 await at('grid.querySelectorAll(".flow").length===4&&[...grid.children].every(s=>s.clientWidth===grid.clientWidth&&s.querySelector(".number").textContent==="6"&&s.querySelectorAll(".flow-grid .card").length===6&&getComputedStyle(s.querySelector(".flow-grid")).gridTemplateColumns.split(" ").length===getComputedStyle(grid).gridTemplateColumns.split(" ").length)')
 await click('.views .tab')
 if(width<=900)await click('.more')
 await at('!!sort.offsetWidth')
 await checkPage()
 await evaluate('window.gridCard=grid.firstChild')
 await click('.density button:last-child')
 await at('grid.firstChild===window.gridCard&&grid.classList.contains("list-mode")&&getComputedStyle(grid).gridTemplateColumns.split(" ").length===1')
 await checkPage()
 await at('[...grid.querySelectorAll(".card,.actions,.headrow,.meta")].every(n=>n.scrollWidth<=n.clientWidth)')
 await at(width<768?'grid.firstChild.offsetHeight>=200':'[...grid.children].every(n=>n.offsetHeight>=52&&n.offsetHeight<=64)')
 if(width===1440){
  await evaluate('window.scrollTo(0,grid.offsetTop-toolbar.offsetHeight-6)')
  await wait(200)
  const list=await evaluate('({row:grid.firstChild.offsetHeight,sticky:toolbar.getBoundingClientRect().top,complete:[...grid.children].filter(n=>n.getBoundingClientRect().top>=toolbar.offsetHeight&&n.getBoundingClientRect().bottom<=innerHeight).length})')
  console.log('sticky-list',JSON.stringify(list))
  assert.equal(list.sticky,0);assert(list.complete>=12&&list.complete<=16)
  await snapshot('04-1440x900-dense24-list')
 }
 await evaluate('window.scrollTo(0,0)')
 await click('.headrow input')
 await click('.toolrow summary')
 await at('toolMenu.open')
 await checkPage()
 await click('.toolrow .choice:last-child')
 await at('bar.querySelector(".primary").textContent.endsWith("DeepSeek Harness")')
 await click('.batch .primary')
 await at('modal.open&&modal.getBoundingClientRect().bottom<bar.getBoundingClientRect().top&&modal.querySelector(".where").textContent.includes(".dsh/skills")')
 await key('Escape')
 await click('.card .name')
 await at('modal.open&&modal.querySelector(".raw pre").textContent===items[0].text')
 await key('Escape')
 await click('.reset-filters')
 await at('!grid.classList.contains("list-mode")&&grid.querySelector("input").checked&&chosen.size===1')
 await click('.batch .reset')
 await click('.toolrow summary');await click('.toolrow .choice')
}
console.log('PASS 7 responsive grids and flows, no selection shift, last action unobscured, sticky / shortcut, single-row actions, density, mobile fallback and batch dialogs')
await resize(1440,900)
await wait(150)
const byName=(a,b)=>a.name.localeCompare(b.name,'en')
await change('.sort','downloads')
await expectOrder([...dense.items].sort((a,b)=>b.downloads-a.downloads||byName(a,b)))
await change('.sort','name')
await expectOrder([...dense.items].sort(byName))
await change('.sort','')
await expectOrder(dense.items)
await at('items.every(x=>!x.updated)')
await evaluate('items[1].updated="2026-04-23";items[3].updated="2026-04-25"')
await change('.sort','updated')
await at('visible[0]===items[3]&&visible[1]===items[1]&&visible.slice(2).every(x=>!x.updated)')
await click('.reset-filters')
await click('.filters .choice:nth-child(3)')
await change('.cat','domain')
await at('visible.length===4&&visible.every(x=>x.category==="domain"&&x.flow==="研发排障")')
await change('.board','RDK-X5')
await at('visible.length===2&&visible.every(x=>x.platform.includes("RDK-X5"))')
await type('CAMERA')
await at('visible.length===2&&filter.querySelector(".number").textContent==="2"')
await click('.card .names button')
await at('search.value==="CAMERA 分析"&&visible.length===1&&visible[0]===items[4]&&result.textContent==="找到 1 / 24 项能力"')
const single=await evaluate('grid.firstChild.getBoundingClientRect().width')
assert(single>=300&&single<500)
await change('.sort','downloads')
await click('.density button:last-child')
await click('.views .tab:last-child')
const restored=await evaluate('location.href')
assert.deepEqual(Object.fromEntries(new URL(restored).searchParams),{q:'CAMERA 分析',flow:'研发排障',cat:'domain',board:'RDK-X5',sort:'downloads',view:'flow-list'})
assert.equal(new URL(restored).hash,'#catalog')
allowed.push(restored.split('#')[0])
await evaluate('window.beforeReload=true')
await send('Page.reload',{ignoreCache:true})
for(let i=0;i<80;i++){
 await wait(100)
 if(await evaluate('!window.beforeReload&&document.readyState==="complete"&&typeof visible!=="undefined"'))break
}
await at('!window.beforeReload')
await at('visible.length===1&&visible[0]===items[4]&&search.value==="CAMERA 分析"&&cat.value==="domain"&&board.value==="RDK-X5"&&sort.value==="downloads"&&grid.matches(".list-mode")&&!!grid.querySelector(".flow .card")&&state.type==="研发排障"')
await click('.views .tab')
await click('.reset-filters')
await cards()
await at('location.search===""&&location.hash==="#catalog"&&resetButton.hidden&&!grid.classList.contains("list-mode")&&[search,cat,board,sort].every(n=>!n.value)')
await type('no-match')
await at('visible.length===0&&[...filter.querySelectorAll(".number")].every(n=>n.textContent==="0")')
await click('.empty button')
await expectOrder(dense.items)
console.log('PASS dynamic counts, tags AND query/flow/type/board, single width',single,'four sorts including ties and missing dates, reload and reset')
console.log('HTTP(S) navigations',network.length,'unexpected',network.filter(u=>!allowed.includes(u)).length,'console errors',errors)
assert.equal(errors,0)
assert.deepEqual(network,allowed)
}finally{
 server.close()
 let close=new Promise(r=>proc.once('exit',r))
 await send('Browser.close').catch(()=>proc.kill())
 await close;await wait(500)
 rmSync(profile,{recursive:true,force:true,maxRetries:5,retryDelay:200})
}
}

if(process.argv[1]&&existsSync(process.argv[1])&&realpathSync(process.argv[1])===fileURLToPath(import.meta.url))await runBrowser()
