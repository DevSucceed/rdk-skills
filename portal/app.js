const repo='https://github.com/DevSucceed/rdk-skills'
const tools={Codex:['.agents','skills'],'Claude Code':['.claude','skills'],Antigravity:['.gemini','config','skills'],Cursor:['.cursor','skills']}
const items=catalog.items
const labels={core:'核心技能',domain:'领域技能'}
const color=['mint','blue','orange','purple']
const chosen=new Set()
const all=(fn)=>[...new Set(items.flatMap(fn))]
const category=x=>Object.hasOwn(labels,x.category)?labels[x.category]:x.category
const groups=all(category)
const baseCount=items.filter(i=>i.baseline).length
const time=new Date(catalog.generated).toISOString().slice(0,16).replace('T',' ')
const state={view:'能力目录',type:'',platform:'',base:false,query:'',tool:'Codex'}
const el=(tag,cls='',...children)=>{
 const node=document.createElement(tag)
 if(cls)node.className=cls
 node.append(...children)
 return node
}
const div=(cls,...parts)=>el('div',cls,...parts)
const txt=(cls,v)=>el('span',cls,v)
function btn(title,fn,cls=''){
 const b=el('button',cls,title)
 b.type='button'
 b.addEventListener('click',fn)
 return b
}
function external(label,url,cls=''){
 if(!url.startsWith(repo+'/')&&url!==repo)throw Error('来源无效')
 const a=el('a',cls,label)
 a.href=url
 a.target='_blank'
 a.rel='noopener noreferrer'
 return a
}
function badge(x){return txt('pill',x)}
function icon(i){return div('icon '+color[i%4],txt('shape',i%2?'⌖':'✓'))}
const modal=el('dialog','sheet')
modal.setAttribute('aria-labelledby','dialog-heading')
const toast=el('output','toast')
let closeTimer,opener
function note(s){
 toast.textContent=s
 clearTimeout(closeTimer)
 closeTimer=setTimeout(()=>{toast.textContent=''},2900)
}
function show(heading,kind,...parts){
 toast.textContent=''
 if(!modal.open)opener=document.activeElement
 const h=el('h2','',heading)
 h.id='dialog-heading'
 const close=btn('×',()=>modal.close(),'close')
 close.setAttribute('aria-label','关闭')
 modal.className=kind
 modal.replaceChildren(div('dialogtop',h,close),div('scroll',...parts))
 if(!modal.open)modal.showModal()
 close.focus()
}
modal.addEventListener('close',()=>{if(opener?.isConnected)opener.focus()})
modal.addEventListener('click',e=>{if(e.target===modal){
 const r=modal.getBoundingClientRect()
 if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)modal.close()
}})
function contribute(){
 show('如何贡献 Skill','sheet',el('p','','在独立分支准备一份可复用的技能说明，提交前删除凭据、私人信息和未获授权的内容。'),
 el('ol','steps',el('li','','在 skills/ 的分类目录下新建技能文件夹。目录名与文件头的 name 一致。'),
 el('li','','参考模板填写 SKILL.md，写清用途、触发方式、示例、权限和限制。运行 node scripts/check-skills.mjs 检查。'),
 el('li','','向本仓 main 提交 Pull Request。合入 main 后自动测试和构建，部署成功后目录刷新。')),
 div('row',external('查看模板 ↗',repo+'/blob/'+catalog.rev+'/skills/_template/SKILL.md','outline'),external('打开 Pull Requests ↗',repo+'/pulls','primary')))
}
function source(x){return external('GitHub 原文 ↗',repo+'/blob/'+catalog.rev+'/'+x.file,'textlink')}
function download(x){
 const link=el('a')
 link.download='SKILL.md'
 const url=URL.createObjectURL(new Blob([x.text],{type:'text/markdown;charset=utf-8'}))
 link.href=url
 document.body.append(link)
 link.click()
 link.remove()
 setTimeout(()=>URL.revokeObjectURL(url),5000)
 if(!modal.open)note('已请求下载 SKILL.md')
}
const copyText=async value=>{
 try{await navigator.clipboard.writeText(value);return true}catch{return false}
}
function scriptFor(list){
 const data=[catalog.rev,tools[state.tool],list.map(x=>[x.name,x.file,x.sha])]
 return "python3 -I - <<'RDK_SKILL_FILE'\n"+installer.replace('INPUT',()=>JSON.stringify(data))+'\nRDK_SKILL_FILE'
}
function command(list,auto=false){
 if(!list.length)return
 const box=el('textarea','code')
 box.readOnly=true
 box.spellcheck=false
 box.setAttribute('aria-label','安装命令')
 const msg=el('output','feedback')
 const destination=div('where')
 const pick=div('picks')
 function choose(){
  pick.replaceChildren(...Object.keys(tools).map(t=>toggle(t,t===state.tool,()=>{
   state.tool=t;choose();toolButtons();pick.querySelector('[aria-pressed=true]').focus()
  })))
  destination.textContent='个人目录  ~/'+tools[state.tool].join('/')+'/<技能名>/SKILL.md'
  box.value=scriptFor(list)
  msg.textContent=''
 }
 choose()
 async function copy(){
  const value=box.value
  const ok=await copyText(value)
  if(!modal.open||box.value!==value||!box.isConnected)return
  msg.textContent=ok?'已复制安装命令':'自动复制不可用，已选中文本，请手动复制'
  if(!ok){box.focus();box.select()}
 }
 show('安装到本机 · '+list.length+' 项','sheet',div('names',...list.map(x=>badge(x.name))),pick,destination,
  el('p','muted','macOS / Linux · Python 3 · 个人范围。先核对内容，在终端自行运行。仅从固定提交下载 SKILL.md，整批校验后保存，拒绝覆盖已有目录。更新前请先移出并备份旧版。'),
  div('warn','不执行技能内的操作。团队资源另需权限，实际使用前请替换为自己的目标并确认写入范围。Codex 的个人目录也可能被其他兼容工具发现。'),
  box,div('spread',msg,btn('复制安装命令',copy,'primary')))
 if(auto)copy()
}
function inline(tag,line){
 const node=el(tag)
 for(const part of line.split(/(\*\*[^*]+\*\*|\x60[^\x60]+\x60)/g)){
  if(part.startsWith('**')&&part.endsWith('**'))node.append(el('strong','',part.slice(2,-2)))
  else if(part.startsWith('\x60')&&part.endsWith('\x60'))node.append(el('code','',part.slice(1,-1)))
  else node.append(part)
 }
 return node
}
function markdown(text){
 const result=div('markdown')
 let code=null,ul=null
 for(const line of text.replaceAll('\r\n','\n').split('\n')){
  if(/^(\x60{3}|~~~)/.test(line)){
   if(code)code=null
   else{code=el('pre');result.append(code)}
   ul=null;continue
  }
  if(code){code.append(line+'\n');continue}
  const h=/^(#{1,6})\s+(.+)/.exec(line)
  const bullet=/^\s*(?:[-*]|\d+\.)\s+(.+)/.exec(line)
  if(bullet){
   if(!ul){ul=el('ul');result.append(ul)}
   ul.append(inline('li',bullet[1]));continue
  }
  ul=null
  if(h)result.append(el(h[1].length===1?'h3':'h4','',h[2]))
  else if(line.trim())result.append(inline('p',line))
 }
 return result
}
function detail(x){
 const raw=el('details','raw',el('summary','','完整原文 · 含文件头'),el('pre','',x.text))
 show(x.title,'drawer',div('spread',txt('mono',x.name),source(x)),el('p','lead',x.description),
 div('names',...x.tags.map(badge)),div('warn','使用边界 · 只下载文件。使用前检查权限并配置自己的资源目标，避免直接调用原文中的示例命令。'),
 el('h3','','使用示例 · Prompt'),el('blockquote','',x.prompt),
 div('row',btn('复制安装命令',()=>command([x],true),'primary'),btn('下载 SKILL.md',()=>download(x),'outline')),
 markdown(x.text.replace(/^\ufeff?---\r?\n[\s\S]*?\r?\n---\r?\n/,'')),raw,el('p','mono','SHA-256  '+x.sha))
}
function toggle(label,on,fn,cls='choice'){
 const b=btn(label,fn,cls)
 b.setAttribute('aria-pressed',String(on))
 return b
}
const head=el('header','top',div('wrap spread',div('brand',txt('logo','D'),txt('','DevSucceed'),txt('bar','/'),txt('subbrand','RDK Skills')),
 div('row',external('GitHub ↗',repo,'repolink'),btn('＋ 贡献 Skill',contribute,'outline'))))
function stat(v,k){return div('stat',el('b','',String(v)),txt('',k))}
const intro=div('intro',div('intro-copy',txt('eyebrow','DEVSUCCEED    /    SKILL LIBRARY'),el('h1','','RDK Skills 能力目录'),
 div('stamp',txt('dot',''),txt('','构建于 '+time+' UTC'),external(catalog.rev.slice(0,7)+' ↗',repo+'/commit/'+catalog.rev,'version'))),
 div('stats',stat(items.length,'全部能力'),stat(baseCount,'必装基线'),...groups.map(g=>stat(items.filter(x=>category(x)===g).length,g))))
const search=el('input')
search.type='search';search.placeholder='搜索名称、用途、触发词或路径'
search.setAttribute('aria-label','搜索能力')
search.addEventListener('input',()=>{state.query=search.value;render()})
const filter=div('filters'), views=div('picks'), toolsBar=div('picks'),grid=div('grid'), bar=div('batch'), result=el('output','count')
const overview=el('main','wrap',intro,div('toolbar spread',views,div('search',txt('lens',''),search)),
 div('panel',filter,div('toolrow',txt('key','安装工具'),toolsBar)),div('spread results',result,btn('全选结果',()=>{visible.forEach(x=>chosen.add(x));render()},'textlink')),grid)
overview.id='catalog'
document.body.prepend(head,overview,bar,modal,toast)
document.body.append(el('footer','wrap spread',txt('','DevSucceed · RDK Skills'),txt('','必装依据 always_link · 平台未限定时请查看原文确认兼容性')))
let visible=[]
function toolButtons(){
 toolsBar.replaceChildren(...Object.keys(tools).map(t=>toggle(t,t===state.tool,()=>{
  state.tool=t;toolButtons();toolsBar.querySelector('[aria-pressed=true]').focus()
 })))
}
function renderFilters(){
 views.replaceChildren(...['能力目录','工作流场景'].map(v=>toggle(v,v===state.view,()=>{state.view=v;renderFilters();render();views.querySelector('[aria-pressed=true]').focus()},'tab')))
 function change(k,v){return e=>{
  const label=e.currentTarget.textContent
  state[k]=v;renderFilters();render()
  Array.from(filter.querySelectorAll('button')).find(b=>b.textContent===label)?.focus()
 }}
 filter.replaceChildren(div('row',txt('key','分类'),toggle('全部',!state.type,change('type','')),...groups.map(g=>toggle(g,state.type===g,change('type',g)))),
 div('row',txt('key','平台'),toggle('不限',!state.platform,change('platform','')),...all(x=>x.platform).map(p=>toggle(p,state.platform===p,change('platform',p)))),
 toggle('仅必装',state.base,change('base',!state.base),'choice baseline'),btn('清除筛选',reset,'reset'))
}
function reset(){
 search.value=state.query=state.platform=state.type=''
 state.base=false;renderFilters();render();search.focus()
}
function card(x){
 const pick=el('input')
 pick.type='checkbox';pick.checked=chosen.has(x)
 pick.setAttribute('aria-label','选择 '+x.title)
 const c=el('article','card',div('headrow',icon(items.indexOf(x)),div('heading',el('h3','',x.title),txt('mono',x.name)),pick),
 div('names',badge('Skill'),badge(category(x)),...x.platform.map(badge),...(x.baseline?[txt('pill required','● 必装')]:[])),
 el('p','desc',x.description),div('keywords',txt('key','触发'),txt('',x.tags.join(' · '))),
 div('trail',txt('',x.flow),txt('mono',x.file)),
 div('actions',btn('查看详情',()=>detail(x),'textlink'),btn('下载 SKILL.md',()=>download(x),'outline'),btn('复制安装命令',()=>command([x],true),'primary')))
 c.classList.toggle('selected',pick.checked)
 pick.addEventListener('change',()=>{if(pick.checked)chosen.add(x);else chosen.delete(x);c.classList.toggle('selected',pick.checked);batch()})
 return c
}
function batch(){
 bar.hidden=!chosen.size
 bar.replaceChildren(div('wrap spread',div('chosen',txt('','已选 '+chosen.size+' 项'),...Array.from(chosen,x=>btn(x.title+' ×',()=>{chosen.delete(x);render()},'remove'))),div('row',btn('清空',()=>{chosen.clear();render()},'reset'),btn('批量安装 · '+state.tool,()=>command([...chosen]),'primary'))))
}
function render(){
 const terms=state.query.toLowerCase().trim().split(/\s+/)
 visible=items.filter(x=>(!state.type||state.type===category(x))&&(!state.platform||x.platform.includes(state.platform))&&(!state.base||x.baseline)&&terms.every(q=>[x.name,x.title,x.file,x.category,category(x),x.description,x.flow,...x.tags,...x.platform].join(' ').toLowerCase().includes(q)))
 result.textContent='找到 '+visible.length+' 项能力'
 grid.replaceChildren()
 if(!visible.length)grid.append(div('empty',el('h3','','没有匹配的能力'),btn('清除筛选条件',reset,'outline')))
 else if(state.view==='能力目录')grid.append(...visible.map(card))
 else for(const f of new Set(visible.map(x=>x.flow))){
  const list=visible.filter(x=>x.flow===f)
  grid.append(el('section','flow',el('h2','',f+'  ·  '+list.length),...list.map(card)))
 }
 batch()
}
toolButtons();renderFilters();render()
