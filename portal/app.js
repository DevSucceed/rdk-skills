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
const state={view:'能力广场',type:'',query:'',tool:'Codex'}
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
 const type=x.name==='dev-rdk-router'?'route':x.name==='dev-progress-tracker'?'tasks':'cube'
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
function detail(x){
 const raw=el('details','raw',el('summary','','完整原文 · 含文件头'),el('pre','',x.text))
 show(x.title,'drawer',div('spread',txt('mono',x.name),source(x)),credit(x,true),el('p','lead',x.description),
 div('names',...x.tags.map(badge)),div('warn','使用边界 · 只下载文件。使用前检查权限并配置自己的资源目标，避免直接调用原文中的示例命令。'),
 el('h3','','使用示例 · Prompt'),el('blockquote','',x.prompt),verify(x),
 div('row',btn('复制安装命令',()=>command([x],true),'primary'),download(x)),
 el('h3','','文件与版本'),el('p','mono',x.file),el('p','mono','SHA-256  '+x.sha),
 div('names',badge(x.flow),badge(category(x)),...x.platform.map(badge),badge(x.downloads+' 次下载')),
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
search.addEventListener('input',()=>{state.query=search.value;render()})
document.addEventListener('keydown',e=>{
 if(e.key==='/'&&!e.metaKey&&!e.ctrlKey&&!modal.open&&document.activeElement!==search){
  e.preventDefault();search.focus()
 }
})
const hot=div('hot',txt('','热门搜索'),...['周报','排障','Model Zoo','人时'].map(q=>btn(q,()=>{
 state.type='';search.value=state.query=q;renderFilters();render();search.focus()
})))
const hero=el('section','hero',waves(),div('wrap center',
 el('h1','','RDK Skills 能力广场'),
 div('search',glyph('search'),search,el('kbd','','/')),hot,
 div('stats',stat(items.length,'全部能力'),stat(baseCount,'必装基线'),stat(catalog.totalDownloads,'累计下载')),
 div('metric',...(catalog.preview?[txt('preview','本地预览')]:[]),txt('','GitHub Release 下载次数 · 构建时快照'),txt('','Raw 下载不计数'))))
const filter=div('filters'),toolsBar=div('picks'),grid=div('grid'),bar=div('batch'),result=el('output','count')
const overview=el('main','wrap',div('toolbar spread',filter,div('toolrow',glyph('command'),txt('key','安装至'),toolsBar)),
 div('spread results',result,btn('全选结果',()=>{visible.forEach(x=>chosen.add(x));render()},'textlink')),grid)
document.body.prepend(head,hero,overview,bar,modal)
document.body.append(el('footer','wrap spread',txt('','D-Robotics · DevSucceed Skills'),txt('','必装基线依据 always_link 标记'),
 external('构建于 '+time+' UTC · '+catalog.rev.slice(0,8)+' ↗',repo+'/commit/'+catalog.rev)))
let visible=[]
function toolButtons(){
 toolsBar.replaceChildren(...Object.keys(tools).map(t=>toggle(t,t===state.tool,()=>{
  state.tool=t;toolButtons();batch();toolsBar.querySelector('[aria-pressed=true]').focus()
 })))
}
function renderFilters(){
 views.replaceChildren(...['能力广场','场景合集'].map(v=>toggle(v,v===state.view,()=>{
  state.view=v;renderFilters();render();views.querySelector('[aria-pressed=true]').focus()
 },'tab')))
 filter.replaceChildren(...['全部','必装基线',...groups].map((label,i)=>{
  const value=i?label:''
  return toggle(label,state.type===value,()=>{
   state.type=value;renderFilters();render();filter.querySelector('[aria-pressed=true]').focus()
  })
 }))
}
function reset(){
 search.value=state.query=state.type=''
 renderFilters();render();search.focus()
}
const summaries={
 'dev-progress-tracker':'把零散进展整理成周报，汇总活动投入与人时，跟踪待办和逾期事项。',
 'dev-rdk-router':'根据 RDK 问题选择排障路径，定位设备、模型部署与开发文档中的相关线索。'
}
function card(x){
 const pick=el('input')
 pick.type='checkbox';pick.checked=chosen.has(x)
 pick.setAttribute('aria-label','选择 '+x.title)
 const title=el('h3','row',btn(x.title,()=>detail(x),'name'))
 if(x.baseline)title.append(txt('pill required','必装'))
 const c=el('article','card',div('headrow',icon(x),div('heading',title,txt('mono',x.name)),pick),
 el('p','desc',Object.hasOwn(summaries,x.name)?summaries[x.name]:x.description),
 div('names',...x.tags.map(badge)),
 div('trail spread',div('row',glyph('down'),txt('',x.downloads+' 次下载')),txt('mono',x.source==='raw'?'Raw · '+catalog.rev.slice(0,8):'Release · '+x.sha.slice(0,8))),
 credit(x),div('actions',btn('查看详情',()=>detail(x),'textlink'),download(x),btn('复制安装命令',()=>command([x],true),'primary')))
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
function render(){
 const terms=state.query.toLowerCase().trim().split(/\s+/)
 visible=items.filter(x=>(!state.type||(state.type==='必装基线'?x.baseline:state.type===x.flow))&&terms.every(q=>[x.name,x.title,x.file,x.category,category(x),x.description,x.flow,x.baseline?'必装基线':'',Object.hasOwn(summaries,x.name)?summaries[x.name]:'',...x.tags,...x.platform,...[...x.authors,...x.contributors,...x.maintainers].flatMap(a=>[a.name,a.handle?'@'+a.handle:''])].join(' ').toLowerCase().includes(q)))
 result.textContent='找到 '+visible.length+' 项能力'
 grid.replaceChildren()
 if(!visible.length)grid.append(div('empty',el('h3','','没有匹配的能力'),btn('清除筛选条件',reset,'outline')))
 else if(state.view==='能力广场')grid.append(...visible.map(card))
 else for(const f of new Set(visible.map(x=>x.flow))){
  const list=visible.filter(x=>x.flow===f)
  grid.append(el('section','flow',el('h2','',f+'  ·  '+list.length),...list.map(card)))
 }
 batch()
}
toolButtons();renderFilters();render()
