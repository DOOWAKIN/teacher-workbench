const $ = (s, root = document) => root.querySelector(s);
const $$ = (s, root = document) => [...root.querySelectorAll(s)];
const esc = (v) => String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fmtSize = (n) => n > 1048576 ? (n/1048576).toFixed(1)+' MB' : Math.max(1, Math.round((n||0)/1024))+' KB';

async function api(path, options = {}) {
  const opts = {...options, headers: {...(options.headers || {})}};
  if (options.json !== undefined) {
    opts.headers['Content-Type'] = 'application/json';
    opts.body = JSON.stringify(options.json);
    delete opts.json;
  }
  const res = await fetch(path, opts);
  const ct = res.headers.get('content-type') || '';
  let data = ct.includes('json') ? await res.json() : await res.text();
  if (!res.ok || (data && data.ok === false)) {
    throw new Error(data?.message || `请求失败 (${res.status})`);
  }
  return data;
}

function toast(message, kind = 'ok') {
  let box = $('#toastBox');
  if (!box) {
    box = document.createElement('div');
    box.id = 'toastBox';
    box.className = 'toast-box';
    document.body.appendChild(box);
  }
  const item = document.createElement('div');
  item.className = `toast ${kind}`;
  item.innerHTML = `<span class="toast-icon">${icon(kind==='error'?'info':'check')}</span><span></span>`;
  item.querySelector('span:last-child').textContent = message;
  box.appendChild(item);
  setTimeout(() => {item.classList.add('leaving');setTimeout(()=>item.remove(),220);}, 4200);
}

const ICON_PATHS = {
  dashboard:'<rect x="3" y="3" width="7" height="7" rx="2"/><rect x="14" y="3" width="7" height="7" rx="2"/><rect x="3" y="14" width="7" height="7" rx="2"/><rect x="14" y="14" width="7" height="7" rx="2"/>',
  class:'<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75"/>',
  seat:'<path d="M6 19v2m12-2v2M5 11V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2v6M3 11a2 2 0 0 1 2 2v2h14v-2a2 2 0 1 1 2 2v4H3v-4a2 2 0 0 1 0-4Z"/>',
  network:'<rect x="3" y="3" width="7" height="6" rx="1"/><rect x="14" y="15" width="7" height="6" rx="1"/><rect x="3" y="15" width="7" height="6" rx="1"/><path d="M6.5 9v3h11V9M12 12v3"/>',
  checkin:'<path d="M9 11l3 3L22 4"/><path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11"/>',
  homework:'<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8Z"/><path d="M14 2v6h6M8 13h8M8 17h6"/>',
  exam:'<path d="M9 5h10a2 2 0 0 1 2 2v13a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V9"/><path d="M9 2h6v6H9zM8 13h8M8 17h5"/>',
  settings:'<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .34 1.88l.06.06-2.83 2.83-.06-.06A1.7 1.7 0 0 0 15 19.4a1.7 1.7 0 0 0-1 .6 1.7 1.7 0 0 0-.4 1.1V21h-4v-.09A1.7 1.7 0 0 0 8.6 19.4a1.7 1.7 0 0 0-1.88.34l-.06.06-2.83-2.83.06-.06A1.7 1.7 0 0 0 4.6 15a1.7 1.7 0 0 0-.6-1 1.7 1.7 0 0 0-1.1-.4H3v-4h.09A1.7 1.7 0 0 0 4.6 8.6a1.7 1.7 0 0 0-.34-1.88l-.06-.06 2.83-2.83.06.06A1.7 1.7 0 0 0 9 4.6a1.7 1.7 0 0 0 1-.6 1.7 1.7 0 0 0 .4-1.1V3h4v.09A1.7 1.7 0 0 0 15.4 4.6a1.7 1.7 0 0 0 1.88-.34l.06-.06 2.83 2.83-.06.06A1.7 1.7 0 0 0 19.4 9c.16.37.37.7.6 1 .3.3.68.46 1.1.4H21v4h-.09c-.7 0-1.3.4-1.51.6Z"/>',
  teacher:'<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0M19 5l1-2m-4 2-1-2"/>',
  monitor:'<rect x="2" y="3" width="20" height="14" rx="2"/><path d="M8 21h8M12 17v4"/>',
  logout:'<path d="M10 17l5-5-5-5M15 12H3M15 3h4a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-4"/>',
  arrow:'<path d="M5 12h14M13 6l6 6-6 6"/>',
  menu:'<path d="M4 6h16M4 12h16M4 18h16"/>',
  close:'<path d="M18 6 6 18M6 6l12 12"/>',
  plus:'<path d="M12 5v14M5 12h14"/>',
  upload:'<path d="M12 16V4M7 9l5-5 5 5M4 15v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4"/>',
  download:'<path d="M12 4v12M7 11l5 5 5-5M4 19v2h16v-2"/>',
  magic:'<path d="m15 4 5 5L8 21l-5-5ZM6 14l5 5M14 2v4M10 4h4M20 14v4M18 16h4"/>',
  play:'<path d="m8 5 11 7-11 7Z"/>',
  clock:'<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  users:'<circle cx="9" cy="8" r="3"/><circle cx="17" cy="9" r="2"/><path d="M3 20a6 6 0 0 1 12 0M15 15a5 5 0 0 1 6 5"/>',
  search:'<circle cx="11" cy="11" r="7"/><path d="m20 20-4-4"/>',
  backup:'<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v7c0 1.7 3.6 3 8 3s8-1.3 8-3V5M4 12v7c0 1.7 3.6 3 8 3s8-1.3 8-3v-7"/>',
  info:'<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/>',
  check:'<path d="m5 12 4 4L19 6"/>',
  chevron:'<path d="m9 18 6-6-6-6"/>',
  filter:'<path d="M4 5h16M7 12h10M10 19h4"/>',
  eye:'<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/>',
  edit:'<path d="M12 20h9M16.5 3.5a2.1 2.1 0 0 1 3 3L8 18l-4 1 1-4Z"/>'
};
function icon(name, cls='') {
  return `<svg class="ui-icon ${cls}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICON_PATHS[name] || ICON_PATHS.info}</svg>`;
}
function hydrateIcons(root=document) {
  $$('[data-icon]', root).forEach(el=>{el.innerHTML=icon(el.dataset.icon);el.removeAttribute('data-icon');});
}
function pageHeader(kicker, title, description, actions='') {
  return `<header class="page-heading"><div><span class="eyebrow">${esc(kicker)}</span><h1>${esc(title)}</h1><p>${esc(description)}</p></div>${actions?`<div class="page-actions">${actions}</div>`:''}</header>`;
}
function metricCard(label, value, note, iconName='dashboard', tone='blue') {
  return `<article class="metric-card ${tone}"><div class="metric-top"><span>${esc(label)}</span><i>${icon(iconName)}</i></div><strong>${esc(value)}</strong><small>${esc(note)}</small></article>`;
}
function emptyState(title, text, action='') {
  return `<div class="empty-state"><div class="empty-symbol">${icon('info')}</div><h3>${esc(title)}</h3><p>${esc(text)}</p>${action}</div>`;
}
function skeletonPage() {
  return `<div class="skeleton-head"><i></i><i></i><i></i></div><div class="skeleton-metrics">${'<i></i>'.repeat(4)}</div><div class="skeleton-card"><i></i><i></i><i></i><i></i></div>`;
}
function confirmDialog(message, title='请确认操作') {
  return new Promise(resolve=>{
    const layer=document.createElement('div');layer.className='modal-layer';
    layer.innerHTML=`<div class="modal-card confirm-modal" role="dialog" aria-modal="true"><div class="confirm-icon">${icon('info')}</div><h2>${esc(title)}</h2><p>${esc(message)}</p><div class="modal-actions"><button class="btn" data-answer="no">取消</button><button class="btn primary" data-answer="yes">确认</button></div></div>`;
    document.body.appendChild(layer);
    const close=value=>{layer.classList.add('closing');setTimeout(()=>layer.remove(),160);resolve(value);};
    layer.addEventListener('click',e=>{if(e.target===layer||e.target.dataset.answer)close(e.target.dataset.answer==='yes');});
    layer.querySelector('[data-answer="yes"]').focus();
  });
}
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',()=>hydrateIcons());else hydrateIcons();

async function run(action, okMessage = '操作成功') {
  try {
    const result = await action();
    if (okMessage) toast(okMessage);
    return result;
  } catch (e) {
    toast(e.message || String(e), 'error');
    throw e;
  }
}

function downloadUrl(url) {
  const a = document.createElement('a');
  a.href = url;
  a.download = '';
  document.body.appendChild(a);
  a.click();
  a.remove();
}

function seatGrid(room, itemsByPos, cellRenderer, onDrop, extraClass='') {
  const corridors = room.corridors || [];
  const disabled = new Set((room.disabled || []).map(String));
  const tracks = gridTemplate(room);
  let html = `<div class="seat-grid modern-floor ${extraClass}" style="grid-template-columns:${tracks}">`;
  const podium = `<div class="podium ${room.podium_position === 'bottom' ? 'podium-bottom' : ''}"><span>讲台 / 教师机</span></div>`;
  if (room.podium_position !== 'bottom') html += podium;
  html += `<div class="axis corner-axis"></div>`;
  for (let c = 1; c <= room.cols; c++) {
    html += `<div class="axis col-axis">${c}列</div>`;
    if (corridors.includes(c) && c < room.cols) html += `<div class="axis corridor-axis"></div>`;
  }
  for (let r = 1; r <= room.rows; r++) {
    html += `<div class="axis row-axis">${r}行</div>`;
    for (let c = 1; c <= room.cols; c++) {
      const key = `${r},${c}`;
      const content = cellRenderer(r, c, itemsByPos.get(key));
      const disabledClass = disabled.has(key) ? 'disabled-seat' : '';
      html += `<div class="grid-cell ${disabledClass}" data-row="${r}" data-col="${c}">${content}</div>`;
      if (corridors.includes(c) && c < room.cols) html += `<div class="corridor-col"><span>走廊</span></div>`;
    }
  }
  if (room.podium_position === 'bottom') html += podium;
  html += '</div>';
  return html;
}

function gridTemplate(room) {
  const parts = ['30px'];
  for (let c = 1; c <= room.cols; c++) {
    parts.push('minmax(118px, 1fr)');
    if ((room.corridors || []).includes(c) && c < room.cols) parts.push('38px');
  }
  return parts.join(' ');
}

function avatarText(name) {
  const text = String(name || '?').trim();
  return esc(text.slice(-2));
}

function seatKeyById(assignments) {
  const map = new Map();
  assignments.forEach(a => map.set(`${a.row_no},${a.col_no}`, a));
  return map;
}

// 可信扩展前端页签注册接口：扩展模块调用 registerFrontendModule({id,title,render,onLeave})
window.frontendModules = new Map();
window.registerFrontendModule = (mod) => {
  if (!mod || !mod.id || !mod.title || typeof mod.render !== 'function') throw new Error('扩展模块格式不正确');
  window.frontendModules.set(mod.id, mod);
  const nav = document.getElementById('sideNav');
  if (nav && !nav.querySelector(`[data-ext-tab="${CSS.escape(mod.id)}"]`)) {
    const btn = document.createElement('button');
    btn.className = 'nav-btn'; btn.dataset.extTab = mod.id;
    btn.innerHTML = `<span class="label">${esc(mod.title)}</span>＋`;
    btn.onclick = () => window.openFrontendModule(mod.id);
    nav.appendChild(btn);
  }
};
window.openFrontendModule = async (id) => {
  const mod = window.frontendModules.get(id); if (!mod) return;
  if (typeof window.switchTab === 'function') window.switchTab('__external__');
  document.querySelectorAll('.nav-btn').forEach(b => b.classList.remove('active'));
  const active = document.querySelector(`[data-ext-tab="${CSS.escape(id)}"]`); if (active) active.classList.add('active');
  const box = document.getElementById('content'); box.innerHTML = '';
  await mod.render(box, {api, esc, toast, run});
};

