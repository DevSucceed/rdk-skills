import test from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import os from 'node:os'
import {execFileSync} from 'node:child_process'
import {fileURLToPath} from 'node:url'
import {createHash} from 'node:crypto'
import {collect,build,check} from './build.mjs'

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
