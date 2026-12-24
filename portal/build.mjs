import {check, attribution} from '../scripts/authors.mjs'
export {check}
import {catalogFor} from './assets.mjs'
import fs from 'node:fs'
import path from 'node:path'
import {fileURLToPath} from 'node:url'
import {createHash} from 'node:crypto'
import {execFileSync} from 'node:child_process'

const here=fs.realpathSync(path.dirname(fileURLToPath(import.meta.url)))
const root=path.dirname(here)
const read=p=>fs.readFileSync(p,'utf8')
const hash=(s,format='hex')=>createHash('sha256').update(s).digest(format)
const fail=category=>{throw Error('拒绝构建 · '+category)}
const list=s=>s?s.replace(/^\[|\]$/g,'').split(/[,，、]/).map(unquote).filter(Boolean):[]
function unquote(s){return s.trim().replace(/^(["'])(.*)\1$/,'$2')}
const profiles={
 'dev-progress-tracker':['项目进度追踪','运营协作','周报,人时,进展,待办','请按我提供的笔记整理本周成果、风险和下一步。先给草稿，不要写入或发送。'],
 'dev-rdk-router':['RDK 问题分流','研发排障','设备排障,Model Zoo,RDK 文档','RDK 相机预览正常，推理没有显示结果。请先列出待补信息和判断依据，不访问设备。']
}
function front(text){
 const hit=/^---\n([\s\S]*?)\n---\n([\s\S]+)$/.exec(text.replace(/^\ufeff/,'').replaceAll('\r\n','\n'))
 if(!hit||!hit[2].trim())fail('缺少文档或文件头')
 const meta=Object.create(null)
 let prev='',fold=''
 for(const line of hit[1].split('\n')){
  if(!line.trim()||line.trimStart().startsWith('#'))continue
  if(/^\s/.test(line)&&prev){
   if(fold)meta[prev]+=(meta[prev]?' ':'')+line.trim()
   else if(/^\s+- /.test(line))meta[prev]+=(meta[prev]?',':'')+line.trim().slice(2)
   else fail('不支持嵌套字段')
   continue
  }
  const m=/^([A-Za-z][\w-]*):(?:\s+(.+))?\s*$/.exec(line)
  if(!m||Object.hasOwn(meta,m[1]))fail('字段格式或重复')
  prev=m[1];fold=/^[>|]-?$/.test(m[2]||'')
  meta[prev]=fold?'':unquote(m[2]||'')
 }
 if(!meta.description||!meta.name||meta.description.length>1024||meta.name.length>64||!/^[a-z0-9]+(-[a-z0-9]+)*$/.test(meta.name))fail('名称或简介')
 if('always_link'in meta&&!['true','false'].includes(meta.always_link))fail('基线字段')
 return meta
}
function git(...args){
 return execFileSync('git',['-c','core.fsmonitor=false','-c','core.hooksPath=/dev/null',...args],{cwd:root,encoding:'utf8',stdio:['ignore','pipe','ignore']})
}
export function collect(dir){
 const items=[],names=new Set()
 function walk(folder){
  for(const e of fs.readdirSync(folder,{withFileTypes:true}).sort((a,b)=>a.name.localeCompare(b.name))){
   if(e.isSymbolicLink())fail('符号链接')
   if(!/^[A-Za-z0-9_.-]+$/.test(e.name)||e.name.startsWith('.git')&&e.name!=='.gitkeep')fail('路径')
   const f=path.join(folder,e.name)
   if(e.isDirectory()){if(e.name!=='_template')walk(f);continue}
   if(e.name!=='SKILL.md')continue
   if(!e.isFile())fail('非普通文件')
   const file=path.relative(dir,f).split(path.sep).join('/')
   const raw=fs.readFileSync(f)
   const text=raw.toString('utf8')
   if(!Buffer.from(text).equals(raw)||raw.length>1048576||!/^skills\/(?:[A-Za-z0-9_-]+\/)+SKILL\.md$/.test(file))fail('文件编码、大小或路径')
   check(file)
   const credit=attribution(dir,folder,text)
   const meta=front(text), name=meta.name
   if(path.basename(folder)!==name||names.has(name))fail('重名或目录不一致')
   names.add(name)
   const [title,flow,words,prompt]=Object.hasOwn(profiles,name)?profiles[name]:[name,'通用任务',name,'请解释这项能力的适用场景、前提条件与操作步骤，先不要执行。']
   const tags=list(meta.triggers||meta.keywords||words)
   const platform=list(meta.platforms||meta.platform||meta.boards)
   items.push({...credit,name,title:meta.title||title,description:meta.description,category:meta.category||file.split('/')[1],platform:platform.length?platform:['未限定'],flow:meta.workflow||flow,tags,prompt,baseline:meta.always_link==='true',file,sha:hash(raw),text})
  }
 }
 const start=path.join(dir,'skills')
 if(fs.lstatSync(start).isSymbolicLink())fail('根目录链接')
 walk(start)
 if(!items.length)fail('没有可用 Skill')
 return items
}
const safe=v=>JSON.stringify(v).replaceAll('<','\\u003c').replaceAll('>','\\u003e').replaceAll('&','\\u0026')
export function build(dir,rev,output,assets=[],preview=false){
 if(!/^[0-9a-f]{40}$/.test(rev))fail('版本')
 const data={rev,...(preview?{preview:true}:{}),generated:new Date().toISOString(),...catalogFor(collect(dir),rev,assets)}
 const css=read(path.join(here,'style.css')).trim()
 const script="'use strict';\nconst catalog="+safe(data)+", installer="+safe(read(path.join(here,'install.py')))+", scheduler="+safe(read(path.join(here,'schedule.py')))+", removal="+safe(read(path.join(here,'remove.py')))+";\n"+read(path.join(here,'app.js'))
 const csp="default-src 'none'; connect-src 'none'; base-uri 'none'; form-action 'none'; img-src data:; style-src 'sha256-"+hash(css,'base64')+"'; script-src 'sha256-"+hash(script,'base64')+"'"
 const html='<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="'+csp+'"><link rel="icon" href="data:,"><title>D-Robotics · DevSucceed Skills 能力广场</title><style>'+css+'</style></head><body><script>'+script+'</script></body></html>'
 fs.mkdirSync(output,{recursive:true})
 fs.writeFileSync(path.join(output,'catalog.json'),JSON.stringify(data,null,2)+'\n')
 fs.writeFileSync(path.join(output,'index.html'),html)
 return data
}
if(process.argv[1]&&fs.existsSync(process.argv[1])&&fs.realpathSync(process.argv[1])===fileURLToPath(import.meta.url)){
 try{
  const rev=git('rev-parse','HEAD').trim()
  const stats=process.argv[2]?JSON.parse(read(process.argv[2])):[]
  console.log('已构建',build(root,rev,path.join(root,'dist'),stats,process.argv[3]==='--preview').items.length,'项')
 }catch(e){console.error(e.message.startsWith('拒绝构建')?e.message:'构建失败，检查仓库与文件');process.exitCode=1}
}
