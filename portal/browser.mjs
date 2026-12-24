import {spawn} from 'node:child_process'
import {mkdtempSync,writeFileSync,readFileSync,rmSync} from 'node:fs'
import {tmpdir} from 'node:os'
import assert from 'node:assert/strict'
const out=process.argv[3],site=process.argv[2],profile=mkdtempSync(tmpdir()+'/test-')
const proc=spawn(process.platform==='darwin'?'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome':'google-chrome',['--headless=new','--remote-debugging-pipe','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1','--disable-sync','--disable-extensions','--disable-background-networking','--no-first-run','--use-mock-keychain','--no-default-browser-check','--disable-component-update','--user-data-dir='+profile,'about:blank'],{stdio:['ignore','ignore','ignore','pipe','pipe']})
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
const evaluate=async expression=>(await send('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true})).result.value
const resize=(width,height,mobile=false)=>send('Emulation.setDeviceMetricsOverride',{width,height,deviceScaleFactor:out?2:1,mobile})
const shot=async file=>writeFileSync(file,Buffer.from((await send('Page.captureScreenshot',{format:'png'})).data,'base64'))
try{
 let {targetId}=await send('Target.createTarget',{url:'about:blank'})
 sid=(await send('Target.attachToTarget',{targetId,flatten:true})).sessionId
 for(let m of ['Network','Page','Runtime','Log'])await send(m+'.enable')
 await resize(1440,980)
 const n=await send('Page.navigate',{url:site})
 if(n.errorText)throw Error(n.errorText)
 for(let i=0;i<80;i++){
  if(await evaluate('document.readyState==="complete"'))break
  await wait(150)
 }
 await wait(500)

const at=async expr=>assert.equal(await evaluate(expr),true,'browser expectation '+expr.substring(0,80))
const click=async selector=>{await evaluate('document.querySelector('+JSON.stringify(selector)+').click()');await wait(100)}
const key=async (key,code=key)=>{for(const type of ['keyDown','keyUp'])await send('Input.dispatchKeyEvent',{type,key,code,windowsVirtualKeyCode:27});await wait(120)}
const type=async q=>{await evaluate('search.value='+JSON.stringify(q)+';search.dispatchEvent(new Event("input"))')}
const snapshot=async n=>{if(out)await shot(out+'/'+n+'.png')}
const url=new URL(site)
const data=JSON.parse(readFileSync('dist/catalog.json'))
const first=data.items.findIndex(x=>x.name==='dev-progress-tracker'),second=data.items.findIndex(x=>x.name==='dev-rdk-router')
const cards=()=>at('document.querySelectorAll(".card").length===catalog.items.length')
await at('location.hash==="#catalog"&&typeof catalog==="object"')
assert((await evaluate('JSON.stringify(catalog)'))===JSON.stringify(data),'catalog mismatch')
await cards()
await at('document.querySelector(".stat:last-child b").textContent===String(catalog.totalDownloads)&&items.every((x,i)=>document.querySelectorAll(".trail")[i].textContent.includes(x.downloads+" 次下载"))')
await at('(()=>{const f=markdown("<img src=x onerror=alert(1)>");return !f.querySelector("img")&&f.textContent.includes("<img")})()')
await at('document.documentElement.scrollWidth<=innerWidth')
await snapshot('01-desktop')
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
await snapshot('02-detail')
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
await snapshot('03-install')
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
  const dims=await evaluate('[innerWidth,document.documentElement.scrollWidth,...Array.from(document.querySelectorAll("dialog[open],dialog[open] .scroll,.card,.toolbar,.actions,.batch:not([hidden])"),n=>n.scrollWidth-n.clientWidth)]')
  console.log(kind,'viewport, page, internal overflow',dims.join(','))
  assert.equal(dims[0],width)
  assert.equal(dims[1],width)
  assert(dims.slice(2).every(n=>n<=0))
 }
 await bounds('catalog')
 if(width===390)await snapshot('04-mobile')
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
}finally{
 let close=new Promise(r=>proc.once('exit',r))
 await send('Browser.close').catch(()=>proc.kill())
 await close;await wait(500)
 rmSync(profile,{recursive:true,force:true,maxRetries:5,retryDelay:200})
}
