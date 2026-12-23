import {spawn} from 'node:child_process'
import {existsSync,mkdtempSync,writeFileSync,readFileSync,rmSync} from 'node:fs'
import {tmpdir} from 'node:os'
import assert from 'node:assert/strict'
const out=process.argv[3],site=process.argv[2],profile=mkdtempSync(tmpdir()+'/test-')
const proc=spawn(process.platform==='darwin'?'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome':'google-chrome',['--headless=new','--remote-debugging-pipe','--disable-sync','--disable-extensions','--disable-background-networking','--no-first-run','--use-mock-keychain','--no-default-browser-check','--disable-component-update','--user-data-dir='+profile,'about:blank'],{stdio:['ignore','ignore','ignore','pipe','pipe']})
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
const resize=(width,height,mobile=false)=>send('Emulation.setDeviceMetricsOverride',{width,height,deviceScaleFactor:1,mobile})
const shot=async file=>writeFileSync(file,Buffer.from((await send('Page.captureScreenshot',{format:'png'})).data,'base64'))
try{
 let {targetId}=await send('Target.createTarget',{url:'about:blank'})
 sid=(await send('Target.attachToTarget',{targetId,flatten:true})).sessionId
 for(let m of ['Network','Page','Runtime','Log'])await send(m+'.enable')
 await resize(1360,900)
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
await at('(()=>{const f=markdown("<img src=x onerror=alert(1)>");return !f.querySelector("img")&&f.textContent.includes("<img")})()')
await at('document.documentElement.scrollWidth<=innerWidth')
await snapshot('01-desktop')
await type('no-skill-matches-888')
await at('!!document.querySelector(".empty")')
await click('.empty button')
await cards()
for(const q of ['周报','model zoo','skills/core/dev-rdk','设备排障','核心技能','dev-progress-tracker']){
 await type(q);await at('!!document.querySelector(".card")')
}
await type('')
await click('.headrow input')
await type('no-skill-matches-888')
await at('!document.querySelector(".batch").hidden&&chosen.size===1')
await click('.reset')
await click('.toolbar .tab:nth-child(2)')
await at('document.querySelectorAll(".flow").length===new Set(catalog.items.map(x=>x.flow)).size')
await click('.toolbar .tab')
await click('.filters .row .choice:last-child')
await click('.filters .row:nth-child(2) .choice:last-child')
await click('.baseline')
await at('visible.every(x=>x.baseline&&x.platform.includes(state.platform)&&category(x)===state.type)')
await click('.reset')
await click('.batch .reset')
await evaluate('document.querySelector(".top .outline").focus()')
await click('.top .outline')
await at('modal.open&&modal.textContent.includes("Pull Request")')
await key('Escape')
await at('!modal.open&&document.activeElement===document.querySelector(".top .outline")')
await type('dev-rdk-router')
await click('.actions .textlink')
await at('modal.open&&modal.querySelector(".raw pre").textContent===visible[0].text')
await resize(1360,620);await wait(180);await snapshot('02-detail');await resize(1360,900)
await key('Escape')
await type('')
await send('Browser.setDownloadBehavior',{behavior:'allow',downloadPath:profile})
for(let i=0;i<data.items.length;i++){
 await evaluate('document.querySelectorAll(".actions .outline")['+i+'].click()')
 const file=profile+'/SKILL.md'
 for(let k=0;k<60&&!existsSync(file);k++)await wait(100)
 assert(readFileSync(file).equals(Buffer.from(data.items[i].text)),'download match')
 rmSync(file)
}
await click('.results button')
await at('chosen.size===catalog.items.length')
await click('.batch .primary')
await at('modal.open&&modal.querySelectorAll(".names .pill").length===catalog.items.length')
await send('Browser.grantPermissions',{permissions:['clipboardReadWrite','clipboardSanitizedWrite'],origin:url.origin})
for(let i=0;i<4;i++){
 await click('dialog .picks button:nth-child('+(i+1)+')')
 await click('dialog .primary')
 await wait(180)
 const copied=await evaluate('document.querySelector(".feedback").textContent.includes("已复制")')
 const script=await evaluate('document.querySelector("textarea").value')
 assert(script.includes(data.rev)&&data.items.every(x=>script.includes(x.sha)))
 if(copied)assert.equal(await evaluate('navigator.clipboard.readText()'),script)
 else await at('modal.querySelector("textarea").selectionEnd===modal.querySelector("textarea").value.length')
 if(out)writeFileSync(out+'/batch'+i+'.sh',script)
 console.log('tool',i,'copy',copied?'clipboard exact':'manual selection')
 if(i===1)await snapshot('03-install')
}
await key('Escape')
await evaluate('Object.defineProperty(navigator,"clipboard",{value:undefined,configurable:true})')
await click('.actions .primary')
await wait(250)
await at('modal.open&&modal.querySelector(".feedback").textContent.length>0')
if(out)writeFileSync(out+'/single.sh',await evaluate('modal.querySelector("textarea").value'))
await at('modal.querySelector(".feedback").textContent.includes("手动")&&modal.querySelector("textarea").selectionEnd===modal.querySelector("textarea").value.length')
console.log('PASS simulated clipboard unavailable, text selected')
await key('Escape')
await click('.batch .reset')
await evaluate('document.activeElement.blur()')
await resize(390,844,true)
await evaluate('window.scrollTo(0,0)')
await wait(220)
await at('document.documentElement.scrollWidth<=innerWidth')
await snapshot('04-mobile')
await click('.actions .textlink')
await at('modal.open&&modal.scrollWidth<=innerWidth&&modal.querySelector(".scroll").scrollHeight>0')
await click('dialog .close')
await resize(320,700,true)
await at('document.documentElement.scrollWidth<=innerWidth')
await click('.actions .primary')
await at('modal.scrollWidth<=innerWidth')
await key('Escape')
console.log('PASS catalog, empty, search, classification, workflow, selection, full source, focus, Escape, contribution, downloads, batch, 320/390px')
console.log('HTTP(S) requests',network.length,'unexpected',network.filter(u=>u!==site.split('#')[0]).length,'console errors',errors)
assert.equal(errors,0)
assert.equal(network.filter(u=>u!==site.split('#')[0]).length,0)
}finally{
 let close=new Promise(r=>proc.once('exit',r))
 await send('Browser.close').catch(()=>proc.kill())
 await close;await wait(500)
 rmSync(profile,{recursive:true,force:true,maxRetries:5,retryDelay:200})
}
