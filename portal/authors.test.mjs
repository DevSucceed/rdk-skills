import test from 'node:test'
import assert from 'node:assert/strict'
import {execFileSync,spawnSync} from 'node:child_process'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import {fileURLToPath} from 'node:url'
import {collect,build} from './build.mjs'
import {attribution} from '../scripts/authors.mjs'

function fixture(t){
 const root=fs.mkdtempSync(path.join(os.tmpdir(),'credit-'))
 t.after(()=>fs.rmSync(root,{recursive:true,force:true}))
 const folder=path.join(root,'skills/core/dev-test')
 fs.mkdirSync(folder,{recursive:true})
 fs.cpSync(fileURLToPath(new URL('../scripts',import.meta.url)),path.join(root,'scripts'),{recursive:true})
 fs.cpSync(fileURLToPath(new URL('.',import.meta.url)),path.join(root,'portal'),{recursive:true})
 const write=(fields,body='demo')=>fs.writeFileSync(path.join(folder,'SKILL.md'),'---\nname: dev-test\ndescription: demo\n'+fields+'\n---\n'+body)
 const read=()=>collect(root)[0]
 const env={PATH:process.env.PATH,HOME:root,GIT_CONFIG_NOSYSTEM:'1'}
 const check=()=>spawnSync(process.execPath,['scripts/check-skills.mjs'],{cwd:root,env,encoding:'utf8'})
 const cli=()=>spawnSync(process.execPath,['portal/build.mjs'],{cwd:root,env,encoding:'utf8'})
 const both=(ok,hidden='')=>{
  for(const r of [check(),cli()]){
   assert.equal(r.status===0,ok)
   if(hidden)assert(!(r.stderr+r.stdout).includes(hidden))
   if(!ok)assert.match(r.stderr,/拒绝构建|署名/)
  }
 }
 const git=(...args)=>execFileSync('git',args,{cwd:root,env,stdio:'pipe'})
 const commit=(name,date='2025-12-31T16:00:00Z')=>{
  env.GIT_COMMITTER_DATE=date
  git('add','skills')
  git('-c','user.name='+name,'-c','user.email=fixture.invalid','commit','-q','-m','test')
 }
 return {root,folder,write,read,check,git,commit,both}
}
test('priority, list formats, owner, no fabricated history',t=>{
 const {write,read,check}=fixture(t)
 write('author: ["林 @lin-1", Ada]\nauthors: Back\nowner:\n  - "@Team"\n  - Jo')
 const a=read()
 assert.deepEqual(a.authors,[{name:'林',handle:'lin-1'}])
 assert.deepEqual(a.contributors,[{name:'Ada'},{name:'Back'}])
 assert.deepEqual(a.maintainers,[{name:'Team',handle:'Team'},{name:'Jo'}])
 assert.equal(check().status,0)
 write('author: Ada\nauthors:\n  - A\n  - B\nowner: C')
 assert.deepEqual(read().contributors,[{name:'A'},{name:'B'}])
 write('owner: "@Team"');assert.throws(read,/author/)
 write('');assert.throws(read,/author/)
 write('author: Ada');assert.equal(read().updated,null);assert.deepEqual(read().maintainers,[])
})
test('unsafe fields including shadowed data, raw text, syntax and Unicode fail both gates without reflection',t=>{
 const {write,read,check}=fixture(t)
 const mail=['a','b.c'].join('@')
 for(const raw of [mail,mail.replace('@','＠'),'A\u200b', 'A\u202e','@bad.host','@a--b','@-a','@a-','@a_b','@'+'a'.repeat(40),'@a/xx','@a%20','<img>','x;pwd','$(id)','sEcReT','密码','api-key','13'+'8'.repeat(9),'[A,,B]']){
  write('author: Valid\nowner: '+raw)
  assert.throws(read,e=>!e.message.includes(raw))
  const r=check();assert.notEqual(r.status,0);assert(!r.stderr.includes(raw))
 }
 for(const raw of [mail,mail.replace('@','＠'),'13'+'9'.repeat(9),'@a.b','@abc--def','a＠b','sec'+'ret=demo']){
  write('author: Valid',raw)
  assert.throws(read);assert.notEqual(check().status,0)
 }
 for(const raw of ['author: a\nauthor: b','author: []','author: A\n  - B','Author: x','authors: X\nowner: >\n  A']){
  write(raw);assert.throws(read);assert.notEqual(check().status,0)
 }
})
test('directory history, Shanghai boundary, shared author, hidden unsafe history and shallow checkout',t=>{
 const {root,write,read,git,commit,check,folder}=fixture(t)
 git('init','-q')
 write('');commit('Ada','2025-12-31T15:59:59Z')
 assert.equal(read().updated,'2025-12-31');assert.equal(read().authors[0].name,'Ada')
 fs.writeFileSync(path.join(folder,'README.md'),'changed');commit('Local Worker')
 assert.equal(read().updated,'2026-01-01');assert.equal(read().authors[0].name,'Ada')
 write('author: Valid');commit('Secret')
 assert.throws(read);assert.notEqual(check().status,0)
 write('owner: Team');commit(['a','b.c'].join('@'))
 assert.throws(read);assert.notEqual(check().status,0)
 write('author: Alice');commit('Ada')
 assert.throws(read);assert.notEqual(check().status,0)
 git('clone','--quiet','--depth=1','file://'+root,'shallow')
 assert.throws(()=>collect(path.join(root,'shallow')))
})

test('explicit alias, initials and optional handle take priority, never infer an account',t=>{
 const {write,read,git,commit,both}=fixture(t)
 git('init','-q')
 write('owner: "@DevSucceed"');commit('Dr. Alice')
 assert.deepEqual(read().authors,[{name:'Dr. Alice'}])
 write('author: "小松 (@pine-38)"\nauthors: [Pine, "刘 @pine-38"]\nowner: "@DevSucceed"')
 const info=read()
 assert.deepEqual(info.authors,[{name:'小松',handle:'pine-38'}])
 assert.deepEqual(info.maintainers,[{name:'DevSucceed',handle:'DevSucceed'}])
 assert.deepEqual(info.contributors,[{name:'Pine'},{name:'Dr. Alice'}])
 both(true)
 write('author: Ada')
 assert.deepEqual(read().authors,[{name:'Ada'}])
})
test('owner and plural fields cannot rescue an absent or invalid primary',t=>{
 const {write,git,commit,both}=fixture(t)
 git('init','-q')
 write('owner: "@DevSucceed"');commit('Local Worker');both(false)
 write('authors: [Ada, Jo]\nowner: Morgan');both(false)
 write('author: Grace');commit('Grace')
 for(const value of ['','""','DevSucceed','@devsucceed','DeV SuCceed','Team','Robot[bot]','Local Worker',
  'DevSucceed Portal Contributor','github-actions','unknown','ci','小松 (@DevSucceed)','Team @valid',
  'Ada.Example','a..b','a.','https://example.org','Ada (@not.ok)','域名。示例']){
  write('author: '+value+'\nowner: Team');both(false)
 }
 for(const key of ['authors','author']){
  write(key+': [Ada, DevSucceed]'+(key==='author'?'':'\nauthor: Ada'));both(false)
 }
})
test('all historical inputs checked, including hidden and normalized values, with redacted diagnostics',t=>{
 const {write,git,commit,both}=fixture(t)
 git('init','-q')
 const mail=['a','b.c'].join('@')
 write('author: Ada');commit(mail)
 write('author: Grace');commit('Grace')
 both(false,mail)
})
test('each malformed field fails both CLI gates independently of earlier history',t=>{
 const {write,git,commit,both}=fixture(t)
 git('init','-q')
 write('author: Grace');commit('Grace');both(true)
 const mail=['a','b.c'].join('@')
 for(const v of [mail,mail.replace('@','＠'),'13'+'8'.repeat(9),'https://example.org','john.domain','sec'+'ret','@alice.test']){
  for(const key of ['author','authors','owner']){
   write((key==='author'?'':'author: Ava\n')+key+': '+v)
   both(false,v)
  }
 }
})
test('bot creation, human edits and duplicates use topology before any clocks',t=>{
 const {write,read,git,commit,both,root}=fixture(t)
 git('init','-q')
 for(const [i,actor] of ['Local Worker','DevSucceed Portal Contributor','task[bot]','GitHub-Actions','dependabot',
  'RENOVATE','CI','automation','BoT','ROOT','unknown','local   worker','ＤｅｖＳｕｃｃｅｅｄ','Portal Team'].entries()){
  write('owner: DevSucceed','revision '+i)
  commit(actor)
 }
 both(false)
 write('owner: DevSucceed','first person');commit('Nora','2026-05-01T00:00:00Z')
 write('owner: DevSucceed','second person');commit('Zhou','2025-01-01T00:00:00Z')
 write('owner: DevSucceed','returned');commit('zhou','2025-02-01T00:00:00Z')
 both(true)
 const info=read()
 assert.deepEqual(info.authors,[{name:'Nora'}])
 assert.deepEqual(info.contributors,[{name:'Zhou'}])
 const built=JSON.parse(fs.readFileSync(path.join(root,'dist/catalog.json'))).items[0]
 assert.deepEqual(built.authors,info.authors)
 assert.deepEqual(built.contributors,info.contributors)
 assert(!JSON.stringify(built).includes('Local Worker'))
})
test('two renames trace creation, even if timestamps run backwards',t=>{
 const {write,read,git,commit,both}=fixture(t)
 git('init','-q')
 write('owner: Team');commit('Ari','2026-03-03T00:00:00Z')
 git('mv','skills/core/dev-test','skills/core/dev-other');commit('Bri','2026-02-02T00:00:00Z')
 git('mv','skills/core/dev-other','skills/core/dev-test');commit('Cara','2026-01-01T00:00:00Z')
 assert.deepEqual(read().authors,[{name:'Ari'}])
 assert.deepEqual(read().contributors,[{name:'Bri'},{name:'Cara'}])
 both(true)
})
function mergeFixture(t,actor){
 const f=fixture(t),{root,write,git,commit}=f
 git('init','-q','-b','main')
 git('-c','user.name=bot','-c','user.email=fixture.invalid','commit','-q','--allow-empty','-m','base')
 git('switch','-q','-c','feature')
 write('owner: "@DevSucceed"');commit('bot')
 const merge=(person,branch)=>{
  git('switch','-q','main')
  git('-c','user.name='+person,'-c','user.email=fixture.invalid','merge','-q','--no-ff','-m','merge',branch)
 }
 merge(actor,'feature')
 git('switch','-q','-c','other')
 fs.writeFileSync(path.join(root,'skills/other.md'),'separate path')
 commit('Pat')
 merge('Unrelated','other')
 return f
}
test('an actual first-parent import supplies the human merge fallback',t=>{
 const {read,both,write,commit}=mergeFixture(t,'Morgan')
 assert.deepEqual(read().authors,[{name:'Morgan'}])
 assert.deepEqual(read().contributors,[])
 both(true)
 write('owner: Team','later');commit('Quinn')
 assert.deepEqual(read().authors,[{name:'Quinn'}])
 assert.deepEqual(read().contributors,[{name:'Morgan'}])
})
test('unrelated human merge does not authorize a bot-only file',t=>{
 const {both,read}=mergeFixture(t,'bot')
 assert.throws(read,/author/)
 both(false)
})
test('stdin import works and offline build never invents dates',t=>{
 const {root,write}=fixture(t)
 write('author: Dr. Alice')
 const r=spawnSync(process.execPath,['-'],{cwd:root,input:"import {collect} from './portal/build.mjs';console.log(collect(process.cwd()).length)",encoding:'utf8'})
 assert.equal(r.status,0)
 assert.equal(r.stdout.trim(),'1')
 const out=build(root,'a'.repeat(40),path.join(root,'dist'))
 assert.equal(out.items[0].updated,null)
})
test('directory change with unsafe identity cannot be hidden behind a valid creator',t=>{
 const {write,git,commit,both,folder}=fixture(t)
 git('init','-q')
 write('author: Isobel');commit('Lea');both(true)
 fs.writeFileSync(path.join(folder,'extra.md'),'other')
 const mail=['a','b.c'].join('＠')
 commit(mail);both(false,mail)
})
test('untrusted identity before rename fails privately after safe rename and explicit override',t=>{
 const {root,folder,write,git,commit,both}=fixture(t)
 git('init','-q')
 write('author: Isobel')
 const mail=['a','b.c'].join('@')
 fs.renameSync(path.join(folder,'SKILL.md'),path.join(root,'skills/legacy.md'))
 commit(mail)
 fs.renameSync(path.join(root,'skills/legacy.md'),path.join(folder,'SKILL.md'))
 commit('Marin')
 both(false,mail)
})
test('deleted and recreated file starts a new authorship line',t=>{
 const {folder,write,git,commit,read,both}=fixture(t)
 git('init','-q')
 write('owner: Team','first');commit('Former')
 fs.unlinkSync(path.join(folder,'SKILL.md'));commit('Pat')
 write('owner: Team','replacement');commit('New Person')
 assert.deepEqual(read().authors,[{name:'New Person'}])
 assert.deepEqual(read().contributors,[])
 both(true)
})

function shallowFixture(t){
 const {root,write,git,commit,check}=fixture(t)
 git('init','-q')
 write('author: Ada')
 git('add','scripts')
 commit('Ada')
 write('author: Ada','updated');commit('Ada')
 assert.equal(check().status,0)
 git('clone','--quiet','--depth=1','file://'+root,'shallow')
 assert.equal(git('-C','shallow','rev-parse','--is-shallow-repository').toString().trim(),'true')
 return path.join(root,'shallow')
}
test('attribution rejects a shallow clone with recovery instructions even with an explicit author',t=>{
 const root=shallowFixture(t)
 const folder=path.join(root,'skills/core/dev-test')
 const text=fs.readFileSync(path.join(folder,'SKILL.md'),'utf8')
 assert.throws(()=>attribution(root,folder,text),/拒绝构建.*git fetch --unshallow/)
})
test('check-skills preserves the shallow clone recovery instructions',t=>{
 const cwd=shallowFixture(t)
 const result=spawnSync(process.execPath,['scripts/check-skills.mjs'],{cwd,encoding:'utf8'})
 assert.equal(result.status,1)
 assert.match(result.stderr,/拒绝构建.*git fetch --unshallow/)
 assert.doesNotMatch(result.stderr,/真实个人 author/)
})

test('real shallow clone reports missing history before resource lookup',async t=>{
 const root=fs.mkdtempSync(path.join(os.tmpdir(),'shallow-catalog-'))
 t.after(()=>fs.rmSync(root,{recursive:true,force:true}))
 const git=(...args)=>execFileSync('git',args,{cwd:root,encoding:'utf8',stdio:'pipe'})
 git('clone','--quiet','--depth=1','--no-tags',new URL('..',import.meta.url).href,'.')
 assert.equal(git('rev-parse','--is-shallow-repository').trim(),'true')
 // Exercise the working tree validators even when the patch is not committed yet.
 for(const file of ['scripts/authors.mjs','scripts/check-skills.mjs','portal/build.mjs']){
  fs.copyFileSync(new URL('../'+file,import.meta.url),path.join(root,file))
 }
 const skills=path.join(root,'skills')
 const files=fs.readdirSync(skills,{recursive:true}).filter(file=>
  path.basename(file)==='SKILL.md'&&!file.split(path.sep).includes('_template'))
 assert(files.includes(path.join('core','dev-progress-tracker','SKILL.md')))
 const message='拒绝构建 · 浅克隆缺少完整历史，请执行 git fetch --unshallow 后重试'
 const run=file=>spawnSync(process.execPath,[file],{cwd:root,encoding:'utf8'})
 await t.test('attribution gives the exact error code and message for every skill',()=>{
  for(const file of files){
   const full=path.join(skills,file)
   const text=fs.readFileSync(full,'utf8')
   assert.throws(()=>attribution(root,path.dirname(full),text),{code:'ERR_SHALLOW_REPOSITORY',message})
  }
 })
 await t.test('check-skills reports only recovery guidance once per skill',()=>{
  const result=run('scripts/check-skills.mjs')
  assert.equal(result.status,1)
  assert.doesNotMatch(result.stderr,/真实个人 author/)
  assert.equal(result.stderr,'FAIL:\n'+(' - '+message+'\n').repeat(files.length))
 })
 await t.test('portal build fails with the exact guidance and writes no output',()=>{
  const result=run('portal/build.mjs')
  assert.equal(result.status,1)
  assert.equal(result.stderr,message+'\n')
  assert(!fs.existsSync(path.join(root,'dist')))
 })
})
