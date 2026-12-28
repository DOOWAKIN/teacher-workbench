const state = {
  tab: 'dashboard', classes: [], rooms: [], selectedClass: null, selectedRoom: null,
  hwDetail: null, examDetail: null, lessonTimer: null, examView: 'bank'
};
const TABS = {dashboard:renderDashboard, classes:renderClasses, seating:renderSeating, iplan:renderIplan, lesson:renderLesson, homework:renderHomework, exam:renderExam, system:renderSystem};
const TAB_TITLES = {dashboard:'工作台首页',classes:'班级与名单',seating:'座位排布',iplan:'IP 排布核对',lesson:'课堂签到',homework:'作业管理',exam:'题库与考试',system:'备份与设置'};

async function boot() {
  hydrateIcons();
  try { await api('/api/v1/auth/me'); showApp(); }
  catch { $('#loginPage').style.display='grid'; $('#loginView').style.display='block'; }
}
function showApp() {
  $('#loginPage').style.display='none'; $('#loginView').style.display='none'; $('#appView').style.display='block';
  refreshBasics().then(()=>switchTab(state.tab));
}
$('#loginBtn').onclick = async () => {
  const btn=$('#loginBtn');btn.disabled=true;btn.textContent='正在登录…';
  try { await api('/api/v1/auth/login', {method:'POST',json:{username:$('#loginUser').value,password:$('#loginPass').value}}); showApp(); }
  catch(e){toast(e.message,'error');}
  finally{btn.disabled=false;btn.innerHTML=`登录工作台 ${icon('arrow')}`;}
};
$('#loginPass').addEventListener('keydown',e=>{if(e.key==='Enter')$('#loginBtn').click();});
$('#logoutBtn').onclick=async()=>{if(await confirmDialog('退出后需要重新输入教师账号和密码。','退出教师端')){await api('/api/v1/auth/logout',{method:'POST'});location.reload();}};
$$('.nav-btn[data-tab]').forEach(b=>b.onclick=()=>switchTab(b.dataset.tab));
$('#mobileMenuBtn').onclick=()=>document.body.classList.toggle('menu-open');
$('#sidebarBackdrop').onclick=()=>document.body.classList.remove('menu-open');

async function refreshBasics(){
  const [classes,rooms]=await Promise.all([api('/api/v1/teacher/classes'),api('/api/v1/teacher/rooms')]);
  state.classes=classes;state.rooms=rooms;
  if(!state.selectedClass||!classes.some(c=>c.id===state.selectedClass))state.selectedClass=classes[0]?.id||null;
  if(!state.selectedRoom||!rooms.some(r=>r.id===state.selectedRoom))state.selectedRoom=rooms[0]?.id||null;
}
async function switchTab(tab){
  if(state.lessonTimer){clearInterval(state.lessonTimer);state.lessonTimer=null;}
  document.body.classList.remove('menu-open');
  if(tab==='__external__'){state.tab=tab;return;}
  state.tab=tab;
  window.scrollTo(0,0);
  $$('.nav-btn').forEach(b=>b.classList.toggle('active',b.dataset.tab===tab));
  $('#topbarTitle').textContent=TAB_TITLES[tab]||'扩展模块';
  const content=$('#content');content.classList.remove('page-enter');content.innerHTML=skeletonPage();
  try{
    await TABS[tab]();
    window.scrollTo(0,0);
    requestAnimationFrame(()=>{window.scrollTo(0,0);content.classList.add('page-enter');setTimeout(()=>content.classList.remove('page-enter'),550);});
  }catch(e){
    content.innerHTML=`${pageHeader('ERROR','页面暂时无法加载','请检查服务状态后重试。')}<div class="section-card">${emptyState('加载失败',e.message,'<button class="btn primary" onclick="switchTab(state.tab)">重新加载</button>')}</div>`;
    toast(e.message,'error');
  }
}
function classOptions(selected){return state.classes.map(c=>`<option value="${c.id}" ${c.id===selected?'selected':''}>${esc(c.name)}（${c.student_count}人）</option>`).join('');}
function roomOptions(selected){return state.rooms.map(r=>`<option value="${r.id}" ${r.id===selected?'selected':''}>${esc(r.name)}（${r.rows}×${r.cols}）</option>`).join('');}
function needRoomAndClass(){return state.classes.length&&state.rooms.length;}
function roomMiniPreview(room){
  const disabled=new Set(room.disabled||[]),corridors=new Set(room.corridors||[]);let cells='';
  for(let r=1;r<=room.rows;r++)for(let c=1;c<=room.cols;c++){
    cells+=`<i class="${disabled.has(`${r},${c}`)?'mini-disabled':''}"></i>`;
    if(corridors.has(c))cells+='<i class="mini-corridor"></i>';
  }
  return `<div class="room-mini-grid" style="grid-template-columns:repeat(${room.cols+corridors.size},minmax(3px,1fr))" aria-hidden="true">${cells}</div>`;
}
function roomMiniFloor(room){const podium='<span>讲台</span>',preview=roomMiniPreview(room);return `<div class="room-mini-floor">${room.podium_position==='bottom'?preview+podium:podium+preview}</div>`;}
function roomDirectoryHtml(){
  return `<section class="section-card room-directory" id="roomDirectory">${sectionHead('我的教室',`${state.rooms.length} 间已建教室 · 点击卡片，在下方查看座位图并拖拽学生`,'seat')}<div class="room-card-grid">${state.rooms.map(room=>`<button class="room-card ${room.id===state.selectedRoom?'selected':''}" data-open-room="${room.id}" ${room.id===state.selectedRoom?'aria-current="true"':''}><div class="room-card-head"><span class="room-card-icon">${icon('seat')}</span><span><b>${esc(room.name)}</b><small>${room.rows} 行 × ${room.cols} 列 · ${room.rows*room.cols-(room.disabled||[]).length} 个可用座位</small></span>${room.id===state.selectedRoom?'<span class="badge blue">当前</span>':''}</div>${roomMiniFloor(room)}<div class="room-card-foot"><span>${(room.corridors||[]).length} 条走廊${room.active_plan_id?' · 已配置 IP':''}</span><b>打开排座 ${icon('arrow')}</b></div></button>`).join('')}</div></section>`;
}
function bindRoomCards(){
  $$('[data-open-room]').forEach(card=>card.onclick=async()=>{state.selectedRoom=Number(card.dataset.openRoom);await renderSeating();requestAnimationFrame(()=>$('#seatingWorkspace')?.scrollIntoView({behavior:'smooth',block:'start'}));});
}
function selectedClass(){return state.classes.find(c=>c.id===state.selectedClass);}
function sectionHead(title,desc,iconName='dashboard',action=''){return `<div class="section-head"><div><h2>${esc(title)}</h2><p>${esc(desc)}</p></div>${action||`<span class="head-icon">${icon(iconName)}</span>`}</div>`;}
function showModal(key,html,wide=false){
  document.querySelector(`.modal-layer[data-modal="${key}"]`)?.remove();
  const layer=document.createElement('div');layer.className='modal-layer';layer.dataset.modal=key;
  layer.innerHTML=`<div class="modal-card ${wide?'wide-modal':''}" role="dialog" aria-modal="true">${html}</div>`;
  layer.addEventListener('click',e=>{if(e.target===layer||e.target.closest('[data-close-modal]'))layer.remove();});
  document.body.appendChild(layer);return layer;
}
function modalHeader(title,desc=''){return `<div class="modal-head"><div><h2>${esc(title)}</h2>${desc?`<p class="subtle" style="margin:3px 0 0">${esc(desc)}</p>`:''}</div><button class="icon-btn" data-close-modal aria-label="关闭">${icon('close')}</button></div>`;}

async function renderDashboard(){
  const d=await api('/api/v1/teacher/dashboard');
  const hour=new Date().getHours(),greeting=hour<11?'早上好':hour<14?'中午好':hour<18?'下午好':'晚上好';
  $('#lessonNavDot').hidden=!d.active_lesson;
  $('#content').innerHTML=`
    <section class="dashboard-welcome"><div><span class="eyebrow">TEACHER WORKSPACE</span><h1>${greeting}，老师</h1><p>今天的课堂从清晰的准备开始。名单、座位与 IP 方案就绪后，即可一键发起签到。</p><div class="welcome-actions"><button class="btn" onclick="switchTab('lesson')">${icon('play')}开始课堂签到</button><button class="btn ghost" onclick="switchTab('seating')">${icon('seat')}查看座位图</button></div></div></section>
    <div class="metric-grid">${metricCard('班级总数',d.classes,'个教学班级','class','blue')}${metricCard('学生总数',d.students,'名学生已录入','users','green')}${metricCard('已发布作业',d.homeworks,'份课堂作业','homework','purple')}${metricCard('已创建考试',d.exams,'场考试与测验','exam','amber')}</div>
    ${d.trial_plan_id?`<div class="notice warning">${icon('info')}<div><b>座位核对模式正在进行</b>学生电脑目前只显示临时座位号，不能签到。请完成核对后应用正式方案或结束核对。<div class="btn-row"><button class="btn small" onclick="switchTab('iplan')">前往处理 ${icon('arrow')}</button></div></div></div>`:''}
    ${d.active_lesson?`<section class="active-lesson-banner"><div><span class="live-label">LESSON IN PROGRESS</span><h2>${esc(d.active_lesson.title)}</h2><p>当前状态：${esc(d.active_lesson.status)} · 座位与签到数据正在实时更新</p></div><button class="btn primary large" onclick="switchTab('lesson')">进入课堂 ${icon('arrow')}</button></section>`:''}
    <div class="grid-2">
      <section class="section-card">${sectionHead('常用操作','按课堂流程快速进入对应功能','magic')}<div class="quick-grid">
        ${quickAction('classes','class','导入学生','创建班级与名单')}${quickAction('seating','seat','安排座位','拖拽或自动排座')}${quickAction('homework','homework','发布作业','附件与提交规则')}${quickAction('exam','exam','创建考试','题库选题与组卷')}
      </div></section>
      <section class="section-card">${sectionHead('课前准备清单','按顺序完成即可开始上课','checkin')}<ol class="process-list"><li><b>班级名单</b><span>创建班级并导入学生</span></li><li><b>座位绑定</b><span>自动排座或拖动学生入座</span></li><li><b>IP 核对</b><span>试用核对后启用正式方案</span></li><li><b>开始签到</b><span>创建课次并投影六位口令</span></li></ol></section>
    </div>
    <section class="section-card">${sectionHead('系统模块','所有核心模块均在本机运行','settings')}<div class="module-chips" id="moduleChips"><span class="subtle">正在读取模块状态…</span></div></section>`;
  api('/api/v1/teacher/modules').then(m=>{const box=$('#moduleChips');if(box)box.innerHTML=m.map(x=>`<span class="module-chip">${esc(x.name)} · ${esc(x.version)}</span>`).join('');});
}
function quickAction(tab,iconName,title,desc){return `<button class="quick-action" onclick="switchTab('${tab}')"><i>${icon(iconName)}</i><span><b>${title}</b><small>${desc}</small></span>${icon('chevron')}</button>`;}

async function renderClasses(){
  const total=state.classes.reduce((n,c)=>n+c.student_count,0);
  $('#content').innerHTML=`${pageHeader('CLASS & ROSTER','班级与名单','管理教学班级和学生名单。姓名在同一班级内不可重复。',`<button class="btn" id="downloadRosterTemplate">${icon('download')}下载模板</button><button class="btn primary" id="focusNewClass">${icon('plus')}新建班级</button>`)}
  <div class="metric-grid">${metricCard('教学班级',state.classes.length,'个班级','class','blue')}${metricCard('学生总数',total,'名学生','users','green')}${metricCard('当前班级',selectedClass()?.student_count||0,selectedClass()?.name||'尚未选择','users','purple')}${metricCard('名单格式','XLSX','同时支持 CSV 文件','homework','amber')}</div>
  <div class="roster-layout">
    <aside>
      <section class="section-card">${sectionHead('我的班级','点击班级查看名单','class')}<div class="class-list">${state.classes.map(c=>`<button class="class-item ${c.id===state.selectedClass?'active':''}" data-select-class="${c.id}"><span class="class-avatar">${esc(c.name.slice(0,1))}</span><span><b>${esc(c.name)}</b><small>${c.student_count} 名学生</small></span>${icon('chevron')}</button>`).join('')||'<span class="subtle">尚未创建班级</span>'}</div></section>
      <section class="section-card">${sectionHead('新建班级','例如：七年级 1 班','plus')}<div class="field"><span>班级名称</span><input id="newClassName" placeholder="输入班级名称"></div><button class="btn primary wide" id="createClassBtn" style="margin-top:12px">${icon('plus')}创建班级</button></section>
      <section class="section-card">${sectionHead('批量导入','支持两列名单或仅姓名一列','upload')}<div class="field"><span>导入到班级</span><select id="importClassSel">${classOptions(state.selectedClass)}</select></div><div class="drop-file" style="margin-top:10px">选择 .xlsx 或 .csv 名单文件<input type="file" id="studentFile" accept=".xlsx,.csv"></div><button class="btn primary wide" id="importStudentBtn" style="margin-top:10px">${icon('upload')}上传并导入</button></section>
    </aside>
    <section class="section-card">${sectionHead('班级学生','可搜索、添加、导出或删除学生','users',`<a class="btn small" id="exportStudentsBtn" href="#">${icon('download')}导出名单</a>`)}
      <div class="roster-toolbar"><div class="field"><span>搜索学生</span><input id="rosterSearch" placeholder="输入姓名快速查找"></div><div class="field"><span>手动添加学生</span><input id="newStudentName" placeholder="输入学生姓名"></div><button class="btn primary" id="addStudentBtn">${icon('plus')}添加学生</button></div>
      <div id="studentListBox"></div>
    </section>
  </div>`;
  $('#downloadRosterTemplate').onclick=()=>downloadUrl('/api/v1/teacher/templates/students.xlsx');
  $('#focusNewClass').onclick=()=>{$('#newClassName').focus();$('#newClassName').scrollIntoView({behavior:'smooth',block:'center'});};
  $('#createClassBtn').onclick=async()=>{const c=await run(()=>api('/api/v1/teacher/classes',{method:'POST',json:{name:$('#newClassName').value}}),'班级已创建');state.selectedClass=c.id;await refreshBasics();renderClasses();};
  $$('[data-select-class]').forEach(b=>b.onclick=()=>{state.selectedClass=Number(b.dataset.selectClass);renderClasses();});
  $('#importStudentBtn').onclick=async()=>{const f=$('#studentFile').files[0];if(!f)return toast('请选择名单文件','error');const fd=new FormData();fd.append('files',f);await run(()=>api(`/api/v1/teacher/classes/${$('#importClassSel').value}/import`,{method:'POST',body:fd}),'名单导入完成');await refreshBasics();renderClasses();};
  $('#addStudentBtn').onclick=async()=>{if(!state.selectedClass)return toast('请先创建班级','error');await run(()=>api(`/api/v1/teacher/classes/${state.selectedClass}/students`,{method:'POST',json:{name:$('#newStudentName').value}}),'学生已添加');await refreshBasics();renderClasses();};
  $('#rosterSearch').oninput=e=>{$$('.student-roster-card').forEach(card=>card.style.display=!e.target.value.trim()||card.dataset.name.includes(e.target.value.trim())?'flex':'none');};
  renderClassStudents();
}
async function renderClassStudents(){
  if(!state.selectedClass){$('#studentListBox').innerHTML=emptyState('还没有班级','请先在左侧创建班级，再添加或导入学生。');return;}
  $('#exportStudentsBtn').href=`/api/v1/teacher/classes/${state.selectedClass}/export`;
  try{const list=await api(`/api/v1/teacher/classes/${state.selectedClass}/students`);renderStudentTable(list);}
  catch(e){$('#studentListBox').innerHTML=emptyState('名单读取失败',e.message);}
}
function renderStudentTable(students){
  $('#studentListBox').innerHTML=students.length?`<div class="student-grid">${students.map((s,i)=>`<article class="student-roster-card" data-name="${esc(s.name)}"><span class="mini-avatar">${avatarText(s.name)}</span><span><b>${esc(s.name)}</b><small>序号 ${String(i+1).padStart(2,'0')} · ID ${s.id}</small></span><button data-del-stu="${s.id}" aria-label="删除 ${esc(s.name)}">×</button></article>`).join('')}</div>`:emptyState('这个班级还没有学生','使用左侧批量导入，或在上方手动添加学生。');
  $$('[data-del-stu]').forEach(b=>b.onclick=async()=>{if(await confirmDialog('删除后不可恢复；有历史作业或答卷的学生会被系统阻止删除。','删除该学生')){await run(()=>api('/api/v1/teacher/students/'+b.dataset.delStu,{method:'DELETE'}),'已删除');await refreshBasics();renderClasses();}});
}

async function renderSeating(){
  if(!state.rooms.length){
    $('#content').innerHTML=`${pageHeader('SEATING PLAN','座位排布','先创建班级与教室布局，再让学生姓名出现在对应座位上。')}
    <div class="seating-empty-grid"><section class="section-card">${sectionHead('创建教室布局','行、列和走廊会实时生成机房平面图','seat')}${roomFormHtml()}<button class="btn primary wide" onclick="saveRoom(false)">${icon('magic')}生成可视化座位图</button></section>
    <section class="section-card">${sectionHead('完成排座的四个步骤','建议按顺序准备','checkin')}<ol class="guide-steps"><li><b>创建班级并导入名单</b><span>学生姓名将出现在待分配区</span></li><li><b>设置行列与走廊</b><span>可设置多个走廊和不可用空位</span></li><li><b>自动排座或拖动学生</b><span>拖到已占座位会交换位置</span></li><li><b>配置固定 IP</b><span>学生机自动识别座位和姓名</span></li></ol></section></div>`;return;
  }
  if(!state.classes.length){
    $('#content').innerHTML=`${pageHeader('SEATING WORKSPACE','座位排布','已建教室如下；创建班级并导入名单后即可拖拽排座。',`<button class="btn" onclick="showRoomEditor()">${icon('plus')}新建布局</button>`)}${roomDirectoryHtml()}<section class="section-card">${emptyState('请先创建班级并导入学生','学生名单会显示在待分配区，然后可以拖入任意教室的座位。','<button class="btn primary" onclick="switchTab(\'classes\')">前往班级与名单</button>')}</section>`;
    bindRoomCards();return;
  }
  if(!state.classes.length){
    $('#content').innerHTML=`${pageHeader('SEATING WORKSPACE','座位排布','已建教室如下；创建班级并导入名单后即可拖拽排座。',`<button class="btn" onclick="showRoomEditor()">${icon('plus')}新建布局</button>`)}${roomDirectoryHtml()}<section class="section-card">${emptyState('请先创建班级并导入学生','学生名单会显示在待分配区，然后可以拖入任意教室的座位。','<button class="btn primary" onclick="switchTab(\'classes\')">前往班级与名单</button>')}</section>`;
    bindRoomCards();return;
  }
  const data=await api(`/api/v1/teacher/seating?class_id=${state.selectedClass}&room_id=${state.selectedRoom}`);
  const roomSeats=await api(`/api/v1/teacher/rooms/${state.selectedRoom}/seats`);
  const byPos=seatKeyById(data.assignments),disabledSet=new Set((data.room.disabled||[]).map(String));
  const totalSeats=roomSeats.filter(s=>!disabledSet.has(`${s.row_no},${s.col_no}`)).length;
  const assigned=data.assignments.length,pending=data.pending_students.length;
  $('#content').innerHTML=`${pageHeader('SEATING WORKSPACE','座位排布','先在“我的教室”中选择教室，再在下方拖拽学生；拖到已占用座位会交换。',`<button class="btn" onclick="showRoomEditor()">${icon('plus')}新建布局</button><button class="btn primary" id="autoSeatBtnHero">${icon('magic')}自动排座</button>`)}
  ${roomDirectoryHtml()}<div id="seatingWorkspace" class="seating-workspace-anchor">
  <section class="seating-toolbar"><div class="field"><span>当前班级</span><select id="seatClassSel">${classOptions(state.selectedClass)}</select></div><div class="field"><span>教室平面图</span><select id="seatRoomSel">${roomOptions(state.selectedRoom)}</select></div><div class="toolbar-stats"><div><b>${totalSeats}</b><span>可用座位</span></div><div class="ok"><b>${assigned}</b><span>已入座</span></div><div class="warn"><b>${pending}</b><span>待分配</span></div><div><b>${(data.room.corridors||[]).length}</b><span>纵向通道</span></div></div></section>
  <div class="seating-workspace"><section class="section-card floor-card"><div class="floor-head"><div><h2>${esc(data.room.name)} · 机房平面图</h2><p>${data.room.podium_position==='bottom'?'讲台位于下方':'讲台位于上方'} · 行列编号与 IP 排布使用同一坐标</p></div><div class="floor-tools"><label class="podium-position-control">讲台位置<select id="seatPodiumSel"><option value="top" ${data.room.podium_position==='bottom'?'':'selected'}>教室上方</option><option value="bottom" ${data.room.podium_position==='bottom'?'selected':''}>教室下方</option></select></label><div class="legend"><span><i class="lg-empty"></i>空座位</span><span><i class="lg-full"></i>已安排</span><span><i class="lg-aisle"></i>走廊</span></div></div></div><div class="floor-scroll" id="seatGridBox">${seatGrid(data.room,byPos,(r,c,a)=>{
    if(disabledSet.has(`${r},${c}`))return `<div class="disabled-inner"><span>不可用</span></div>`;
    if(!a)return `<div class="seat-empty"><span class="seat-plus">＋</span><span>空座位</span><small>${r}-${c}</small></div>`;
    return `<div class="seat-card occupied" data-drag-student="${a.student_id}" draggable="true" title="拖动调整座位"><div class="seat-coord">${r}排${c}座</div><div class="seat-avatar">${avatarText(a.student_name)}</div><div class="seat-name">${esc(a.student_name)}</div><button class="seat-remove" data-seat-student="${a.student_id}" title="移回待分配区" aria-label="移回待分配区">×</button></div>`;
  })}</div></section>
  <aside class="section-card pending-dock" id="pendingDrop"><div class="dock-head"><div><span class="eyebrow">PENDING</span><h3>待分配学生</h3></div><span class="dock-count">${pending}</span></div><p class="dock-hint">拖入左侧座位，或从座位拖回这里。</p><div class="dock-search"><input id="pendingSearch" placeholder="搜索待分配学生"></div><div class="modern-pending">${data.pending_students.map((s,i)=>`<div class="pending-card" draggable="true" data-drag-student="${s.id}" style="animation-delay:${Math.min(i*25,350)}ms"><span class="pending-avatar">${avatarText(s.name)}</span><span class="pending-name">${esc(s.name)}</span><span class="drag-handle">⠿</span></div>`).join('')||`<div class="pending-empty"><div class="pending-empty-icon">✓</div><b>全部已安排</b><span>本班学生都有固定座位</span></div>`}</div><div class="dock-foot"><b>交换与解绑</b>拖到有人的座位会交换位置；点击座位右上角 × 也可移回本区。</div></aside></div></div>`;
  $$('#seatGridBox .grid-cell').forEach(cell=>{cell.dataset.dropZone='seat';const s=roomSeats.find(x=>x.row_no==cell.dataset.row&&x.col_no==cell.dataset.col);cell.dataset.seatId=s?s.id:'';cell.classList.toggle('is-disabled',disabledSet.has(`${cell.dataset.row},${cell.dataset.col}`));cell.classList.toggle('is-occupied',!!cell.querySelector('.seat-card.occupied'));});
  bindSeatDrag(state.selectedClass,()=>renderSeating());
  bindRoomCards();
  $$('#seatGridBox [data-seat-student]').forEach(b=>b.onclick=async e=>{e.stopPropagation();await run(()=>api('/api/v1/teacher/seating/unassign',{method:'POST',json:{class_id:state.selectedClass,student_id:Number(b.dataset.seatStudent)}}),'已移回待分配区');renderSeating();});
  $('#pendingSearch').oninput=e=>{const kw=e.target.value.trim();$$('.pending-card').forEach(p=>p.style.display=!kw||p.textContent.includes(kw)?'flex':'none');};
  $('#seatClassSel').onchange=e=>{state.selectedClass=Number(e.target.value);renderSeating();};
  $('#seatRoomSel').onchange=e=>{state.selectedRoom=Number(e.target.value);renderSeating();};
  $('#seatPodiumSel').onchange=async e=>{await run(()=>api(`/api/v1/teacher/rooms/${state.selectedRoom}`,{method:'PUT',json:{podium_position:e.target.value}}),'讲台位置已更新');await refreshBasics();renderSeating();};
  $('#autoSeatBtnHero').onclick=async()=>{await run(()=>api('/api/v1/teacher/seating/auto',{method:'POST',json:{class_id:state.selectedClass,room_id:state.selectedRoom}}),'自动排座完成');renderSeating();};
}
function roomFormHtml(prefix='rm'){return `<div class="form-grid"><div class="field" style="grid-column:1/-1"><span>教室名称</span><input id="${prefix}Name" value="计算机教室"></div><div class="field"><span>座位行数</span><input type="number" min="1" max="20" id="${prefix}Rows" value="6"></div><div class="field"><span>每行列数</span><input type="number" min="1" max="20" id="${prefix}Cols" value="6"></div><div class="field"><span>讲台位置</span><select id="${prefix}Podium"><option value="top">教室上方</option><option value="bottom">教室下方</option></select></div><div class="field" style="grid-column:1/-1"><span>走廊位置</span><input id="${prefix}Corr" value="2,4" placeholder="第几列之后，多个用逗号分隔"></div><div class="field" style="grid-column:1/-1"><span>不可用空位（可选）</span><input id="${prefix}Disabled" placeholder="例如 1,1;4,6 表示第1行第1列和第4行第6列"></div></div>`;}
function roomPayload(prefix){return {name:$(`#${prefix}Name`).value,rows:Number($(`#${prefix}Rows`).value),cols:Number($(`#${prefix}Cols`).value),podium_position:$(`#${prefix}Podium`).value,corridors:$(`#${prefix}Corr`).value.split(/[,，]/).map(x=>x.trim()).filter(Boolean).map(Number),disabled:$(`#${prefix}Disabled`).value.split(/[;；]/).map(x=>x.trim()).filter(Boolean)};}
async function saveRoom(){const room=await run(()=>api('/api/v1/teacher/rooms',{method:'POST',json:roomPayload('rm')}),'教室布局已创建');state.selectedRoom=room.id;await refreshBasics();renderSeating();}
function showRoomEditor(){
  showModal('room',`${modalHeader('新建教室布局','设置行列、走廊和不可用座位后生成平面图')} ${roomFormHtml('editRm')}<div class="modal-actions"><button class="btn" data-close-modal>取消</button><button class="btn primary" id="saveEditRoomBtn">${icon('magic')}创建布局</button></div>`);
  $('#saveEditRoomBtn').onclick=async()=>{const r=await run(()=>api('/api/v1/teacher/rooms',{method:'POST',json:roomPayload('editRm')}),'布局已创建');state.selectedRoom=r.id;await refreshBasics();document.querySelector('[data-modal="room"]')?.remove();renderSeating();};
}
function bindSeatDrag(classId,reload){
  let dragged=null;
  const clear=()=>{$$('.grid-cell.drag-over,.pending-dock.drag-over').forEach(el=>el.classList.remove('drag-over'));$$('.dragging').forEach(el=>el.classList.remove('dragging'));};
  $$('[data-drag-student]').forEach(el=>{el.addEventListener('dragstart',e=>{dragged=Number(el.dataset.dragStudent);el.classList.add('dragging');e.dataTransfer.effectAllowed='move';try{e.dataTransfer.setData('text/plain',String(dragged));}catch(_){}});el.addEventListener('dragend',clear);});
  $$('[data-drop-zone]').forEach(el=>{
    el.addEventListener('dragover',e=>{e.preventDefault();e.dataTransfer.dropEffect='move';el.classList.add('drag-over');});
    el.addEventListener('dragleave',e=>{if(!el.contains(e.relatedTarget))el.classList.remove('drag-over');});
    el.addEventListener('drop',async e=>{e.preventDefault();clear();const sid=dragged||Number(e.dataTransfer.getData('text/plain'));if(!sid||!el.dataset.seatId)return;await run(()=>api('/api/v1/teacher/seating/assign',{method:'POST',json:{class_id:classId,student_id:sid,seat_id:Number(el.dataset.seatId),swap:true}}),'座位已调整');reload();});
  });
  const box=$('#pendingDrop');if(box){box.addEventListener('dragover',e=>{e.preventDefault();box.classList.add('drag-over');});box.addEventListener('dragleave',e=>{if(!box.contains(e.relatedTarget))box.classList.remove('drag-over');});box.addEventListener('drop',async e=>{e.preventDefault();clear();const sid=dragged||Number(e.dataTransfer.getData('text/plain'));if(sid){await run(()=>api('/api/v1/teacher/seating/unassign',{method:'POST',json:{class_id:classId,student_id:sid}}),'已移回待分配区');reload();}});}
}

async function renderIplan(){
  if(!state.rooms.length){$('#content').innerHTML=`${pageHeader('IP MAPPING','IP 排布核对','将固定 IP 映射到物理座位。')}<div class="section-card">${emptyState('请先创建教室布局','在座位排布页创建行列后，再配置 IP 网段。','<button class="btn primary" onclick="switchTab(\'seating\')">前往座位排布</button>')}</div>`;return;}
  const plans=await api('/api/v1/teacher/ip-plans');
  $('#content').innerHTML=`${pageHeader('IP MAPPING','IP 排布核对','先保存方案并试用核对，再应用正式方案；学生机将自动识别座位。',`<a class="btn" href="/seat-check" target="_blank">${icon('monitor')}座位核对大屏</a>`)}
  <div class="notice">${icon('info')}<div><b>建议先试用，再正式启用</b>试用时学生电脑只显示大号座位号，方便您在教室中直接观察核对。</div></div>
  <div class="ip-layout"><section class="section-card">${sectionHead('新建排布方案','连续网段可排除教师机、网关等地址','network')}
    <div class="form-grid"><div class="field"><span>教室</span><select id="ipRoomSel">${roomOptions(state.selectedRoom)}</select></div><div class="field"><span>方案名称</span><input id="ipName" value="按行从左到右"></div><div class="field"><span>起始 IP</span><input id="ipStart" value="192.168.1.101"></div><div class="field"><span>结束 IP</span><input id="ipEnd" value="192.168.1.136"></div><div class="field" style="grid-column:1/-1"><span>排除 IP（逗号分隔）</span><input id="ipExclude" placeholder="教师机、网关等地址"></div><div class="field"><span>排布方式</span><select id="ipMethod"><option value="row">按行递增</option><option value="col">按列递增</option><option value="row_snake">按行蛇形</option><option value="col_snake">按列蛇形</option></select></div><div class="field"><span>起始角与方向</span><select id="ipCorner"><option value="top-left">左上角开始</option><option value="top-right">右上角开始</option><option value="bottom-left">左下角开始</option><option value="bottom-right">右下角开始</option></select></div></div>
    <div class="btn-row"><button class="btn" id="previewIpBtn">${icon('eye')}计算预览</button><button class="btn primary" id="saveIpBtn">${icon('plus')}保存方案</button></div>
  </section><section class="section-card">${sectionHead('已保存方案',`${plans.length} 个方案 · 绿色为当前正式方案`,'network',plans.some(p=>p.trial)?'<button class="btn small" onclick="stopTrialIp()">结束试用</button>':'')}
    <div class="plan-list">${plans.map(p=>`<article class="plan-card ${p.active?'active':''} ${p.trial?'trial':''}"><div class="plan-card-head"><h3>${esc(p.name)}</h3>${p.trial?'<span class="badge amber">试用中</span>':p.active?'<span class="badge green">当前正式</span>':'<span class="badge">备选方案</span>'}</div><div class="plan-meta"><span>IP 范围<b>${esc(p.start_ip)} ～ ${esc(p.end_ip)}</b></span><span>排布方式<b>${methodLabel(p.method)} · ${cornerLabel(p.start_corner)}</b></span></div><div class="resource-footer"><span class="subtle" style="margin:0">${p.mappings.length} 条座位映射</span><div class="btn-row" style="margin:0"><button class="btn small" onclick="viewIpPlan(${p.id})">查看</button><button class="btn small" onclick="trialIpPlan(${p.id})">试用</button><button class="btn small primary" onclick="activateIpPlan(${p.id})">应用</button></div></div></article>`).join('')||emptyState('还没有排布方案','在左侧输入 IP 范围并保存第一个方案。')}</div>
  </section></div><div id="ipPreviewBox"></div>`;
  const payload=()=>({room_id:Number($('#ipRoomSel').value),name:$('#ipName').value,start_ip:$('#ipStart').value,end_ip:$('#ipEnd').value,exclude_ips:$('#ipExclude').value,method:$('#ipMethod').value,start_corner:$('#ipCorner').value});
  $('#previewIpBtn').onclick=()=>run(async()=>{const d=await api('/api/v1/teacher/ip-plans/preview',{method:'POST',json:payload()});$('#ipPreviewBox').innerHTML=`<section class="section-card">${sectionHead('映射预览',`共 ${d.mappings.length} 条，以下显示前 ${Math.min(d.mappings.length,24)} 条`,'eye')}<div class="ip-preview-list">${d.mappings.slice(0,24).map(m=>`<div class="ip-map-item">${icon('monitor')}<span>${esc(m.ip)}</span><b>${m.row}排${m.col}座</b></div>`).join('')}</div></section>`;return d;},null);
  $('#saveIpBtn').onclick=()=>run(()=>api('/api/v1/teacher/ip-plans',{method:'POST',json:payload()}),'方案已保存').then(()=>renderIplan());
}
function methodLabel(v){return ({row:'按行',col:'按列',row_snake:'按行蛇形',col_snake:'按列蛇形'})[v]||v;}
function cornerLabel(v){return ({'top-left':'左上','top-right':'右上','bottom-left':'左下','bottom-right':'右下'})[v]||v;}
window.viewIpPlan=async id=>{const p=await api('/api/v1/teacher/ip-plans/'+id);showModal('ip',`${modalHeader(p.name,`共 ${p.mappings.length} 条 IP 与座位映射`)}<div class="ip-preview-list">${p.mappings.map(m=>`<div class="ip-map-item">${icon('monitor')}<span>${esc(m.ip)}</span><b>${m.row_no}排${m.col_no}座</b></div>`).join('')}</div>`,true);};
window.trialIpPlan=async id=>{await run(()=>api(`/api/v1/teacher/ip-plans/${id}/trial`,{method:'POST'}),'已进入试用核对模式');renderIplan();};
window.stopTrialIp=async()=>{await run(()=>api('/api/v1/teacher/ip-plans/stop-trial',{method:'POST'}),'已结束试用核对');renderIplan();};
window.activateIpPlan=async id=>{if(!await confirmDialog('应用后学生机将按此方案识别座位；正在进行的课次会阻止切换。','应用正式 IP 方案'))return;await run(()=>api(`/api/v1/teacher/ip-plans/${id}/activate`,{method:'POST'}),'正式方案已启用');renderIplan();};

async function renderLesson(){
  if(!state.rooms.length||!state.classes.length)await refreshBasics();
  if(!state.rooms.length){$('#content').innerHTML=`${pageHeader('ATTENDANCE','课堂签到','创建课次并查看签到状态。')}<div class="section-card">${emptyState('请先完成课前准备','需要班级、教室布局和正式 IP 方案。','<button class="btn primary" onclick="switchTab(\'seating\')">检查课前准备</button>')}</div>`;return;}
  const lessons=await api('/api/v1/teacher/lessons');
  const active=lessons.find(l=>l.status==='签到中'||l.status==='上课中');
  $('#lessonNavDot').hidden=!active;
  $('#content').innerHTML=`${pageHeader('CLASS ATTENDANCE','课堂签到','固定 IP 自动定位座位；每次课次使用独立口令和座位快照。',`<button class="btn primary" id="openLessonSetup">${icon('play')}开始新课次</button>`)}
  <section class="section-card" id="lessonSetup" ${active?'hidden':''}>${sectionHead('开始新课次','选择班级与教室后生成签到口令','play')}
    <div class="lesson-setup"><div class="field"><span>当堂课班级</span><select id="lessonClassSel">${classOptions(state.selectedClass)}</select></div><div class="field"><span>使用教室</span><select id="lessonRoomSel">${roomOptions(state.selectedRoom)}</select></div><div class="field"><span>课次名称（可留空）</span><input id="lessonTitle" placeholder="自动按班级与时间命名"></div><div class="field"><span>迟到判定（分钟）</span><input type="number" id="lateMinutes" value="10"></div></div><button class="btn primary large" id="startLessonBtn" style="margin-top:14px">${icon('play')}开始课次并开放签到</button>
  </section><div id="activeLessonBox"></div>
  <section class="section-card">${sectionHead('历史课次',`共 ${lessons.length} 次课堂记录`,'clock')}<div class="table-wrap"><table><thead><tr><th>课次</th><th>班级</th><th>开始时间</th><th>状态</th><th>签到情况</th><th>操作</th></tr></thead><tbody>${lessons.map(l=>`<tr><td><b>${esc(l.title)}</b></td><td>${esc(l.class_name)}</td><td>${esc(l.start_at)}</td><td><span class="badge ${l.status==='已结束'?'':'green'}">${esc(l.status)}</span></td><td>实到 ${l.stats.present} / ${l.stats.expected}</td><td><div class="btn-row" style="margin:0"><button class="btn small" onclick="loadLessonDetail(${l.id})">查看</button><a class="btn small" href="/api/v1/teacher/lessons/${l.id}/export">导出</a></div></td></tr>`).join('')||'<tr><td colspan="6" class="empty">还没有课次记录</td></tr>'}</tbody></table></div></section>`;
  $('#openLessonSetup').onclick=()=>{const box=$('#lessonSetup');box.hidden=!box.hidden;if(!box.hidden)box.scrollIntoView({behavior:'smooth',block:'start'});};
  $('#startLessonBtn').onclick=startLesson;
  if(active)loadLessonDetail(active.id);
  state.lessonTimer=setInterval(()=>{const el=$('#lessonDetailContent');if(el&&state.tab==='lesson'&&el.dataset.status!=='已结束')loadLessonDetail(Number(el.dataset.lid),true);},3000);
}
async function startLesson(){
  const body={class_id:Number($('#lessonClassSel').value),room_id:Number($('#lessonRoomSel').value),title:$('#lessonTitle').value,late_after_minutes:Number($('#lateMinutes').value)};
  const r=await run(()=>api('/api/v1/teacher/lessons',{method:'POST',json:body}),'课次已开启');await renderLesson();loadLessonDetail(r.lesson.id);
}
window.startLesson=startLesson;
window.loadLessonDetail=async(lid,silent=false)=>{
  try{
    const d=await api('/api/v1/teacher/lessons/'+lid),byPos=new Map(d.seats.map(s=>[`${s.row_no},${s.col_no}`,s]));
    const rate=d.stats.expected?Math.round(d.stats.present/d.stats.expected*100):0;
    if($('#activeLessonBox'))$('#activeLessonBox').innerHTML=`<section class="section-card"><div class="section-head"><div><span class="live-label">CURRENT LESSON</span><h2>${esc(d.lesson.title)}</h2><p>状态：${esc(d.lesson.status)} · 每 3 秒自动刷新</p></div><div class="btn-row" style="margin:0"><button class="btn small" onclick="lessonStatus(${lid},'签到中')">开放签到</button><button class="btn small" onclick="lessonStatus(${lid},'上课中')">关闭签到</button><button class="btn small danger" onclick="lessonStatus(${lid},'已结束')">结束课次</button><a class="btn small" href="/api/v1/teacher/lessons/${lid}/export">导出</a></div></div>
    ${d.lesson.status==='签到中'?`<div class="lesson-command"><div><span class="eyebrow">CHECK-IN CODE</span><h2>请学生输入签到口令</h2><p>口令可投影到教室大屏；刷新后旧口令立即失效。</p><button class="btn small" style="margin-top:12px" onclick="refreshCommand(${lid})">刷新口令</button></div><div class="command-box">${esc(d.lesson.command)}</div></div>`:''}
    <div class="attendance-summary"><div><span>应到人数</span><b>${d.stats.expected}</b></div><div><span>已签到（含迟到）</span><b style="color:var(--green)">${d.stats.present}</b></div><div><span>未签到</span><b style="color:var(--red)">${d.stats.unsigned}</b></div><div><span>迟到 / 请假</span><b style="color:var(--amber)">${d.stats.迟到||0} / ${d.stats.请假||0}</b></div></div>
    <div class="attendance-rate"><div class="progress-track"><span style="width:${rate}%"></span></div><b>到课率 ${rate}%</b></div>
    <div class="floor-scroll" id="lessonDetailContent" data-lid="${lid}" data-status="${esc(d.lesson.status)}">${seatGrid(d.room,byPos,(r,c,s)=>{
      if(!s)return `<div class="lesson-seat is-empty"><span class="seat-plus">＋</span><b>空座位</b><small>${r}-${c}</small></div>`;
      const a=s.attendance,statusKey=a.status==='已签到'?'present':a.status==='迟到'?'late':a.status==='请假'?'leave':a.status==='缺勤'?'absent':'unsigned',displayName=s.student_name||a.name||'未绑定学生';
      return `<div class="lesson-seat status-${statusKey}"><div class="lesson-seat-top"><span>${r}排${c}座</span><span>${esc(s.ip||'')}</span></div><div class="seat-avatar">${avatarText(displayName)}</div><b class="lesson-name">${esc(displayName)}</b><span class="badge ${a.status==='已签到'?'green':a.status==='迟到'?'amber':a.status==='请假'?'blue':a.status==='缺勤'?'red':''}">${esc(a.status)}</span><small class="lesson-time">${esc(a.checked_at||'尚未签到')}</small>${s.student_id?`<div class="lesson-actions"><button class="btn small" onclick="manualAtt(${lid},${s.student_id},'已签到')">补签</button><button class="btn small" onclick="manualAtt(${lid},${s.student_id},'请假')">请假</button></div>`:''}</div>`;
    })}</div></section>`;
  }catch(e){if(!silent)toast(e.message,'error');}
};
window.lessonStatus=async(lid,status)=>{await run(()=>api(`/api/v1/teacher/lessons/${lid}/status`,{method:'POST',json:{status}}),'课次状态已更新');loadLessonDetail(lid);};
window.refreshCommand=async lid=>{await run(()=>api(`/api/v1/teacher/lessons/${lid}/command`,{method:'POST'}),'口令已刷新');loadLessonDetail(lid);};
window.manualAtt=async(lid,sid,status)=>{await run(()=>api(`/api/v1/teacher/lessons/${lid}/attendance`,{method:'POST',json:{student_id:sid,status}}),'签到记录已修改');loadLessonDetail(lid);};

async function renderHomework(){
  if(!state.classes.length)await refreshBasics();
  const list=await api('/api/v1/teacher/homework'),submitted=list.reduce((n,h)=>n+h.submitted_students,0);
  $('#content').innerHTML=`${pageHeader('ASSIGNMENTS','作业管理','发布附件、设置提交规则，并对学生作业进行评分、评语和退回重做。',`<button class="btn primary" id="toggleHwCreate">${icon('plus')}发布新作业</button>`)}
  <div class="metric-grid">${metricCard('作业总数',list.length,'份已发布作业','homework','blue')}${metricCard('累计提交',submitted,'人次已提交','upload','green')}${metricCard('默认单文件','100 MB','可按作业调整','backup','purple')}${metricCard('提交间隔','30 秒','防止短时间重复提交','clock','amber')}</div>
  <section class="section-card" id="hwCreatePanel" hidden>${sectionHead('发布新作业','文件与提交规则会同时下发到学生端','homework')}
    <div class="form-grid"><div class="field"><span>作业标题</span><input id="hwTitle" placeholder="例如：网络拓扑练习"></div><div class="field"><span>发布班级</span><select id="hwClass">${classOptions(state.selectedClass)}</select></div><div class="field"><span>截止时间</span><input type="datetime-local" id="hwDue"></div></div>
    <div class="field" style="margin-top:12px"><span>作业要求</span><textarea id="hwDesc" placeholder="写明完成内容、命名要求或注意事项"></textarea></div><div class="field" style="margin-top:12px"><span>作业附件（可多选）</span><input type="file" id="hwFiles" multiple></div>
    <details class="advanced-settings"><summary>提交与风控设置</summary><div class="advanced-body"><div class="form-grid"><div class="field"><span>允许格式（逗号分隔）</span><input id="hwExts" value="docx,zip,pdf,png,jpg,py"></div><div class="field"><span>单文件上限（MB）</span><input type="number" id="hwMaxMb" value="100"></div><div class="field"><span>单次最多文件数</span><input type="number" id="hwMaxPer" value="3"></div><div class="field"><span>累计最多文件数</span><input type="number" id="hwMaxTotal" value="5"></div><div class="field"><span>最小提交间隔（秒）</span><input type="number" id="hwInterval" value="30"></div></div><div class="check-row"><label><input type="checkbox" id="hwLate" checked>允许迟交</label><label><input type="checkbox" id="hwRepeat" checked>允许重复提交</label><label><input type="checkbox" id="hwRequire" checked>必须提交文件</label></div></div></details>
    <button class="btn primary" id="createHwBtn">${icon('upload')}确认发布作业</button>
  </section>
  <section class="section-card">${sectionHead('作业列表',`${list.length} 份作业 · 点击卡片进入批改`,'homework')}<div class="resource-grid">${list.map(h=>{
    const cls=state.classes.find(c=>c.name===h.class_name),total=cls?.student_count||0,rate=total?Math.round(h.submitted_students/total*100):0;
    return `<article class="resource-card"><div class="resource-card-head"><div><h3>${esc(h.title)}</h3><p>${esc(h.class_name)}</p></div><span class="badge blue">作业</span></div><div class="resource-meta"><span>${icon('clock')}${esc(h.due_at||'不限截止时间')}</span><span>${icon('users')}${h.submitted_students} 人已交</span></div><div class="resource-progress"><div><span>提交进度</span><b>${total?`${h.submitted_students}/${total}`:`${h.submitted_students} 人`}</b></div><div class="progress-track"><span style="width:${rate}%"></span></div></div><div class="resource-footer"><a class="btn small" href="/api/v1/teacher/homework/${h.id}/export">${icon('download')}导出成绩</a><button class="btn small primary" onclick="loadHwDetail(${h.id})">批改与管理 ${icon('arrow')}</button></div></article>`;
  }).join('')||emptyState('还没有发布作业','点击右上角“发布新作业”，可添加说明和附件。')}</div></section>`;
  $('#toggleHwCreate').onclick=()=>{const p=$('#hwCreatePanel');p.hidden=!p.hidden;if(!p.hidden)p.scrollIntoView({behavior:'smooth',block:'start'});};
  $('#createHwBtn').onclick=async()=>{
    const fd=new FormData(),dt=$('#hwDue').value,payload={title:$('#hwTitle').value,class_id:Number($('#hwClass').value),description:$('#hwDesc').value,due_at:dt?dt.replace('T',' ')+':00':null,allowed_exts:$('#hwExts').value,max_file_mb:Number($('#hwMaxMb').value),max_per_upload:Number($('#hwMaxPer').value),max_total_files:Number($('#hwMaxTotal').value),min_interval_sec:Number($('#hwInterval').value),allow_late:$('#hwLate').checked,allow_repeat:$('#hwRepeat').checked,require_file:$('#hwRequire').checked};
    fd.append('payload',JSON.stringify(payload));[...$('#hwFiles').files].forEach(f=>fd.append('files',f));await run(()=>api('/api/v1/teacher/homework',{method:'POST',body:fd}),'作业已发布');renderHomework();
  };
}
window.loadHwDetail=async hid=>{
  const d=await run(()=>api('/api/v1/teacher/homework/'+hid),'');
  const rows=d.students.map(item=>{
    const s=item.latest,versions=item.submissions.map(v=>`<div class="submission-version"><b>V${v.version}</b><span class="badge ${v.status==='已退回'?'red':v.status==='迟交'?'amber':'green'}">${esc(v.status)}</span><span>得分 ${v.score??'—'}</span>${v.comment?`<small>${esc(v.comment)}</small>`:''}${v.files.map(f=>`<a href="/api/v1/files/homework/${f.id}?kind=submission">${esc(f.filename)} (${fmtSize(f.size)})</a>`).join('')}</div>`).join('')||'<span class="subtle">尚未提交</span>';
    return `<tr><td><div class="table-person"><span class="mini-avatar">${avatarText(item.student.name)}</span><b>${esc(item.student.name)}</b></div></td><td>${item.used_files}/${d.homework.max_total_files+item.quota.extra_files} 个文件<br><span class="subtle">${item.submissions.length} 次提交</span></td><td><div class="submission-list">${versions}</div></td><td>${s?`<div class="review-fields"><input id="sc_${s.id}" type="number" placeholder="分数" value="${s.score??''}"><input id="cm_${s.id}" placeholder="评语" value="${esc(s.comment||'')}"></div><div class="btn-row"><button class="btn small primary" onclick="reviewSub(${s.id},false,${hid})">保存评分</button><button class="btn small danger" onclick="reviewSub(${s.id},true,${hid})">退回重做</button></div>`:'—'}</td><td><div class="btn-row" style="margin:0"><button class="btn small" onclick="grantQuota(${item.student.id},${hid},'files')">+5 文件</button><button class="btn small" onclick="grantQuota(${item.student.id},${hid},'sub')">+1 次 / 重置间隔</button></div></td></tr>`;
  }).join('');
  showModal('homework',`${modalHeader(d.homework.title,'提交版本、评分评语、退回重做和个别学生额度调整')}${d.homework.attachments.length?`<div class="notice">${icon('homework')}<div><b>教师附件</b>${d.homework.attachments.map(f=>`<a href="/api/v1/files/homework/${f.id}?kind=attachment">${esc(f.filename)}</a>`).join(' · ')}</div></div>`:''}<div class="table-wrap"><table><thead><tr><th>学生</th><th>额度使用</th><th>提交版本与文件</th><th>评分 / 评语 / 退回</th><th>临时额度</th></tr></thead><tbody>${rows}</tbody></table></div>`,true);
};
window.reviewSub=async(sid,ret,hid)=>{const score=$('#sc_'+sid).value;await run(()=>api('/api/v1/teacher/submissions/'+sid+'/review',{method:'POST',json:{score:score===''?null:Number(score),comment:$('#cm_'+sid).value,returned:ret}}),ret?'已退回并增加一次提交机会':'已批改');loadHwDetail(hid);};
window.grantQuota=async(sid,hid,type)=>{await run(()=>api(`/api/v1/teacher/homework/${hid}/quota`,{method:'POST',json:{student_id:sid,extra_files:type==='files'?5:0,extra_submissions:type==='sub'?1:0,reset_interval:type==='sub'}}),'学生额度已调整');loadHwDetail(hid);};

async function renderExam(){
  const [qs,exams]=await Promise.all([api('/api/v1/teacher/questions'),api('/api/v1/teacher/exams')]);
  const now=new Date(Date.now()+5*60000),end=new Date(Date.now()+65*60000),local=d=>new Date(d.getTime()-d.getTimezoneOffset()*60000).toISOString().slice(0,16);
  $('#content').innerHTML=`${pageHeader('QUESTION BANK & EXAMS','题库与考试','建立可复用题库，按班级选题组卷；自动评分与人工复核协同完成。',`<button class="btn primary" onclick="switchExamView('create')">${icon('plus')}发起考试</button>`)}
  <div class="metric-grid">${metricCard('题库题目',qs.length,'道可复用题目','exam','blue')}${metricCard('已创建考试',exams.length,'场考试与测验','checkin','green')}${metricCard('支持题型','4 种','单选、多选、判断、填空','filter','purple')}${metricCard('评分规则','自动','填空支持人工复核','check','amber')}</div>
  <div class="segmented"><button data-exam-view="bank" class="${state.examView==='bank'?'active':''}">${icon('exam')}题库管理</button><button data-exam-view="create" class="${state.examView==='create'?'active':''}">${icon('plus')}发起考试</button><button data-exam-view="records" class="${state.examView==='records'?'active':''}">${icon('checkin')}考试记录</button></div>
  <section id="examBankPanel" class="exam-subview ${state.examView==='bank'?'active':''}"><div class="grid-2">
    <section class="section-card">${sectionHead('手动录入题目','判断题选项可留空，选项使用 | 分隔','edit')}<div class="form-grid"><div class="field"><span>题型</span><select id="qType"><option>单选题</option><option>多选题</option><option>判断题</option><option>填空题</option></select></div><div class="field"><span>章节</span><input id="qChapter" placeholder="例如：计算机网络"></div><div class="field"><span>分值</span><input type="number" id="qScore" value="5"></div></div><div class="field" style="margin-top:10px"><span>题干</span><input id="qStem"></div><div class="field" style="margin-top:10px"><span>选项</span><textarea id="qOptions" placeholder="A. 选项一|B. 选项二|C. 选项三|D. 选项四"></textarea></div><div class="field" style="margin:10px 0"><span>答案（多选用逗号，填空多个答案用 |）</span><input id="qAnswers" placeholder="B 或 A,C"></div><button class="btn primary" id="addQBtn">${icon('plus')}加入题库</button></section>
    <section class="section-card">${sectionHead('批量导入题库','使用模板录入大量题目','upload')}<div class="drop-file">选择 .xlsx 或 .csv 题库文件<input type="file" id="qImportFile" accept=".xlsx,.csv"></div><div class="btn-row"><button class="btn primary" id="importQBtn">${icon('upload')}导入题目</button><a class="btn" href="/api/v1/teacher/templates/questions.xlsx">${icon('download')}下载题库模板</a></div><div class="notice">${icon('info')}<div><b>组卷后保存题目快照</b>后续修改题库不会影响已创建考试；多选全对得分，填空支持人工复核。</div></div></section>
  </div><section class="section-card">${sectionHead('题库内容',`当前显示前 ${Math.min(qs.length,200)} 道题`,'exam')}<div class="filter-bar"><select id="qFilterType"><option value="">全部题型</option><option>单选题</option><option>判断题</option><option>多选题</option><option>填空题</option></select><input id="qFilterChapter" placeholder="输入章节筛选"><span class="badge" id="questionFilterCount">${qs.length} 道</span></div><div class="question-list" id="questionList">${qs.slice(0,200).map((q,i)=>questionRow(q,i)).join('')||emptyState('题库还是空的','手动录入一道题，或使用模板批量导入。')}</div></section></section>
  <section id="examCreatePanel" class="exam-subview ${state.examView==='create'?'active':''}"><section class="section-card">${sectionHead('创建考试','统一结束时间与个人答题时长，以较早者为准','exam')}
    <div class="form-grid"><div class="field"><span>考试名称</span><input id="exTitle" placeholder="例如：网络基础单元测验"></div><div class="field"><span>开始时间</span><input type="datetime-local" id="exStart" value="${local(now)}"></div><div class="field"><span>统一结束时间</span><input type="datetime-local" id="exEnd" value="${local(end)}"></div><div class="field"><span>个人答题时长（分钟）</span><input type="number" id="exDuration" value="40"></div></div>
    <h3>参加考试班级</h3><div class="check-row">${state.classes.map(c=>`<label class="check-chip"><input type="checkbox" class="exClass" value="${c.id}" ${c.id===state.selectedClass?'checked':''}>${esc(c.name)}</label>`).join('')}</div>
    <h3>考试规则</h3><div class="check-row"><label class="check-chip"><input type="checkbox" id="exShuffleQ">打乱题目顺序</label><label class="check-chip"><input type="checkbox" id="exShuffleO">打乱选项顺序</label><label class="check-chip"><input type="checkbox" id="exShowScore">提交后立即显示分数</label></div>
    <div class="section-head" style="margin-top:15px"><div><h3>选择考试题目</h3><p>勾选加入本次考试，答案和排名在考后由教师手动发布</p></div><span class="badge blue" id="selectedQCount">已选 0 题</span></div><div class="question-picker">${qs.map(q=>`<label><input type="checkbox" class="exQ" value="${q.id}"><span><span class="badge">${esc(q.type)}</span> ${esc(q.chapter?`[${q.chapter}] `:'')}${esc(q.stem)}（${q.score} 分）</span></label>`).join('')||'<span class="subtle">题库为空，请先添加题目。</span>'}</div><button class="btn primary large" style="margin-top:14px" id="createExamBtn">${icon('check')}创建考试</button>
  </section></section>
  <section id="examRecordsPanel" class="exam-subview ${state.examView==='records'?'active':''}"><section class="section-card">${sectionHead('考试记录','进入考试进行成绩复核与发布','checkin')}<div class="resource-grid">${exams.map(e=>`<article class="resource-card"><div class="resource-card-head"><div><h3>${esc(e.title)}</h3><p>${esc(e.start_at)} ～ ${esc(e.end_at)}</p></div><span class="badge purple">${e.questions.length} 题</span></div><div class="resource-meta"><span>${icon('users')}${e.submitted_count} 人已交卷</span><span>${icon('clock')}${esc(e.start_at.slice(0,10))}</span></div><div class="resource-footer"><a class="btn small" href="/api/v1/teacher/exams/${e.id}/export">${icon('download')}导出成绩</a><button class="btn small primary" onclick="loadExamDetail(${e.id})">成绩与复核 ${icon('arrow')}</button></div></article>`).join('')||emptyState('还没有考试记录','选择题库题目并发起第一场考试。','<button class="btn primary" onclick="switchExamView(\'create\')">发起考试</button>')}</div></section></section>`;
  $$('[data-exam-view]').forEach(b=>b.onclick=()=>switchExamView(b.dataset.examView));
  $('#addQBtn').onclick=async()=>{await run(()=>api('/api/v1/teacher/questions',{method:'POST',json:{type:$('#qType').value,chapter:$('#qChapter').value,stem:$('#qStem').value,options:$('#qOptions').value,answers:$('#qAnswers').value.replace(/\|/g,','),score:Number($('#qScore').value)}}),'题目已加入题库');state.examView='bank';renderExam();};
  $('#importQBtn').onclick=async()=>{const f=$('#qImportFile').files[0];if(!f)return toast('请选择题库文件','error');const fd=new FormData();fd.append('files',f);const r=await run(()=>api('/api/v1/teacher/questions/import',{method:'POST',body:fd}),'成功导入题目');if(r.errors.length)toast(`${r.errors.length} 行有误：第${r.errors[0].row}行 ${r.errors[0].message}`,'error');state.examView='bank';renderExam();};
  const filterQuestions=()=>{const type=$('#qFilterType').value,kw=$('#qFilterChapter').value.trim();let n=0;$$('#questionList .question-row').forEach(row=>{const show=(!type||row.dataset.type===type)&&(!kw||row.dataset.chapter.includes(kw));row.style.display=show?'flex':'none';if(show)n++;});$('#questionFilterCount').textContent=`${n} 道`;};
  $('#qFilterType').onchange=filterQuestions;$('#qFilterChapter').oninput=filterQuestions;
  $$('.exQ').forEach(q=>q.onchange=()=>{$('#selectedQCount').textContent=`已选 ${$$('.exQ:checked').length} 题`;});
  $('#createExamBtn').onclick=async()=>{const cids=$$('.exClass:checked').map(x=>Number(x.value)),qids=$$('.exQ:checked').map(x=>Number(x.value));await run(()=>api('/api/v1/teacher/exams',{method:'POST',json:{title:$('#exTitle').value,class_ids:cids,question_ids:qids,start_at:$('#exStart').value.replace('T',' ')+':00',end_at:$('#exEnd').value.replace('T',' ')+':00',duration_minutes:Number($('#exDuration').value),shuffle_questions:$('#exShuffleQ').checked,shuffle_options:$('#exShuffleO').checked,show_score_on_submit:$('#exShowScore').checked}}),'考试已创建');state.examView='records';renderExam();};
}
function questionRow(q,i){return `<article class="question-row" data-type="${esc(q.type)}" data-chapter="${esc(q.chapter||'')}"><span class="q-index">${i+1}</span><div><p><span class="badge blue">${esc(q.type)}</span> ${esc(q.stem)}</p><small>${esc(q.chapter||'未分章节')} · 答案 ${esc(q.answers.join(','))} · ${q.score} 分</small></div></article>`;}
window.switchExamView=view=>{state.examView=view;$$('[data-exam-view]').forEach(b=>b.classList.toggle('active',b.dataset.examView===view));$$('.exam-subview').forEach(p=>p.classList.toggle('active',p.id===({bank:'examBankPanel',create:'examCreatePanel',records:'examRecordsPanel'})[view]));};
window.loadExamDetail=async eid=>{
  const d=await run(()=>api('/api/v1/teacher/exams/'+eid),''),e=d.exam;
  const rows=d.attempts.map(a=>`<tr><td><div class="table-person"><span class="mini-avatar">${avatarText(a.student_name)}</span><b>${esc(a.student_name)}</b></div></td><td>${esc(a.class_name)}</td><td><span class="badge ${a.status==='submitted'?'green':''}">${esc(a.status)}</span></td><td><b>${a.score??'—'}</b> / ${a.max_score}</td><td>${a.pending_review?`<span class="badge red">${a.pending_review} 题</span>`:'0'}</td><td>${a.answers.filter(x=>x.type==='填空题'||x.pending_review).map(ans=>`<div class="review-answer"><span>第 ${ans.exam_question_id} 题</span><p>作答：<b>${esc(ans.student_answer.join(','))}</b> · 标准：${esc(ans.correct_answers.join('|'))}</p><div class="btn-row"><input id="rv_${ans.id}" type="number" step="0.5" value="${ans.score}" style="width:70px"><button class="btn small" onclick="reviewExamAnswer(${ans.id},${eid})">确认得分</button></div></div>`).join('')||'<span class="subtle">无需人工复核</span>'}</td></tr>`).join('')||'<tr><td colspan="6" class="empty">暂无答卷</td></tr>';
  showModal('exam',`${modalHeader(e.title,'答案、排名与正式分数均由教师考后手动发布')}<div class="notice">${icon('info')}<div><b>当前发布状态</b>答案${e.answers_published?'已发布':'未发布'} · 排名${e.rank_published?'已发布':'未发布'} · 分数${e.score_published?'已发布':'按考试设置'}</div></div><div class="btn-row"><button class="btn" onclick="publishExam(${eid},'answers')">发布答案解析</button><button class="btn" onclick="publishExam(${eid},'rank')">发布排名</button><button class="btn primary" onclick="publishExam(${eid},'score')">发布正式分数</button></div><div class="table-wrap"><table><thead><tr><th>学生</th><th>班级</th><th>状态</th><th>分数</th><th>待复核</th><th>填空与人工复核</th></tr></thead><tbody>${rows}</tbody></table></div>`,true);
};
window.publishExam=async(eid,type)=>{const e=await api('/api/v1/teacher/exams/'+eid),body={answers:!!e.exam.answers_published,rank:!!e.exam.rank_published,score:!!e.exam.score_published};body[type]=true;await run(()=>api(`/api/v1/teacher/exams/${eid}/publish`,{method:'POST',json:body}),'发布成功');loadExamDetail(eid);};
window.reviewExamAnswer=async(aid,eid)=>{await run(()=>api(`/api/v1/teacher/answers/${aid}/review`,{method:'POST',json:{score:Number($('#rv_'+aid).value)}}),'复核已保存');loadExamDetail(eid);};

async function renderSystem(){
  const [mods,backups,logs]=await Promise.all([api('/api/v1/teacher/modules'),api('/api/v1/teacher/backups'),api('/api/v1/teacher/audit-logs')]);
  $('#content').innerHTML=`${pageHeader('SYSTEM & BACKUP','备份与系统设置','管理教师密码、本机数据备份、U 盘复制和系统模块。',`<button class="btn primary" onclick="createBackupNow()">${icon('backup')}立即备份</button>`)}
  <div class="metric-grid">${metricCard('备份文件',backups.length,'份可恢复备份','backup','green')}${metricCard('运行模块',mods.length,'个核心模块','settings','blue')}${metricCard('近期日志',logs.length,'条操作记录','homework','purple')}${metricCard('退出备份','自动','安全停止时执行','check','amber')}</div>
  <div class="grid-2"><section class="section-card">${sectionHead('数据备份','数据库、附件、配置与校验清单一并打包','backup')}<div class="backup-health"><i>${icon('check')}</i><div><h3>本机备份机制已启用</h3><p>安全停止服务时自动备份，保留历史数据</p></div></div><div class="backup-list">${backups.map(b=>`<div class="backup-item"><i>${icon('backup')}</i><div><b>${esc(b.filename)}</b><small>${esc(b.modified)} · ${fmtSize(b.size)}</small></div><button class="btn small" onclick="copyUsb('${esc(b.filename)}')">复制到 U 盘</button></div>`).join('')||emptyState('还没有手动备份','点击右上角“立即备份”创建第一份完整备份。')}</div><details class="advanced-settings"><summary>手动指定 U 盘或移动盘路径</summary><div class="advanced-body"><div class="form-grid"><div class="field"><span>目标路径</span><input id="usbPath" placeholder="Windows 如 E:\；信创如 /media/用户名/U盘"></div><div class="field"><span>备份文件</span><select id="usbBackSel">${backups.map(b=>`<option>${esc(b.filename)}</option>`).join('')}</select></div></div><button class="btn" style="margin-top:10px" onclick="copyUsbManual()">复制并校验</button></div></details><p class="subtle">恢复需先停止服务，再执行 python tools/restore_backup.py &lt;备份文件路径&gt;</p></section>
  <div><section class="section-card">${sectionHead('修改教师密码','新密码至少 8 位','settings')}<div class="field"><span>原密码</span><input type="password" id="oldPw" autocomplete="current-password"></div><div class="field" style="margin-top:10px"><span>新密码</span><input type="password" id="newPw" autocomplete="new-password"></div><button class="btn primary" style="margin-top:12px" onclick="changePw()">保存新密码</button></section>
  <section class="section-card">${sectionHead('模块运行状态','后续功能可通过模块接口扩展','settings')}<div class="module-chips">${mods.map(m=>`<span class="module-chip">${esc(m.name)} · ${esc(m.version)}</span>`).join('')}</div></section></div></div>
  <section class="section-card">${sectionHead('近期操作日志','显示最近 50 条操作','homework')}<div class="table-wrap"><table><thead><tr><th>时间</th><th>操作者</th><th>动作</th><th>详情</th></tr></thead><tbody>${logs.slice(0,50).map(l=>`<tr><td>${esc(l.created_at)}</td><td>${esc(l.actor)}</td><td><span class="badge blue">${esc(l.action)}</span></td><td>${esc(l.detail)}</td></tr>`).join('')||'<tr><td colspan="4" class="empty">暂无操作日志</td></tr>'}</tbody></table></div></section>`;
}
window.createBackupNow=async()=>{const r=await run(()=>api('/api/v1/teacher/backups',{method:'POST'}),'备份成功');renderSystem();return r;};
window.copyUsb=async name=>{const d=await api('/api/v1/teacher/usb-targets'),target=d[0]?.path||prompt('输入 U 盘路径，例如 E:\\ 或 /media/...');if(!target)return;await run(()=>api('/api/v1/teacher/backups/copy-usb',{method:'POST',json:{filename:name,target_dir:target}}),'已复制到 U 盘并完成校验');};
window.copyUsbManual=async()=>{await run(()=>api('/api/v1/teacher/backups/copy-usb',{method:'POST',json:{filename:$('#usbBackSel').value,target_dir:$('#usbPath').value}}),'复制成功');};
window.changePw=async()=>{await run(()=>api('/api/v1/teacher/password',{method:'POST',json:{old_password:$('#oldPw').value,new_password:$('#newPw').value}}),'密码已修改');$('#oldPw').value='';$('#newPw').value='';};

boot();
