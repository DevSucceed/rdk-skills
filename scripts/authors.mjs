import fs from 'node:fs'
import path from 'node:path'
import {execFileSync} from 'node:child_process'

const fail=category=>{throw Error('拒绝构建 · '+category)}
export function check(text){
 const rules=[
  ['敏感字段',/secret|password|passwd|private[ _-]?key|api[ _-]?key|access[ _-]?token|credential|confidential|密码|私钥|机密|保密|(?:token|密钥|口令)\s*[:=]/i],
  ['凭据',/-----BEGIN [A-Z ]*PRIVATE KEY|(?:github_pat_|gh[pousr]_|sk-|cli_|AKIA|ASIA|ou_|oc_|on_|xox[baprs]-)[\w-]{8,}|(?:bearer\s+|(?:密码|口令|密钥|password|passwd|api[_-]?key|secret|(?:access|refresh)[_-]?token)["']?\s*[:=]\s*["']?)[^\s"']{4,}|(?:https?|mysql|redis|mongodb|postgres):\/\/[^/\s]+@/i],
  ['未审核标识',/\b(?:tbl_|oc_|ou_|on_|t-|u-)[a-zA-Z0-9]{12,}/],
  ['联系方式',/[\w.+-]+@[\w.-]+\.[a-z0-9]|(?<!\d)1[3-9]\d[ -]?\d{4}[ -]?\d{4}(?!\d)|(?<!\d)\d{17}[\dx](?!\d)/i],
  ['私有位置',/(?:\b10\.\d+|\b192\.168|\b172\.(?:1[6-9]|2\d|3[01])|\b127\.\d+)\.\d+\.\d+|https?:\/\/(?:localhost|[^/\s]*\.(?:feishu\.cn|larksuite\.com|internal|local))\b|\/(?:Users|home)\/[^\s/]+\/|[a-z]:\\Users\\|(?:^|\s)\/(?:private|etc|var|opt)\/[^\s]+/i],
  ['控制字符',/[\0\u202a-\u202e\u2066-\u2069]/]
 ]
 for(const [rule,re] of rules)if(re.test(text.normalize('NFKC').replace(/\p{Cf}/gu,''))||re.test(text))fail(rule)
}

// Only reviewed resource references from this file's original version may recur.
function checkResources(root,folder,text){
 const file=path.relative(root,path.join(folder,'SKILL.md')).split(path.sep).join('/')
 const git=(...args)=>execFileSync('git',['-c','core.fsmonitor=false','-c','core.hooksPath=/dev/null',...args],
  {cwd:root,encoding:'utf8',stdio:['ignore','pipe','ignore']})
 const route='skills/core/dev-progress-tracker/SKILL.md'
 const tokens=s=>s.match(/\b(?:tbl[A-Za-z0-9]{13}|blk[A-Za-z0-9]{13}|(?=[A-Za-z0-9]*[A-Z])(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{27})\b/g)||[]
 const actual=tokens(text)
 if(!actual.length)return text
 if(file!==route)fail('未核对的资源标识')
 const original=git('show','4640bb1ed59093d7dd2130b6f3c9adeb23e5b9c0:'+route)
 const held=tokens(original)
 for(const value of actual){
  const n=held.indexOf(value)
  if(n<0)fail('资源引用变化')
  held.splice(n,1)
 }
 // Only the exact previously reviewed label may appear beside that reference.
 const label=original.split('\n').find(line=>line.includes('Base Token：'))
 return label?text.replace(label,label.replace('Base Token：','Base ')):text
}
const reject=()=>fail('署名或历史无效，请补充真实个人 author 或以真实身份提交')
const handle=/^[a-z0-9](?:-?[a-z0-9])*$/i
function shared(name){
 const key=name.normalize('NFKC').toLowerCase().replace(/[\s._@-]/g,'')
 return /^(?:localworker|worker|root|unknown|anonymous|admin|administrator|user|nobody|default|username|maintainer|team|staff|official|robot|localuser|buildbot|service|devteam|noreply|null|none|undefined|na|todo|tbd|placeholder|yourname|example|test|author|contributor|github|githubactions?|gitlabci|dependabot|renovate|ci|cicd|automation|bot|codex|copilot|claude|chatgpt|serviceaccount|buildkite|jenkins|runner|portalreview|未署名|匿名|未知|待定|机器人|开发者|贡献者|作者|姓名|花名|测试)$/u.test(key)||
  /^(?:devsucceed|drobotics|rdkskills)|(?:\[bot\]|bot|团队|组织|工作组|team|contributors?|automation|机器人)$/u.test(key)
}
function identity(raw,role){
 if(typeof raw!=='string'||raw.length>128)reject()
 check(raw)
 const value=raw.normalize('NFKC').trim().replace(/ +/g,' ')
 const key=value.replace(/[ ._-]/g,'')
 if(/[\p{Cc}\p{Cf}\uFFFD]/u.test(raw)||value.replace(/\D/g,'').length>=10||
    /secret|token|password|passwd|privatekey|apikey|credential|bearer|internal|private|sensitive|phone|email|密钥|敏感|口令|密码|凭据|手机|邮箱|微信|内部|机密|私钥|保密/i.test(key)||
    /\b(?:tbl|blk)[A-Za-z0-9]{13}\b|\b(?=[A-Za-z0-9]*[A-Z])(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{27}\b/.test(value))reject()
 // Bot suffixes are recognized only after checking for hidden data.
 if(role==='history'&&/^[a-z0-9 _-]+\[ *bot *\]$/i.test(value))return null
 if(role==='history'&&/^[a-z0-9 _-]*$/i.test(value)&&(!value||shared(value)))return null
 if(raw!==raw.normalize('NFKC')||!value)reject()
 const match=/^(?:(.+?) +)?(?:@([a-z0-9-]+)|\(@([a-z0-9-]+)\))$/i.exec(value)
 const login=match?.[2]||match?.[3]
 const name=match?.[1]||(login||value)
 if(login&&(!handle.test(login)||login.length>39))reject()
 // A period terminates an abbreviation and must be followed by a space.
 if(name.length>64||!/^[A-Za-z0-9\p{Script=Han}][A-Za-z0-9\p{Script=Han} ._-]*$/u.test(name)||
    /\.(?! [A-Za-z\p{Script=Han}])|[ _-]\./u.test(name)||!/[a-z\p{Script=Han}]/iu.test(name))reject()
 if(role!=='owner'&&(shared(name)||(login&&shared(login)))){
  if(role==='history')return null
  reject()
 }
 return login?{name,handle:login}:{name}
}
function fields(text){
 const head=/^---\n([\s\S]*?)\n---\n/.exec(text.replace(/^\ufeff/,'').replaceAll('\r\n','\n'))
 if(!head)reject()
 const lines=head[1].split('\n'),out=Object.create(null)
 for(let i=0;i<lines.length;i++){
  const line=lines[i]
  if(!line.trim()||line.trimStart().startsWith('#'))continue
  const m=/^(author|authors|owner):(?: +(.*))?$/.exec(line)
  if(!m){
   if(!/^(?:[A-Za-z][\w-]*:|\s)/.test(line)||/^\s*["']?(?:author|authors|owner)["']?\s*:/i.test(line))reject()
   continue
  }
  const [,key,value='']=m
  if(out[key])reject()
  let values=[]
  if(value){
   values=value.startsWith('[')&&value.trimEnd().endsWith(']')?value.trimEnd().slice(1,-1).split(','):[value]
  }
  while(i+1<lines.length&&/^\s/.test(lines[i+1])){
   const item=lines[++i]
   if(!item.trim())continue
   if(value||!/^ +- +/.test(item))reject()
   values.push(item.replace(/^ +- +/,''))
  }
  if(!values.length)reject()
  out[key]=values.map(v=>identity(v.trim().replace(/^(["'])(.*)\1$/,'$2'),key))
 }
 return out
}

function assertFullHistory(root){
 if(!fs.existsSync(path.join(root,'.git')))return
 const git=(...args)=>execFileSync('git',['--no-replace-objects','--literal-pathspecs',
  '-c','core.fsmonitor=false','-c','core.hooksPath=/dev/null','-c','log.showSignature=false',...args],
  {cwd:root,encoding:'utf8',stdio:['ignore','pipe','ignore'],maxBuffer:16*1024*1024})
 let shallow
 try{shallow=git('rev-parse','--is-shallow-repository').trim()}catch{reject()}
 if(shallow!=='false'){
  throw Object.assign(Error('拒绝构建 · 浅克隆缺少完整历史，请执行 git fetch --unshallow 后重试'),{code:'ERR_SHALLOW_REPOSITORY'})
 }
 return git
}

function history(root,folder){
 const result={ordinary:[],merges:[],updated:null}
 try{
  const git=assertFullHistory(root)
  if(!git||!git('rev-list','-1','--all'))return result
  const dir=path.relative(root,folder).split(path.sep).join('/'),file=dir+'/SKILL.md'
  const recent=git('log','--topo-order','-1','--format=%ct%x00%an','--',dir).replace(/\n$/,'')
  const [seconds,lastName]=recent.split('\0')
  if(seconds){
   // Even an ancillary directory change may not conceal unsafe metadata.
   identity(lastName,'history')
   if(!/^\d+$/.test(seconds))reject()
   result.updated=new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai',
    year:'numeric',month:'2-digit',day:'2-digit'}).format(Number(seconds)*1000)
  }
  if(!git('ls-tree','-z','--name-only','HEAD','--',file))return result

  // Walk from child to parent. A single path-limited log can simplify away
  // merges and --follow must track a separate filename on each parent edge.
  const graph=git('rev-list','--topo-order','--parents','HEAD').trim().split('\n').map(s=>s.split(' '))
  const paths=new Map([[graph[0][0],new Set([file])]])
  for(const [sha,...parents] of graph){
   if(!paths.has(sha))continue
   let changed=!parents.length
   for(const current of paths.get(sha)){
    for(const [index,parent] of parents.entries()){
     const diff=git('diff-tree','-r','-M','--follow','--no-commit-id','--name-status','-z',
      parent,sha,'--',current)
     const [status,old,dest]=diff.split('\0')
     // Ignore a merge that kept the first parent's path untouched.
     if(index===0&&status)changed=true
     if(status&&!/^(?:A|M|T|R\d+|C\d+)$/.test(status))reject()
     if(status&&(/^R|^C/.test(status)?dest:old)!==current)reject()
     if(status!=='A'&&!status.startsWith('C')){
      if(!paths.has(parent))paths.set(parent,new Set())
      paths.get(parent).add(status.startsWith('R')?old:current)
     }
     if(!index&&!status)break
    }
   }
   if(changed){
    const raw=git('log','-1','--format=%an',sha).replace(/\n$/,'')
    const person=identity(raw,'history')
    if(person)(parents.length>1?result.merges:result.ordinary).push(person)
   }
  }
  // Reverse topological order, never sort by caller-controlled timestamps.
  result.ordinary.reverse()
  result.merges.reverse()
  return result
 }catch(err){
  if(err?.code==='ERR_SHALLOW_REPOSITORY')throw err
  reject()
 }
}

function unique(people){
 const names=new Set(),handles=new Set()
 return people.filter(({name,handle})=>{
  const key=name.toLowerCase(),login=handle?.toLowerCase()
  if(names.has(key)||(login&&handles.has(login)))return false
  names.add(key)
  if(login)handles.add(login)
  return true
 })
}

export function attribution(root,folder,text){
 assertFullHistory(root)
 check(checkResources(root,folder,text))
 if(/[\uFFFD\u0000\u202a-\u202e\u2066-\u2069]/.test(text))reject()
 if(/[＠﹫\p{Cf}]/u.test(text)||/[^\s"'([,]@/mu.test(text))reject()
 for(const m of text.matchAll(/@([^\s"'\]),]*)/gu))identity('@'+m[1],'owner')
 const meta=fields(text),past=history(root,folder)
 const declared=meta.author||[]
 const primary=declared[0]??past.ordinary[0]??past.merges[0]
 if(!primary)reject()
 const people=unique([primary,...declared,...(meta.authors||[]),...past.ordinary,...past.merges])
 return {authors:[primary],contributors:people.slice(1),maintainers:unique(meta.owner||[]),updated:past.updated}
}
