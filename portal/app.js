const repo='https://github.com/DevSucceed/rdk-skills'
const tools={Codex:['.agents','skills'],'Claude Code':['.claude','skills'],Antigravity:['.gemini','config','skills'],Cursor:['.cursor','skills'],'DeepSeek Harness':['.dsh','skills']}
const items=catalog.items
const labels={core:'核心技能',domain:'领域技能'}
const chosen=new Set()
const all=(fn)=>[...new Set(items.flatMap(fn))]
const category=x=>Object.hasOwn(labels,x.category)?labels[x.category]:x.category
const groups=all(x=>x.flow).sort((a,b)=>Number(b==='研发排障')-Number(a==='研发排障'))
const baseCount=items.filter(i=>i.baseline).length
const time=new Date(catalog.generated).toISOString().slice(0,16).replace('T',' ')
const boards=all(x=>x.platform).filter(p=>p&&p!=='未限定')
const sorts={'':'默认顺序',downloads:'下载量从高到低',updated:'最近更新优先',name:'名称 A → Z'}
const defaults={type:'',query:'',cat:'',board:'',sort:'',density:'grid'}
const state={...defaults,view:'能力广场',tool:'Codex'}
const url=new URL(location.href)
const params=url.searchParams
const page=params.get('view')
state.query=params.get('q')||''
if(['必装基线',...groups].includes(params.get('flow')))state.type=params.get('flow')
if(Object.hasOwn(labels,params.get('cat')))state.cat=params.get('cat')
if(boards.includes(params.get('board')))state.board=params.get('board')
if(Object.hasOwn(sorts,params.get('sort')))state.sort=params.get('sort')
if(page==='flow'||page==='flow-list')state.view='场景合集'
if(page==='list'||page==='flow-list')state.density='list'
function syncURL(){
 const list=state.density==='list'
 const view=state.view==='场景合集'?(list?'flow-list':'flow'):(list?'list':'')
 for(const [key,value] of Object.entries({q:state.query,flow:state.type,cat:state.cat,board:state.board,sort:state.sort,view})){
  if(value)params.set(key,value)
  else params.delete(key)
 }
 if(url.href!==location.href)history.replaceState(null,'',url)
}
function hotWords(){
 const counts=new Map()
 for(const x of items)for(const tag of new Set(x.tags))if(tag&&tag!=='周报')counts.set(tag,(counts.get(tag)||0)+1)
 return ['周报',...[...counts.keys()].sort((a,b)=>counts.get(b)-counts.get(a)).slice(0,5)]
}
const byName=(a,b)=>a.name.localeCompare(b.name,'en')
const compare={
 downloads:(a,b)=>b.downloads-a.downloads||byName(a,b),
 updated:(a,b)=>(b.updated||'').localeCompare(a.updated||''),
 name:byName
}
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
const paths={
 grid:'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
 list:'M3 5h2m4 0h12M3 12h2m4 0h12M3 19h2m4 0h12',
 search:'M18 10a8 8 0 1 1-16 0 8 8 0 1 1 16 0M16 16l6 6',
 tasks:'M9 5V3h6v4H9z M9 5H5v16h14V5h-4 M8 14l3 3 5-6',
 route:'M7 6h10a4 4 0 0 1 0 8H9a3 3 0 0 0 0 6h8 M4 3a3 3 0 1 0 .1 0 M15 17l3 3-3 3',
 down:'M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5',
 copy:'M9 9h11v12H9z M5 15H3V3h11v2',
 command:'M4 6l6 6-6 6m9 0h7',
 cube:'M12 2 2 7v10l10 5 10-5V7zM2 7l10 5 10-5M12 12v10',
 arrow:'M5 12h14m-6-6 6 6-6 6'
}
function svg(tag,attrs){
 const n=document.createElementNS('http://www.w3.org/2000/svg',tag)
 for(const [k,v] of Object.entries(attrs))n.setAttribute(k,v)
 return n
}
function glyph(type){
 const s=svg('svg',{viewBox:'0 0 24 24','aria-hidden':true,fill:'none',stroke:'currentColor','stroke-width':1.8,'stroke-linecap':'round','stroke-linejoin':'round'})
 s.append(svg('path',{d:paths[type]}))
 return s
}
function logo(){
 const s=svg('svg',{viewBox:'0 0 42 32','aria-hidden':true,fill:'#FC3C00'})
 s.append(svg('circle',{cx:5,cy:16,r:5}),svg('path',{d:'M13 1H25a15 15 0 0 1 0 30H13l5-8h7a7 7 0 0 0 0-14H13zM13 12h9l-9 13z'}))
 return s
}
function waves(){
 const s=svg('svg',{viewBox:'0 0 1440 340',preserveAspectRatio:'none',class:'waves','aria-hidden':true,fill:'none'})
 for(const side of [0,1]){
  const g=svg('g',{transform:side?'translate(1440 0) scale(-1 1)':'translate(0 35)'})
  for(let i=0;i<26;i++){
   g.append(svg('path',{d:'M-50 '+(80+i*8)+' Q100 '+(270-i*7)+' 235 '+(188+i*3)+' T555 325',
    stroke:i%6===0?'#ff7942':'#8fb1f4','stroke-opacity':(26-i)/100,'stroke-width':i%6===0?1:0.6}))
  }
  for(const [cx,cy,r] of [[60,164,3],[112,104,2],[178,213,3.5],[240,68,1.5],[326,256,2.5],[380,34,1.5]]){
   g.append(svg('circle',{cx,cy,r,fill:r>2?'#FF5A1F':'#bad5fa'}))
   if(r>2)g.append(svg('circle',{cx,cy,r:r*3,stroke:'#ff6534','stroke-opacity':0.36}))
  }
  s.append(g)
 }
 return s
}
function icon(x){
 const type=x.flow==='研发排障'?'route':x.flow==='运营协作'?'tasks':'cube'
 return div('icon '+type,glyph(type))
}
const modal=el('dialog','sheet')
modal.setAttribute('aria-labelledby','dialog-heading')

let opener
function show(heading,kind,...parts){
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
 el('li','','作者默认取文件创建以来首位真实提交者。可填 author 指定公开中文名或花名，例如“小林 (@lin-dev)”。owner 仅表示维护方。请勿填邮箱、域名或机器名。'),
 el('li','','向本仓 main 提交 Pull Request。合入 main 后自动测试和构建，部署成功后目录刷新。')),
 div('row',external('查看模板 ↗',repo+'/blob/'+catalog.rev+'/skills/_template/SKILL.md','outline'),external('打开 Pull Requests ↗',repo+'/pulls','primary')))
}
function source(x){return external('GitHub 原文 ↗',repo+'/blob/'+catalog.rev+'/'+x.file,'textlink')}
function download(x){
 const a=el('a','outline',glyph('down'),'下载')
 a.href=x.downloadUrl
 a.target='_blank'
 a.rel='noopener noreferrer'
 a.title=x.source==='raw'?'打开固定版本原文，另存为 SKILL.md':'从 GitHub Release 下载'
 a.setAttribute('aria-label','下载 '+x.name+' · '+a.title)
 return a
}
const copyText=async value=>{
 try{await navigator.clipboard.writeText(value);return true}catch{return false}
}
const shell=body=>"python3 -I - <<'RDK_SKILL_FILE'\n"+body+'\nRDK_SKILL_FILE'
function program(list,mode){
 const folders=tools[state.tool]
 const data=[catalog.rev,folders,list.map(x=>[x.name,x.file,x.sha,x.source]),mode]
 const allow=[folders,list.map(x=>[x.name,x.file])]
 return installer.replace('INPUT',()=>JSON.stringify(data)).replace('ALLOWLIST',()=>JSON.stringify(allow))
}
function copyBox(label,cls='outline'){
 const field=el('textarea','code')
 field.readOnly=true
 field.spellcheck=false
 field.setAttribute('aria-label',label)
 const msg=el('output','feedback')
 async function copy(){
  const value=field.value
  if(!value)return
  const ok=await copyText(value)
  if(!modal.open||field.value!==value||!field.isConnected)return
  msg.textContent=ok?'已复制'+label:'自动复制不可用，已选中文本，请手动复制'
  if(!ok){field.focus();field.select()}
 }
 const button=btn('复制'+label,copy,cls)
 return {field,copy,area:div('copybox',field,div('spread',msg,button)),set(value){
  field.value=value;msg.textContent='';button.disabled=!value
 }}
}
function command(list,auto=false){
 if(!list.length)return
 const install=copyBox('安装命令','primary'),setup=copyBox('定时配置'),remove=copyBox('卸载命令')
 const destination=div('where'),pick=div('picks'),modes=div('modes'),hint=div('warn')
 const platforms=div('picks systems'),allowed=new Set(),checks=div('row')
 let mode='first',platform='darwin'
 const instructions=el('p','muted')
 function update(){
  platforms.replaceChildren(...[['darwin','macOS · launchd'],['linux','Linux · systemd --user']].map(([id,title])=>
   toggle(title,platform===id,()=>{platform=id;update()})))
  instructions.textContent=state.tool+' · '+(allowed.size?'仅检查以下已勾选的公开技能':'默认关闭，请逐项勾选已装技能，再复制配置')
  const target=[platform,tools[state.tool][0].slice(1)]
  setup.area.hidden=remove.area.hidden=!allowed.size
  setup.set(allowed.size?shell(scheduler.replace('SETTINGS',()=>JSON.stringify([...target,program([...allowed],'refresh')]))):'')
  remove.set(allowed.size?"python3 -I -c '"+removal.replace('TARGET',()=>JSON.stringify(target)).trim().split('\n').join(';')+"'":'')
 }
 for(const x of list){
  const input=el('input')
  input.type='checkbox'
  input.addEventListener('change',()=>{if(input.checked)allowed.add(x);else allowed.delete(x);update()})
  checks.append(el('label','row',input,x.name))
 }
 const timers=el('details','timers',el('summary','','可选定时拉新 · 默认关闭'),platforms,instructions,checks,
  el('p','muted','每日本地时间 09:15 由用户服务检查公开 catalog.json。远端只读，摘要相同静默跳过，变化时备份并校验 Release 文件。每个工具限一份配置，换名单先卸载。'),
  setup.area,el('p','muted','一行停用并移除该工具的定时配置，保留技能与备份。'),remove.area)
 function choose(){
  pick.replaceChildren(...Object.keys(tools).map(t=>toggle(t,t===state.tool,()=>{
   if(state.tool!==t){allowed.clear();for(const input of checks.querySelectorAll('input'))input.checked=false}
   state.tool=t;choose();toolButtons();batch();pick.querySelector('[aria-pressed=true]').focus()
  })))
  destination.textContent=state.tool+'  ·  ~/'+tools[state.tool].join('/')+'/<技能名>/SKILL.md'
  modes.replaceChildren(...[['first','首次安装 · 防覆盖'],['upgrade','安全升级 · 自动备份']].map(([key,title])=>
   toggle(title,mode===key,()=>{mode=key;choose();modes.querySelector('[aria-pressed=true]').focus()},'mode')))
  hint.textContent=mode==='first'?'任一目标已存在，整批停止。仅保存文件，使用前核对资源与权限。':'旧目录先改名为同级 <技能名>.bak.年月日时分秒，再替换。失败整批回退，请保留备份。'
  install.set(shell(program(list,mode)))
  update()
 }
 choose()
 show('安装到本机 · '+list.length+' 项','sheet',div('names',...list.map(x=>badge(x.name))),pick,destination,modes,hint,
  el('p','muted','macOS / Linux · Python 3 · 终端自行运行。核验 Release 或固定提交的 SHA-256。'),install.area,timers)
 if(auto)install.copy()
}
function credit(x,full=false){
 const line=div('credit spread')
 function names(title,people){
  const row=div('byline',txt('muted',title))
  people.forEach(({name,handle},i)=>{
   if(i)row.append('、')
   if(!handle||handle.toLowerCase()!==name.toLowerCase())row.append(txt('',name))
   if(handle){
    const link=el('a','textlink','@'+handle)
    link.href='https://github.com/'+handle
    link.target='_blank';link.rel='noopener noreferrer'
    row.append(link)
   }
  })
  row.title=row.textContent
  return row
 }
 line.append(names('作者',x.authors))
 if(full&&x.contributors.length)line.append(names('其他贡献者',x.contributors))
 if(full&&x.maintainers.length)line.append(names('维护方',x.maintainers))
 line.append(txt('date','更新 '+(x.updated||'暂无记录')))
 return line
}
function verify(x){
 const phrase='请只读核验 '+state.tool+' 的 ~/'+tools[state.tool].join('/')+'/'+x.name+'/SKILL.md。不要联网、执行文件内容、写入或展示正文。仅计算该文件的 SHA-256，与 '+x.sha+' 逐位比较。只回答「版本一致」「版本不同」，文件缺失、符号链接、无权限或无法计算时回答「无法核验」。'
 const msg=el('output','feedback')
 const fallback=el('textarea','code')
 fallback.readOnly=true;fallback.hidden=true;fallback.value=phrase
 fallback.setAttribute('aria-label','验证口令')
 const button=btn('一键复制 10 秒验证口令',async()=>{
  const ok=await copyText(phrase)
  if(!modal.open||!button.isConnected)return
  fallback.hidden=ok
  msg.textContent=ok?'已复制验证口令':'已选中口令，请手动复制'
  if(!ok){fallback.focus();fallback.select()}
 },'validate')
 button.prepend(glyph('copy'))
 return div('verify',div('row',button,msg),txt('muted','粘贴到 '+state.tool+'，只读比对本地文件 SHA-256。'),fallback)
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
function version(x){return x.source==='raw'?'Raw · '+catalog.rev.slice(0,8):'Release · '+x.sha.slice(0,8)}
function detail(x){
 const raw=el('details','raw',el('summary','','完整原文 · 含文件头'),el('pre','',x.text))
 show(x.title,'drawer',div('spread',txt('mono',x.name),source(x)),credit(x,true),el('p','lead',x.description),
 div('names',...x.tags.map(badge)),div('warn','使用边界 · 只下载文件。使用前检查权限并配置自己的资源目标，避免直接调用原文中的示例命令。'),
 el('h3','','使用示例 · Prompt'),el('blockquote','',x.prompt),verify(x),
 div('row',btn('复制安装命令',()=>command([x],true),'primary'),download(x)),
 el('h3','','文件与版本'),el('p','mono',x.file),el('p','mono','SHA-256  '+x.sha),
 div('names',badge(version(x)),badge(x.flow),badge(category(x)),...x.platform.map(badge),badge(x.downloads+' 次下载')),
 el('details','guide',el('summary','','阅读使用说明'),markdown(x.text.replace(/^\ufeff?---\r?\n[\s\S]*?\r?\n---\r?\n/,''))),raw)
}
function toggle(label,on,fn,cls='choice'){
 const b=btn(label,fn,cls)
 b.setAttribute('aria-pressed',String(on))
 return b
}
const views=el('nav','views')
const head=el('header','top',div('wrap spread',div('brand',logo(),txt('','D-Robotics · DevSucceed Skills')),views,
 div('row',btn('＋ 贡献 Skill',contribute,'outline'),external('GitHub ↗',repo,'repolink'))))
head.id='catalog'
function stat(v,k){return div('stat',el('b','',String(v)),txt('',k))}
const search=el('input')
search.type='search';search.placeholder='搜索技能、作者、贡献者、@账号或用途'
search.setAttribute('aria-label','搜索能力')
search.value=state.query
search.addEventListener('input',()=>{state.query=search.value;render()})
function focusSearch(){
 search.focus({preventScroll:true})
 search.scrollIntoView({block:'center'})
}
document.addEventListener('keydown',e=>{
 if(e.key==='/'&&!e.metaKey&&!e.ctrlKey&&!e.altKey&&!modal.open&&document.activeElement!==search){
  e.preventDefault();closeMenus();focusSearch()
 }
})
const hot=div('hot',txt('','热门搜索'),...hotWords().map(q=>btn(q,()=>{
 search.value=state.query=q;render();focusSearch()
})))
const hero=el('section','hero',waves(),div('wrap center',
 el('h1','','RDK Skills 能力广场'),
 div('search',glyph('search'),search,el('kbd','','/')),hot,
 div('summary',div('stats',stat(items.length,'全部能力'),stat(baseCount,'必装基线'),stat(catalog.totalDownloads,'累计下载')),
 div('metric',...(catalog.preview?[txt('preview','本地预览')]:[]),txt('','GitHub Release 下载次数 · 构建时快照'),txt('','Raw 下载不计数')))))
const filter=div('filters'),toolsBar=div('picks'),grid=div('grid'),bar=div('batch'),result=el('output','count')
function dropdown(key,title,options){
 const select=el('select',key)
 select.setAttribute('aria-label',title)
 for(const [value,label] of Object.entries(options)){
  const option=el('option','',label)
  option.value=value;select.append(option)
 }
 select.value=state[key]
 select.addEventListener('change',()=>{state[key]=select.value;closeMenus();refreshResults()})
 return select
}
const cat=dropdown('cat','类型',{'':'全部类型',...labels})
const board=dropdown('board','适配板卡',{'':'全部板卡',...Object.fromEntries(boards.map(p=>[p,p]))})
board.hidden=!boards.length
const sort=dropdown('sort','排序',sorts)
const density=div('density')
for(const [key,label] of [['grid','网格'],['list','紧凑列表']]){
 const b=btn(glyph(key),()=>{state.density=key;closeMenus();syncControls();revealResults()})
 b.title=label;b.setAttribute('aria-label',label);b.value=key
 density.append(b)
}
const facets=div('facets',cat,board,sort,density)
const more=btn('筛选',()=>{toolMenu.open=false;setPanel(!facets.classList.contains('expanded'))},'more')
more.setAttribute('aria-label','筛选、排序与视图')
const toolLabel=txt('tool')
const toolMenu=el('details','toolrow',el('summary','',glyph('command'),txt('key','安装至'),toolLabel),toolsBar)
toolMenu.querySelector('summary').setAttribute('aria-label','切换安装工具')
function setPanel(open){
 facets.classList.toggle('expanded',open)
 more.setAttribute('aria-expanded',String(open))
}
function closeMenus(){toolMenu.open=false;setPanel(false)}
document.addEventListener('click',e=>{
 if(!toolMenu.contains(e.target))toolMenu.open=false
 if(!facets.contains(e.target)&&!more.contains(e.target))setPanel(false)
})
document.addEventListener('keydown',e=>{
 if(e.key==='Escape'&&!modal.open){
  if(toolMenu.open)toolMenu.querySelector('summary').focus()
  if(facets.classList.contains('expanded'))more.focus()
  closeMenus()
 }
})
const resetButton=btn('重置筛选',reset,'reset-filters')
const toolbar=div('toolbar',filter,more,facets,toolMenu)
filter.setAttribute('aria-label','按场景筛选，可横向滚动')
filter.setAttribute('role','group')
const overview=el('main','wrap',toolbar,
 div('spread results',result,div('row',btn('全选结果',()=>{visible.forEach(x=>chosen.add(x));render()},'textlink'),resetButton)),grid)
document.body.prepend(head,hero,overview,bar,modal)
document.body.append(el('footer','wrap spread',txt('','D-Robotics · DevSucceed Skills'),txt('','必装基线依据 always_link 标记'),
 external('构建于 '+time+' UTC · '+catalog.rev.slice(0,8)+' ↗',repo+'/commit/'+catalog.rev)))
let visible=[]
function toolButtons(){
 toolLabel.textContent=state.tool
 toolsBar.replaceChildren(...Object.keys(tools).map(t=>toggle(t,t===state.tool,()=>{
  state.tool=t;toolButtons();batch();toolMenu.open=false;toolMenu.querySelector('summary').focus()
 })))
}
// Keep sticky controls in place but reveal the first match after a deep scroll.
function refreshResults(){render();revealResults()}
function revealResults(){
 if(toolbar.getBoundingClientRect().top<=0)overview.scrollIntoView({block:'start'})
}
function renderFilters(matches){
 views.replaceChildren(...['能力广场','场景合集'].map(v=>toggle(v,v===state.view,()=>{
  state.view=v;render();views.querySelector('[aria-pressed=true]').focus()
 },'tab')))
 const counts=new Map()
 for(const x of matches)counts.set(x.flow,(counts.get(x.flow)||0)+1)
 const totals=[matches.length,matches.filter(x=>x.baseline).length,...groups.map(f=>counts.get(f)||0)]
 filter.replaceChildren(...['全部','必装基线',...groups].map((label,i)=>{
  const value=i?label:''
  const choice=toggle(label,state.type===value,()=>{
   state.type=value;refreshResults();filter.querySelector('[aria-pressed=true]').focus({preventScroll:true})
  })
  choice.append(txt('number',String(totals[i])))
  return choice
 }))
 const active=filter.querySelector('[aria-pressed=true]')
 if(active.offsetLeft<filter.scrollLeft||active.offsetLeft+active.offsetWidth>filter.scrollLeft+filter.clientWidth){
  filter.scrollLeft=active.offsetLeft-(filter.clientWidth-active.offsetWidth)/2
 }
}
function reset(){
 Object.assign(state,defaults)
 search.value=cat.value=board.value=sort.value=''
 closeMenus();render();focusSearch()
}
const summaries={
 'dev-progress-tracker':'把零散进展整理成周报，汇总活动投入与人时，跟踪待办和逾期事项。',
 'dev-rdk-doc-jira-helper':'把手册报错、截图和反馈整理成 Jira 工单，查重并生成本地复查页，审核后再提单。',
 'dev-rdk-router':'根据 RDK 问题选择排障路径，定位设备、模型部署与开发文档中的相关线索。'
}
function card(x){
 const pick=el('input')
 pick.type='checkbox';pick.checked=chosen.has(x)
 pick.setAttribute('aria-label','选择 '+x.title)
 const name=btn(x.title,()=>detail(x),'name')
 name.title=x.title
 const title=el('h3','row',name)
 if(x.baseline)title.append(txt('pill required','必装'))
 const slug=txt('mono',x.name)
 slug.title=x.name
 const tags=div('names')
 for(const tag of x.tags.slice(0,3)){
  const chip=btn(tag,()=>{
   const terms=new Set(state.query.toLowerCase().split(/\s+/))
   if(!tag.toLowerCase().split(/\s+/).every(q=>terms.has(q))){
    search.value=state.query=[state.query.trim(),tag].filter(Boolean).join(' ')
   }
   closeMenus();render();focusSearch()
  },'pill')
  chip.title='筛选 '+tag
  tags.append(chip)
 }
 if(x.tags.length>3){
  const moreTags=btn('+'+(x.tags.length-3),()=>detail(x),'pill extra')
  moreTags.title=x.tags.slice(3).join('、')
  tags.append(moreTags)
 }
 const trail=div('trail',glyph('down'),txt('',x.downloads+' 次下载'))
 trail.title=version(x)
 const c=el('article','card',div('headrow',icon(x),div('heading',title,slug),pick),
 el('p','desc',Object.hasOwn(summaries,x.name)?summaries[x.name]:x.description),tags,
 div('meta',trail,credit(x)),
 div('actions',btn('查看详情',()=>detail(x),'textlink'),download(x),btn('复制安装命令',()=>command([x],true),'primary')))
 c.querySelector('.actions .textlink').append(glyph('arrow'))
 c.querySelector('.primary').prepend(glyph('copy'))
 c.classList.toggle('selected',pick.checked)
 pick.addEventListener('change',()=>{if(pick.checked)chosen.add(x);else chosen.delete(x);c.classList.toggle('selected',pick.checked);batch()})
 return c
}
function batch(){
 bar.hidden=!chosen.size
 bar.replaceChildren(div('wrap spread',div('chosen',txt('','已选 '+chosen.size+' 项'),...Array.from(chosen,x=>btn(x.title+' ×',()=>{chosen.delete(x);render()},'remove'))),div('row',btn('清空',()=>{chosen.clear();render()},'reset'),btn('批量安装 · '+state.tool,()=>command([...chosen]),'primary'))))
}
function searchable(x){
 return [x.name,x.title,x.file,x.category,category(x),x.description,x.flow,x.baseline?'必装基线':'',
  Object.hasOwn(summaries,x.name)?summaries[x.name]:'',...x.tags,...x.platform,
  ...[...x.authors,...x.contributors,...x.maintainers].flatMap(a=>[a.name,a.handle?'@'+a.handle:''])].join(' ').toLowerCase()
}
const index=new Map(items.map(x=>[x,searchable(x)]))
function syncControls(){
 resetButton.hidden=Object.keys(defaults).every(key=>state[key]===defaults[key])
 more.classList.toggle('active',!!(state.cat||state.board||state.sort||state.density==='list'))
 grid.classList.toggle('list-mode',state.density==='list')
 for(const b of density.children)b.setAttribute('aria-pressed',String(state.density===b.value))
 syncURL()
}
function render(){
 const terms=state.query.toLowerCase().trim().split(/\s+/).filter(Boolean)
 const matches=items.filter(x=>(!state.cat||x.category===state.cat)&&(!state.board||x.platform.includes(state.board))
  &&terms.every(q=>(index.get(x)??searchable(x)).includes(q)))
 renderFilters(matches)
 visible=matches.filter(x=>!state.type||(state.type==='必装基线'?x.baseline:state.type===x.flow))
 if(state.sort)visible.sort(compare[state.sort])
 result.textContent='找到 '+visible.length+' / '+items.length+' 项能力'
 syncControls()
 grid.replaceChildren()
 if(!visible.length)grid.append(div('empty',el('h3','','没有匹配的能力'),btn('清除筛选条件',reset,'outline')))
 else if(state.view==='能力广场')grid.append(...visible.map(card))
 else{
  const flows=new Map()
  for(const x of visible){
   if(!flows.has(x.flow))flows.set(x.flow,[])
   flows.get(x.flow).push(x)
  }
  for(const [f,list] of flows)grid.append(el('section','flow',el('h2','',f,txt('number',String(list.length))),
   div('flow-grid',...list.map(card))))
 }
 batch()
}
closeMenus();toolButtons();render()
