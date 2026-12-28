let sctx=null,lastKey='',activeView='home',currentPaper=null,autoSaveTimer=null,clockTimer=null,dirtyExam=false;
const root=$('#studentRoot');
function ctxKey(c){return `${c.mode}:${c.lesson?.id||''}:${c.student?.id||''}:${c.seat?.id||''}`;}
async function tickContext(){
  try{
    const c=await api('/api/v1/student/context');
    const changed=ctxKey(c)!==lastKey;
    sctx=c;
    if(changed){lastKey=ctxKey(c);stopTimers();renderShell();}
    else if(c.mode==='lesson'&&$('#headStatus'))$('#headStatus').textContent=c.lesson.status;
  }catch(e){}
}
function stopTimers(){if(autoSaveTimer)clearInterval(autoSaveTimer);if(clockTimer)clearInterval(clockTimer);autoSaveTimer=clockTimer=null;}
function renderShell(){
  stopTimers();
  if(!sctx||sctx.mode==='idle'){
    root.innerHTML=`<div class="card" style="text-align:center;padding:50px 20px;margin-top:8vh"><h1>等待教师开启课堂</h1><p class="subtle">本机 IP：${esc(sctx?.ip||'')}<br>当前尚未进入座位核对或课堂签到状态，请稍候，本页会自动刷新。</p></div>`;return;
  }
  if(sctx.mode==='trial'){
    document.body.style.background='#0f2550';document.body.style.color='white';
    root.innerHTML=`<div class="seat-check-page" style="min-height:92vh;padding:0"><div style="color:#b9ccff;font-size:26px">座位核对模式</div><div class="giant-seat">${esc(sctx.seat_label||'未匹配座位')}</div><div class="giant-sub">${sctx.seat_label?'请观察屏幕位置是否与该座位一致':'本机 IP：'+esc(sctx.ip)}</div><p style="margin-top:40px;color:#92addf">本页每 2 秒自动检查，教师结束核对或开始上课后将自动切换</p></div>`;return;
  }
  document.body.style.background='';document.body.style.color='';
  root.innerHTML=`<div class="student-hero"><div><h1>${esc(sctx.seat_label||'未识别座位')}</h1><div>${esc(sctx.class?.name||'')} · ${esc(sctx.lesson?.title||'')}</div></div><div style="text-align:right"><div style="font-size:24px;font-weight:800">${esc(sctx.student?.name||'尚未绑定姓名')}</div><div id="headStatus">${esc(sctx.lesson?.status||'')}</div><div style="font-size:12px;color:#c7d7ff">${esc(sctx.ip)}</div></div></div>
  <div class="student-tabs"><button class="btn" onclick="showStudentTab('home')">课堂签到</button><button class="btn" onclick="showStudentTab('homework')">我的作业 <span id="unreadBadge" class="badge red" style="display:none"></span></button><button class="btn" onclick="showStudentTab('exam')">我的考试</button></div>
  <div id="studentContent"></div>`;
  refreshUnread();
  showStudentTab(activeView==='exam'?'exam':'home');
}
async function refreshUnread(){
  try{const d=await api('/api/v1/student/homework');const b=$('#unreadBadge');if(b){b.style.display=d.unread?'inline-block':'none';b.textContent=d.unread+' 条新作业';}}catch{}
}
window.showStudentTab=async tab=>{
  activeView=tab;if(tab!=='exam'){stopTimers();dirtyExam=false;}
  $$('.student-tabs button').forEach(b=>{const active=b.textContent.trim().startsWith(tab==='home'?'课堂':tab==='homework'?'我的作业':'我的考试');b.classList.toggle('active',active);b.style.fontWeight=active?'750':'650';});
  const content=$('#studentContent');if(content){content.classList.remove('view-panel');requestAnimationFrame(()=>content.classList.add('view-panel'));}
  if(tab==='home')renderCheckin();
  if(tab==='homework')loadStudentHomeworks();
  if(tab==='exam')loadStudentExams();
};

function renderCheckin(){
  if(!sctx.lesson){$('#studentContent').innerHTML='<div class="card">当前没有进行中的课次。</div>';return;}
  $('#studentContent').innerHTML=`<div class="grid-2"><div class="card"><h2>本节课签到</h2>${sctx.student?`<p>座位已绑定：<b>${esc(sctx.student.name)}</b></p>`:'<p class="subtle">当前座位尚未绑定学生，可选择自己的姓名或输入新姓名；建议听从老师安排。</p>'}
  ${sctx.lesson.status==='签到中'?`<div class="field"><label>签到口令（看教室投影或听老师公布）</label><input id="checkCommand" type="number" inputmode="numeric" maxlength="8" placeholder="输入签到口令" style="font-size:26px;letter-spacing:4px;padding:12px"></div>
  ${sctx.student?'':`<div class="field" style="margin-top:12px"><label>选择姓名（可选名单内姓名，也可下方自填）</label><select id="candidateName"><option value="">正在加载候选姓名…</option></select></div><div class="field" style="margin-top:10px"><label>或填写新姓名</label><input id="manualName" placeholder="名单中没有自己时填写"></div>`}
  <button class="btn primary" style="width:100%;margin-top:18px;padding:13px;font-size:17px" id="checkinBtn">提交签到</button>`:`<div class="badge ${sctx.lesson.status==='已结束'?'red':'green'}" style="font-size:15px;padding:8px 14px">${sctx.lesson.status==='上课中'?'签到已结束，当前正在上课':'课次已结束'}</div>`}
  <div id="checkResult" style="margin-top:16px"></div></div>
  <div class="card"><h2>座位与设备</h2><p>座位：<b>${esc(sctx.seat_label)}</b></p><p>电脑 IP：<b>${esc(sctx.ip)}</b></p><p class="subtle">座位号由服务器读取您的电脑 IP 自动确定，请勿代他人或跨机签到。如有误请联系老师核对 IP 方案。</p><button class="btn" onclick="window.open('/seat-check','_blank')">打开大号座位核对页</button></div></div>`;
  if(sctx.lesson.status==='签到中'){
    if(!sctx.student)api('/api/v1/student/attendance/candidates').then(list=>{if($('#candidateName'))$('#candidateName').innerHTML='<option value="">— 请选择名单内姓名 —</option>'+list.map(x=>`<option value="${esc(x.name)}">${esc(x.name)}</option>`).join('');});
    $('#checkinBtn').onclick=async()=>{const name=$('#manualName')?.value.trim()||$('#candidateName')?.value||'';try{const r=await api('/api/v1/student/attendance/checkin',{method:'POST',json:{command:$('#checkCommand').value,name}});$('#checkResult').innerHTML=`<div class="card status-ok" style="margin:0"><h3 style="color:var(--green);margin:0 0 8px">签到成功</h3><p style="margin:0">${esc(r.name)} · ${esc(r.seat_label)} · ${esc(r.status)}</p></div>`;sctx.student={name:r.name};setTimeout(()=>{lastKey='';tickContext();},1200);}catch(e){toast(e.message,'error');}};
  }
}

async function loadStudentHomeworks(){
  try{
    const d=await api('/api/v1/student/homework');
    $('#studentContent').innerHTML=`<div class="card"><h2>作业列表</h2><p class="subtle">点击作业查看附件、提交文件和教师评语。未读提醒会在打开后清除。</p>${d.items.map(h=>`<div class="homework-card"><div style="display:flex;justify-content:space-between;gap:10px"><div><h3 style="margin:0 0 5px">${esc(h.title)} ${h.unread?'<span class="badge red">新</span>':''}</h3><div class="subtle">截止：${h.due_at||'不限时间'} · ${h.latest_submission?`最近状态：${esc(h.latest_submission.status)}（V${h.latest_submission.version}）`:'尚未提交'}</div></div><button class="btn primary" onclick="openStudentHomework(${h.id})">打开</button></div></div>`).join('')||'<div class="empty">老师还没有给当前班级布置作业</div>'}</div><div id="studentHwDetail"></div>`;
    refreshUnread();
  }catch(e){toast(e.message,'error');}
}
window.openStudentHomework=async id=>{
  try{
    const d=await api(`/api/v1/student/homework/${id}`);const h=d.homework,u=d.usage;
    await api(`/api/v1/student/homework/${id}/read`,{method:'POST'});
    refreshUnread();
    $('#studentHwDetail').innerHTML=`<div class="card" style="border:2px solid #bcd3fa"><div class="btn-row" style="justify-content:space-between"><h2 style="margin:0">${esc(h.title)}</h2><button class="btn small" onclick="this.closest('.card').remove()">收起</button></div><p>${esc(h.description||'（无补充说明）')}</p><p class="subtle">截止：${h.due_at||'不限'} · ${h.allow_late?'允许迟交':'不允许迟交'} · ${h.allow_repeat?'允许重复提交':'不允许重复提交'}</p>
    ${h.attachments.length?`<h3>老师提供的附件</h3>${h.attachments.map(f=>`<div><a class="btn small" href="/api/v1/files/homework/${f.id}?kind=attachment">${esc(f.filename)}</a> <span class="subtle">${fmtSize(f.size)}</span></div>`).join('')}`:''}
    <div class="card" style="background:#f8faff;margin-top:16px"><h3>提交我的作业</h3><p class="subtle">已用文件 <b>${u.used_files}/${u.file_limit}</b> · 格式 ${h.allowed_exts.join(', ')||'不限'} · 单文件 ≤ ${h.max_file_mb}MB · 单次 ≤ ${h.max_per_upload} 个</p>
    <input type="file" id="submitFiles" multiple accept="${esc(h.allowed_exts.join(','))}"><div class="field" style="margin-top:8px"><label>备注（可选）</label><input id="submitRemark"></div><button class="btn primary" style="margin-top:10px" id="doSubmitHwBtn">上传并提交</button></div>
    <h3>我的提交历史</h3>${d.submissions.map(s=>`<div class="homework-card"><b>V${s.version}</b> <span class="badge ${s.status==='已退回'?'red':s.status==='迟交'?'amber':'green'}">${s.status}</span> ${s.score!==null?` · 得分 <b>${s.score}</b>`:''}<p>${esc(s.comment||'')}</p>${s.files.map(f=>`<div><a href="/api/v1/files/homework/${f.id}?kind=submission">${esc(f.filename)}</a></div>`).join('')}</div>`).join('')||'<div class="subtle">还没有提交记录</div>'}</div>`;
    $('#doSubmitHwBtn').onclick=async()=>{const files=[...$('#submitFiles').files];if(!files.length)return toast('请选择要上传的文件','error');const fd=new FormData();files.forEach(f=>fd.append('files',f));fd.append('remark',$('#submitRemark').value);try{const r=await api(`/api/v1/student/homework/${id}/submit`,{method:'POST',body:fd});toast(`提交成功（第 ${r.version} 版）`);openStudentHomework(id);loadStudentHomeworks();}catch(e){toast(e.message,'error');}};
  }catch(e){toast(e.message,'error');}
};

async function loadStudentExams(){
  try{const list=await api('/api/v1/student/exams');$('#studentContent').innerHTML=`<div class="card"><h2>可参加的考试</h2><p class="subtle">点击开始后服务器开始计时。刷新或短暂断网不会重置考试时间。</p>${list.map(e=>`<div class="homework-card"><div style="display:flex;justify-content:space-between;gap:10px;align-items:center"><div><h3 style="margin:0">${esc(e.title)}</h3><div class="subtle">开放：${e.start_at} 至 ${e.end_at} · 限时 ${e.duration_minutes} 分钟 · ${e.attempt?esc(e.attempt.status):'未进入'}</div></div><button class="btn primary" onclick="openExamPaper(${e.id})">${e.attempt&&e.attempt.status!=='answering'?'查看状态':'进入考试'}</button></div></div>`).join('')||'<div class="empty">当前没有面向本班的考试</div>'}</div>`;}catch(e){toast(e.message,'error');}
}
window.openExamPaper=async id=>{
  try{
    const p=await api(`/api/v1/student/exams/${id}/paper`);currentPaper={...p,examId:id};
    const ansMap={};p.questions.forEach(q=>ansMap[q.id]=q.answer||[]);
    currentPaper.answers=ansMap;
    if(p.attempt.status!=='answering'){const r=await api(`/api/v1/student/exams/${id}/result`);renderExamResult(id,r);return;}
    $('#studentContent').innerHTML=`<div class="exam-sticky"><div><b>正在考试</b> · 剩余时间 <span id="examClock" style="font-size:22px;color:var(--red)">--:--</span><div id="saveState" class="subtle" style="font-size:12px;margin:0">自动保存已开启</div></div><div class="btn-row" style="margin:0"><button class="btn" onclick="saveCurrentExam(false)">立即保存</button><button class="btn primary" onclick="confirmSubmitExam()">交卷</button></div></div><div id="examQuestionsBox">${p.questions.map((q,i)=>renderQuestion(q,i,ansMap[q.id])).join('')}</div>`;
    bindQuestionInputs();
    const updateClock=()=>{const left=Math.max(0,Math.floor((new Date(p.attempt.deadline_at.replace(' ','T'))-Date.now())/1000));const m=String(Math.floor(left/60)).padStart(2,'0'),s=String(left%60).padStart(2,'0');if($('#examClock'))$('#examClock').textContent=`${m}:${s}`;if(left<=0&&currentPaper?.examId===id){clearInterval(clockTimer);submitExamNow();}};
    updateClock();clockTimer=setInterval(updateClock,1000);
    autoSaveTimer=setInterval(()=>{if(dirtyExam)saveCurrentExam(false);},10000);
  }catch(e){toast(e.message,'error');loadStudentExams();}
};
function renderQuestion(q,index,values){
  const isSingle=q.type==='单选题'||q.type==='判断题';
  return `<div class="question-block" data-qid="${q.id}" data-qtype="${q.type}"><h3>${index+1}. [${q.type}] ${esc(q.stem)} <span class="badge blue">${q.score} 分</span></h3>${q.options.length?q.options.map(o=>`<label class="option-item"><input type="${isSingle?'radio':'checkbox'}" name="q_${q.id}" value="${esc(o.key)}" ${values.includes(o.key)?'checked':''}> ${esc(o.key)}. ${esc(o.text)}</label>`).join(''):`<input class="fill-input" data-qid="${q.id}" placeholder="请输入答案" value="${esc(values[0]||'')}" style="width:100%;padding:10px">`}</div>`;
}
function bindQuestionInputs(){
  $$('#examQuestionsBox input').forEach(el=>el.addEventListener('change',()=>{collectExamAnswers();dirtyExam=true;}));
}
function collectExamAnswers(){
  const ans={};$$('#examQuestionsBox [data-qid]').forEach(block=>{const id=block.dataset.qid,type=block.dataset.qtype;if(type==='填空题'){const v=$('.fill-input',block).value;ans[id]=v.trim()?[v]:[];}else{ans[id]=$$(`input:checked`,block).map(x=>x.value);}});return ans;
}
window.saveCurrentExam=async notify=>{
  if(!currentPaper)return;
  const answers=collectExamAnswers();
  try{await api(`/api/v1/student/exams/${currentPaper.examId}/save`,{method:'POST',json:{answers}});dirtyExam=false;if($('#saveState'))$('#saveState').textContent='已自动保存到教师机 '+new Date().toLocaleTimeString();if(notify)toast('答案已保存');}catch(e){if($('#saveState'))$('#saveState').textContent='保存失败：'+e.message;if(notify)toast(e.message,'error');}
};
window.confirmSubmitExam=async()=>{if(confirm('确认交卷？交卷后不能再次修改。')){await saveCurrentExam(false);submitExamNow();}};
async function submitExamNow(){
  if(!currentPaper)return;const id=currentPaper.examId,answers=collectExamAnswers();stopTimers();
  try{const r=await api(`/api/v1/student/exams/${id}/submit`,{method:'POST',json:{answers}});currentPaper=null;renderExamResult(id,r);}catch(e){toast(e.message,'error');}
}
window.renderExamResult=function(id,r){
  $('#studentContent').innerHTML=`<div class="card" style="text-align:center;padding:28px"><h2>答卷已提交</h2><p class="badge ${r.pending_review?'amber':'green'}" style="font-size:15px;padding:6px 14px">${r.pending_review?'部分填空题待教师复核':'评分完成'}</p>${r.score!==null?`<div style="font-size:44px;font-weight:900;color:var(--primary);margin:16px">${r.score} <small style="font-size:18px;color:var(--muted)">/ ${r.max_score} 分</small></div>`:'<p class="subtle">教师未开启提交后立即显示分数，请等待成绩发布。</p>'}${r.rank?`<p>班级排名：<b>${r.rank}</b></p>`:''}${!r.answers_published?'<p class="subtle">正确答案、解析和排名将在教师考后手动发布后显示。</p>':''}<button class="btn" style="margin-top:12px" onclick="loadStudentExams()">返回考试列表</button></div>`+(r.items.length?`<div class="card"><h2>答卷与解析</h2>${r.items.map((a,i)=>`<div class="homework-card"><b>${i+1}. ${esc(a.stem)}</b><p>我的答案：${esc(a.my_answer.join('；'))||'（未答）'}${a.score!==undefined?` · 得分 ${a.score}/${a.full_score}`:''}</p>${a.correct_answer?`<p style="color:var(--green)">参考答案：${esc(a.correct_answer.join(' / '))}</p><p class="subtle">解析：${esc(a.analysis||'无')}</p>`:''}</div>`).join('')}</div>`:'');
};

tickContext();setInterval(tickContext,2000);
