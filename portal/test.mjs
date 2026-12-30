import test from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import os from 'node:os'
import {execFileSync} from 'node:child_process'
import {fileURLToPath} from 'node:url'
import {createHash} from 'node:crypto'
import {collect,build,check} from './build.mjs'
import {pageFits} from './browser.mjs'

const root=fs.realpathSync(fileURLToPath(new URL('..',import.meta.url)))
const read=p=>fs.readFileSync(p,'utf8')
const rev='a'.repeat(40)
const sample=(name,desc='测试说明')=>'---\nname: '+name+'\ndescription: '+desc+'\nauthor: Ada\nalways_link: false\n---\n# 引导\n正文\n'
const tmp=()=>fs.mkdtempSync(path.join(os.tmpdir(),'样例 空格-'))
const hash=(v,format='hex')=>createHash('sha256').update(v).digest(format)
function add(dir,name,text=sample(name),category='demo'){
 const p=path.join(dir,'skills',category,name)
 fs.mkdirSync(p,{recursive:true})
 fs.writeFileSync(path.join(p,'SKILL.md'),text)
}
test('real catalog and content fidelity',()=>{
 const data=collect(root)
 const expected=fs.readdirSync(path.join(root,'skills'),{recursive:true}).filter(p=>!p.split(path.sep).includes('_template')&&p.endsWith('/SKILL.md'))
 assert.equal(data.length,expected.length)
 assert(data.every(x=>x.sha===hash(fs.readFileSync(path.join(root,x.file)))&&x.text===read(path.join(root,x.file))))
 assert.equal(data.filter(x=>x.baseline).length,data.filter(x=>/^always_link:\s*true\b/m.test(x.text)).length)
 assert(data.some(x=>x.name==='dev-progress-tracker')&&data.some(x=>x.name==='dev-rdk-router'))
})
test('new and updated Skill, nested path, folded text, list, CRLF, template skipped',t=>{
 const dir=tmp(),out=path.join(dir,'dist')
 t.after(()=>fs.rmSync(dir,{recursive:true}))
 add(dir,'a');add(dir,'bad','skip','_template')
 assert.equal(build(dir,rev,out).items.length,1)
 const source=sample('b','>\n  一行\n  二行\nplatforms:\n  - X5\n  - X3').replaceAll('\n','\r\n')
 add(dir,'b',source,'test/nested')
 const b=build(dir,rev,out).items.find(i=>i.name==='b')
 assert.equal(b.description,'一行 二行');assert.equal(b.text,source)
 assert.deepEqual(b.platform,['X5','X3'])
 add(dir,'a',sample('a','改动内容'))
 build(dir,rev,out)
 for(const f of ['index.html','catalog.json'])assert(read(path.join(out,f)).includes('改动内容'))
})
test('reject malformed, duplicate, unsafe, links and invalid version',t=>{
 const dir=tmp()
 t.after(()=>fs.rmSync(dir,{recursive:true}))
 for(const text of ['invalid',sample('not-match'),sample('a').replace('name:','name: a\nname:'),sample('a').replace('false','yes'),sample('a',''),sample('a','tbl'+'X'.repeat(13)),sample('a','test').replace('name: a','name: ../a')]){
  add(dir,'a',text);assert.throws(()=>collect(dir))
 }
 add(dir,'a');add(dir,'a',sample('a'),'another')
 assert.throws(()=>collect(dir),/重名/)
 fs.symlinkSync(dir,path.join(dir,'skills','0'))
 assert.throws(()=>collect(dir),/链接/)
 assert.throws(()=>build(dir,'../bad',dir),/版本/)
})
test('ordinary descriptions pass and sensitive examples never echo',()=>{
 for(const s of ['2026-02-12T03:04:05Z','@scope/component','\x60node --version\x60','a'.repeat(32),'https://example.org/文档（介绍），[v2](A,B)?x=1','模型输入 224x224 → [1,3,224,224]'])check(s)
 for(const s of ['gh'+'p_'+'a'.repeat(25),'password='+'X'.repeat(8),'cli'+'_'+'a'.repeat(15),'a'+'@example.org','13'+'8'.repeat(9),'19'+'2.168.1.2','/Us'+'ers/'+'demo/tmp','s'+'k-'+'a'.repeat(24),'https://example.org?access_'+'token=unsafe','-----BEGIN '+'PRIVATE KEY-----']){
  assert.throws(()=>check('2026-02-12 @scope '+s),e=>e.message.startsWith('拒绝构建')&&!e.message.includes(s))
 }
})
test('CSP exact bytes, escaped document and no dynamic HTML or remote assets',t=>{
 const dir=tmp(),out=path.join(dir,'dist')
 t.after(()=>fs.rmSync(dir,{recursive:true}))
 add(dir,'sample',sample('sample','</script><script>alert(0)</script>'))
 build(dir,rev,out)
 const html=read(path.join(out,'index.html'))
 assert.equal(html.match(/<\/script>/gi).length,1)
 assert(html.includes("connect-src 'none'"))
 assert(!/outerHTML|innerHTML|\beval\(|new Function\(|\son\w+\s*=|<script\s+src|<link[^>]+https?:|@import/.test(html))
 for(const tag of ['script','style']){
  const text=html.split('<'+tag+'>')[1].split('</'+tag+'>')[0]
  assert(html.includes(tag+"-src 'sha256-"+hash(text,'base64')+"'"))
 }
})
test('project URL path and symlink to checker and builder',t=>{
 const dir=tmp()
 t.after(()=>fs.rmSync(dir,{recursive:true}))
 const link=path.join(dir,'链接')
 fs.symlinkSync(root,link)
 for(const file of ['scripts/check-skills.mjs','portal/build.mjs']){
  execFileSync(process.execPath,[path.join(link,file)],{cwd:dir,env:{PATH:process.env.PATH,HOME:dir},stdio:'pipe'})
 }
 const copy=path.join(dir,'另一个 目录')
 fs.mkdirSync(path.join(copy,'scripts'),{recursive:true})
 fs.copyFileSync(path.join(root,'scripts/check-skills.mjs'),path.join(copy,'scripts/check-skills.mjs'))
 fs.copyFileSync(path.join(root,'scripts/authors.mjs'),path.join(copy,'scripts/authors.mjs'))
 add(copy,'dev-simple')
 execFileSync(process.execPath,[path.join(copy,'scripts/check-skills.mjs')],{cwd:copy,env:{PATH:process.env.PATH,HOME:dir},stdio:'pipe'})
})

test('v2.2 catalog keeps all facets and stable source order at 100+ entries',t=>{
 const dir=tmp(),out=path.join(dir,'dist')
 t.after(()=>fs.rmSync(dir,{recursive:true,force:true}))
 for(let i=0;i<101;i++){
  const name='dev-sample-'+String(i).padStart(3,'0')
  const fields=['说明','workflow: 场景'+(i%9),'triggers: [排障, Model Zoo, </script>, 标记'+i+']']
  if(i%2)fields.push('platforms: [RDK-X5, RDK-S100]')
  add(dir,name,sample(name,fields.join('\n')),i%2?'domain':'core')
 }
 const data=build(dir,rev,out)
 assert.equal(data.items.length,101)
 assert.equal(new Set(data.items.map(x=>x.flow)).size,9)
 assert.deepEqual(data.items[0].platform,['未限定'])
 assert.deepEqual(data.items.at(-1).platform,['RDK-X5','RDK-S100'])
 assert.deepEqual(data.items.at(-1).tags,['排障','Model Zoo','</script>','标记99'])
 assert.deepEqual(JSON.parse(read(path.join(out,'catalog.json'))),data)
 const html=read(path.join(out,'index.html'))
 assert.equal(html.match(/<\/script>/gi).length,1)
 const embedded=html.split('const catalog=')[1].split(', installer=')[0]
 assert.deepEqual(JSON.parse(embedded),data)
})
test('v2.2 real build contains only the catalog and a single exact-policy page',t=>{
 const dir=tmp()
 t.after(()=>fs.rmSync(dir,{recursive:true,force:true}))
 build(root,rev,dir)
 assert.deepEqual(fs.readdirSync(dir).sort(),['catalog.json','index.html'])
 const html=read(path.join(dir,'index.html'))
 const digest=tag=>hash(html.split('<'+tag+'>')[1].split('</'+tag+'>')[0],'base64')
 assert.equal(html.match(/http-equiv="Content-Security-Policy" content="([^"]+)"/)[1],
  "default-src 'none'; connect-src 'none'; base-uri 'none'; form-action 'none'; img-src data:; style-src 'sha256-"+digest('style')+"'; script-src 'sha256-"+digest('script')+"'")
 const app=read(path.join(root,'portal','app.js'))
 assert.doesNotMatch(app,/innerHTML|outerHTML|insertAdjacentHTML|\beval\s*\(|\bon\w+\s*=|\bfetch\s*\(|XMLHttpRequest|WebSocket|sendBeacon/)
})
test('v2.2 grid capacity matches the viewport contract and keeps empty tracks',()=>{
 const css=read(path.join(root,'portal','style.css')).replace(/\s+/g,'')
 assert(css.includes('.wrap{width:min(1580px,94%);margin-inline:auto}'))
 assert(css.includes('.grid,.flow-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,300px),1fr));gap:14px}'))
 assert.doesNotMatch(css,/auto-fit|100vw/)
 const capacity=w=>Math.max(1,Math.floor((Math.min(1580,.94*w)+14)/314))
 assert.deepEqual([1920,1440,1280,1024,768,390,320].map(capacity),[5,4,3,3,2,1,1])
})

for(const [label,scrollWidth,clientWidth,innerWidth,expected] of [
 ['no gutter',1920,1920,1920,true],
 ['classic scrollbar',1905,1905,1920,true],
 ['32px gutter limit',1888,1888,1920,true],
 ['33px gutter exceeds limit',1887,1887,1920,false],
 ['zero client width',0,0,1920,false],
 ['negative client width',-10,-10,1920,false],
 ['implausibly narrow page',500,500,1920,false],
 ['zero width within gutter limit',0,0,15,false],
 ['negative width within gutter limit',-10,-10,15,false],
 ['one pixel of real overflow behind a scrollbar',1906,1905,1920,false],
 ['client wider than viewport',1921,1921,1920,false],
 ['scroll width smaller than client width',1904,1905,1920,false]
]){
 test('root width: '+label,()=>{
  assert.equal(pageFits({scrollWidth,clientWidth,innerWidth}),expected)
 })
}
for(const field of ['scrollWidth','clientWidth','innerWidth']){
 for(const value of [Infinity,NaN]){
  test('root width: reject '+field+' = '+value,()=>{
   const page={scrollWidth:1905,clientWidth:1905,innerWidth:1920}
   page[field]=value
   assert.equal(pageFits(page),false)
  })
 }
}
