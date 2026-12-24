import { areaChart, donut, cssVar } from './charts.js';
import {
  getLanguage, setLanguage, locale, localize, translate,
} from './i18n.js';

/* ------------------------------------------------------------------ utils */

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
}[c]));

setLanguage(getLanguage());

let fmtNum = new Intl.NumberFormat(locale());

function isEnglish() { return getLanguage() === 'en'; }

function refreshFormatters() {
  fmtNum = new Intl.NumberFormat(locale());
}

function fmtBytes(n, digits = 1) {
  n = Number(n) || 0;
  const units = isEnglish()
    ? ['B', 'KiB', 'MiB', 'GiB', 'TiB', 'PiB']
    : ['Б', 'КиБ', 'МиБ', 'ГиБ', 'ТиБ', 'ПиБ'];
  let i = 0;
  let v = Math.abs(n);
  while (v >= 1024 && i < units.length - 1) { v /= 1024; i += 1; }
  const sign = n < 0 ? '−' : '';
  return `${sign}${v.toFixed(i === 0 ? 0 : digits)} ${units[i]}`;
}

function fmtRate(n) { return `${fmtBytes(n)}${isEnglish() ? '/s' : '/с'}`; }

function fmtUptime(sec) {
  sec = Number(sec) || 0;
  if (sec <= 0) return '—';
  const d = Math.floor(sec / 86400);
  const h = Math.floor((sec % 86400) / 3600);
  const m = Math.floor((sec % 3600) / 60);
  if (d) return isEnglish() ? `${d}d ${h}h` : `${d}д ${h}ч`;
  if (h) return isEnglish() ? `${h}h ${m}m` : `${h}ч ${m}м`;
  return isEnglish() ? `${m}m` : `${m}м`;
}

function fmtDate(ts) {
  if (!ts) return '—';
  const d = new Date(ts);
  if (Number.isNaN(d.getTime())) return '—';
  return d.toLocaleString(locale(), {
    day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit',
  });
}

function fmtAgo(ts) {
  if (!ts) return '—';
  const d = new Date(ts);
  if (Number.isNaN(d.getTime())) return '—';
  const diff = Math.max(0, (Date.now() - d.getTime()) / 1000);
  if (diff < 10) return isEnglish() ? 'just now' : 'только что';
  if (diff < 60) {
    const sec = Math.floor(diff);
    return isEnglish() ? `${sec} s ago` : `${sec} с назад`;
  }
  if (diff < 3600) {
    const min = Math.floor(diff / 60);
    return isEnglish() ? `${min} min ago` : `${min} мин назад`;
  }
  if (diff < 86400) {
    const hours = Math.floor(diff / 3600);
    return isEnglish() ? `${hours} h ago` : `${hours} ч назад`;
  }
  const days = Math.floor(diff / 86400);
  return isEnglish() ? `${days} d ago` : `${days} дн назад`;
}

function fmtDuration(sec) {
  sec = Number(sec) || 0;
  if (sec <= 0) return '—';
  if (sec < 60) return isEnglish() ? `${sec} s` : `${sec} с`;
  if (sec < 3600) {
    const min = Math.round(sec / 60);
    return isEnglish() ? `${min} min` : `${min} мин`;
  }
  const hours = Math.floor(sec / 3600);
  const min = Math.round((sec % 3600) / 60);
  if (isEnglish()) return min ? `${hours} h ${min} min` : `${hours} h`;
  return min ? `${hours} ч ${min} мин` : `${hours} ч`;
}

function pct(part, total) {
  if (!total) return 0;
  return Math.max(0, Math.min(100, (part / total) * 100));
}

function bucketCountLabel(count) {
  const n = Number(count) || 0;
  if (isEnglish()) return `${n} ${n === 1 ? 'bucket' : 'buckets'}`;
  const mod10 = n % 10;
  const mod100 = n % 100;
  if (mod10 === 1 && mod100 !== 11) return `${n} бакет`;
  if (mod10 >= 2 && mod10 <= 4 && (mod100 < 12 || mod100 > 14)) return `${n} бакета`;
  return `${n} бакетов`;
}

/* ------------------------------------------------------------------ icons */

const icons = {
  close: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M6 6l12 12M18 6L6 18"/></svg>',
  plus: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M12 5v14M5 12h14"/></svg>',
  refresh: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M20 11a8 8 0 1 0-2.3 6.3"/><path d="M20 5v6h-6"/></svg>',
  pause: '<svg viewBox="0 0 24 24" fill="currentColor"><rect x="6" y="5" width="4" height="14" rx="1"/><rect x="14" y="5" width="4" height="14" rx="1"/></svg>',
  play: '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M8 5.5v13a1 1 0 0 0 1.5.9l10-6.5a1 1 0 0 0 0-1.8l-10-6.5A1 1 0 0 0 8 5.5z"/></svg>',
  trash: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 7h16M10 11v6M14 11v6"/><path d="M6 7l1 13h10l1-13"/><path d="M9 7V4h6v3"/></svg>',
  settings: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .34 1.87l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.7 1.7 0 0 0-1.87-.34 1.7 1.7 0 0 0-1 1.55V21a2 2 0 1 1-4 0v-.09a1.7 1.7 0 0 0-1.1-1.55 1.7 1.7 0 0 0-1.88.34l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.7 1.7 0 0 0 .34-1.87 1.7 1.7 0 0 0-1.55-1H3a2 2 0 1 1 0-4h.09a1.7 1.7 0 0 0 1.55-1.1 1.7 1.7 0 0 0-.34-1.88l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.7 1.7 0 0 0 1.87.34h.01a1.7 1.7 0 0 0 1-1.55V3a2 2 0 1 1 4 0v.09a1.7 1.7 0 0 0 1 1.55 1.7 1.7 0 0 0 1.88-.34l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.7 1.7 0 0 0-.34 1.87v.01a1.7 1.7 0 0 0 1.55 1H21a2 2 0 1 1 0 4h-.09a1.7 1.7 0 0 0-1.55 1z"/></svg>',
  users: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="9" cy="8" r="3.5"/><path d="M2.5 20a6.5 6.5 0 0 1 13 0"/><path d="M16 5.2a3.5 3.5 0 0 1 0 5.6"/><path d="M17.5 14.3A6.5 6.5 0 0 1 21.5 20"/></svg>',
  logout: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><path d="M16 17l5-5-5-5"/><path d="M21 12H9"/></svg>',
  key: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="7.5" cy="15.5" r="4.5"/><path d="M10.7 12.3L20 3"/><path d="M17 6l3 3"/></svg>',
  list: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M8 6h13M8 12h13M8 18h13"/><circle cx="3.5" cy="6" r="1"/><circle cx="3.5" cy="12" r="1"/><circle cx="3.5" cy="18" r="1"/></svg>',
  sun: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><circle cx="12" cy="12" r="4.2"/><path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.2 5.2l1.4 1.4M17.4 17.4l1.4 1.4M18.8 5.2l-1.4 1.4M6.6 17.4l-1.4 1.4"/></svg>',
  moon: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M20 14.5A8.5 8.5 0 0 1 9.5 4 8.5 8.5 0 1 0 20 14.5z"/></svg>',
  server: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="7" rx="2"/><rect x="3" y="13" width="18" height="7" rx="2"/><path d="M7 7.5h.01M7 16.5h.01"/></svg>',
  sync: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 11a8 8 0 0 1 13.7-5.7L20 8"/><path d="M20 3v5h-5"/><path d="M20 13a8 8 0 0 1-13.7 5.7L4 16"/><path d="M4 21v-5h5"/></svg>',
  check: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M4 12.5l5 5L20 6.5"/></svg>',
  cross: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><path d="M6 6l12 12M18 6L6 18"/></svg>',
  warn: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3l9.5 17h-19z"/><path d="M12 9v5M12 17.5h.01"/></svg>',
  globe: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c2.4 2.5 3.6 5.5 3.6 9s-1.2 6.5-3.6 9c-2.4-2.5-3.6-5.5-3.6-9S9.6 5.5 12 3z"/></svg>',
  chart: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 19V5M4 19h16"/><path d="M7 15l3-4 3 2 4-6"/><circle cx="7" cy="15" r="1"/><circle cx="10" cy="11" r="1"/><circle cx="13" cy="13" r="1"/><circle cx="17" cy="7" r="1"/></svg>',
  folder: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M3 7a2 2 0 0 1 2-2h5l2 2h7a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/></svg>',
  upload: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 16V4"/><path d="M7 9l5-5 5 5"/><path d="M4 20h16"/></svg>',
  download: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 4v12"/><path d="M7 11l5 5 5-5"/><path d="M4 20h16"/></svg>',
};

/* ------------------------------------------------------------------ state */

function getChartScheme() {
  try {
    const value = localStorage.getItem('mss-chart-scheme');
    return value === 'calm' ? 'calm' : 'semantic';
  } catch (e) {
    return 'semantic';
  }
}

const state = {
  me: null,
  chartScheme: getChartScheme(),
  clusters: [],
  schemes: [],
  settings: {},
  histories: {},
  clusterHistory: {},
  batchGlobal: { jobs: [], errors: [], selected: null, detail: null, detailError: '', manualSelected: false },
  range: '6h',
  route: { name: 'sync' },
  confirmResolve: null,
  lastSignature: '',
  pollTimer: null,
};

class ApiError extends Error {
  constructor(message, status) { super(message); this.status = status; }
}

async function api(path, opts = {}) {
  const { headers, ...rest } = opts;
  const res = await fetch(path, {
    credentials: 'same-origin',
    ...rest,
    headers: { 'Content-Type': 'application/json', ...(headers || {}) },
  });
  let data = null;
  try { data = await res.json(); } catch (e) { /* ignore */ }
  if (res.status === 401) {
    if (path !== '/api/login') {
      state.me = null;
      renderLogin();
    }
    throw new ApiError((data && data.detail) || 'Требуется авторизация', 401);
  }
  if (!res.ok) {
    const msg = data && (data.detail || data.message) ? (data.detail || data.message) : `HTTP ${res.status}`;
    throw new ApiError(typeof msg === 'string' ? msg : JSON.stringify(msg), res.status);
  }
  return data;
}

/* ------------------------------------------------------------------ boot */

function routeFromHash() {
  const raw = location.hash.replace(/^#\/?/, '');
  if (raw === 'batch') return { name: 'batch' };
  const m = raw.match(/^cluster\/(\d+)$/);
  if (m) return { name: 'cluster', id: Number(m[1]) };
  return { name: 'sync' };
}

function navigate(hash) {
  if (location.hash === hash) {
    state.route = routeFromHash();
    render();
  } else {
    location.hash = hash;
  }
}

async function refreshAll() {
  const data = await api('/api/state');
  state.me = data.me;
  state.clusters = data.clusters;
  state.schemes = data.schemes;
  state.settings = data.settings;
  await loadHistories();
}

async function loadHistories() {
  await Promise.all(state.schemes.map(async (s) => {
    try {
      const h = await api(`/api/schemes/${s.id}/history?range=${state.range}`);
      const points = h.points || [];
      if (points.length || !(state.histories[s.id] || []).length) {
        state.histories[s.id] = points;
      }
    } catch (e) {
      if (!state.histories[s.id]) state.histories[s.id] = [];
    }
  }));
}

async function init() {
  state.route = routeFromHash();
  try {
    const me = await api('/api/me');
    state.me = me.user;
    await refreshAll();
    render();
  } catch (e) {
    if (e.status !== 401) console.error(e);
    renderLogin();
  }
  window.addEventListener('hashchange', () => {
    state.route = routeFromHash();
    render();
  });
  state.pollTimer = setInterval(poll, 8000);
  window.addEventListener('resize', debounce(() => {
    if (!state.me) return;
    if (state.route.name === 'sync') {
      drawCharts();
    } else if (state.route.name === 'cluster') {
      const cluster = clusterById(state.route.id);
      if (cluster) drawClusterCharts(cluster);
    }
  }, 250));
}

let pollBusy = false;
async function poll() {
  if (!state.me || pollBusy) return;
  if ($('.modal-backdrop') || $('.popover')) return;
  pollBusy = true;
  try {
    await refreshAll();
    refreshView();
    if (state.route.name === 'sync') {
      drawCharts();
    } else if (state.route.name === 'cluster') {
      const cluster = clusterById(state.route.id);
      if (cluster) drawClusterCharts(cluster);
    } else if (state.route.name === 'batch') {
      await loadBatchJobs(true);
    }
  } catch (e) {
    if (e.status === 401) renderLogin();
  } finally {
    pollBusy = false;
  }
}

function debounce(fn, ms) {
  let t;
  return (...args) => { clearTimeout(t); t = setTimeout(() => fn(...args), ms); };
}

/* ------------------------------------------------------------------ login */

function renderLogin() {
  $('#app').innerHTML = `
    <div class="login-wrap">
      <div class="glass login-card">
        <div class="login-brand">
          <span class="brand-mark logo"><img src="/static/logo.svg" alt=""></span>
          <div><div class="t1">MinIO Sync</div><div class="t2">синхронизация и мониторинг</div></div>
        </div>
        <form data-form="login">
          <div class="field"><label>Логин</label>
            <input class="input" name="username" autocomplete="username" required autofocus></div>
          <div class="field"><label>Пароль</label>
            <input class="input" type="password" name="password" autocomplete="current-password" required></div>
          <div class="error" id="login-error"></div>
          <button class="btn btn-primary" type="submit">Войти</button>
        </form>
      </div>
    </div>`;
  localize($('#app'));
}

/* ------------------------------------------------------------------ shell */

function themeIcon() {
  return document.documentElement.dataset.theme === 'dark' ? icons.sun : icons.moon;
}

function schemeArrowAvailable(s) {
  if (!s) return false;
  if (s.type === 'site') {
    const st = s.status || {};
    const sites = st.sites || [];
    const online = sites.length
      ? sites.filter((site) => siteOnlineStatus(site) === true).length
      : (st.sites_online || 0);
    return sites.length > 0 && online === sites.length;
  }
  const st = s.status || {};
  const targetList = st.targets || [];
  const targetCluster = s.target ? clusterById(s.target.id) : null;
  const targetStatus = targetCluster
    ? targetCluster.status : (s.target ? s.target.status : null);
  const targetOffline = targetStatus === 'offline'
    || targetList.some((item) => item.state === 'offline');
  const targetUnknown = !targetOffline && (
    (Boolean(targetCluster || s.target) && targetStatus !== 'online')
    || targetList.length === 0
    || targetList.some((item) => item.state === 'unknown')
  );
  return targetList.length > 0 && !targetOffline && !targetUnknown;
}

function schemeReplicationActive(s) {
  return Boolean(s) && s.enabled !== false && schemeArrowAvailable(s);
}

function hasActiveSync() {
  return (state.schemes || []).some(schemeReplicationActive);
}

function batchJobIsActive(job) {
  if (!job || !job.id) return false;
  const status = String(job.status || '').toLowerCase();
  return Boolean(status) && !/complete|failed|cancel/i.test(status);
}

function hasActiveBatch() {
  const snapshotJobs = (state.clusters || []).flatMap((cluster) => (
    (((cluster.snapshot || {}).batch || {}).jobs) || []
  ));
  const loadedJobs = state.route.name === 'batch' && state.batchGlobal
    ? (state.batchGlobal.jobs || []) : [];
  return snapshotJobs.some(batchJobIsActive) || loadedJobs.some(batchJobIsActive);
}

function tabsHTML() {
  const me = state.me;
  const canOperate = me.role === 'admin' || me.role === 'operator';
  const syncActivity = hasActiveSync();
  const batchActivity = hasActiveBatch();
  const tabs = [];
  tabs.push(`<button class="${['tab', state.route.name === 'sync' ? 'active' : '',
    syncActivity ? 'has-activity' : ''].filter(Boolean).join(' ')}" data-nav="sync">Синхронизация<span class="tab-activity" aria-hidden="true"></span></button>`);
  tabs.push(`<button class="${['tab', state.route.name === 'batch' ? 'active' : '',
    batchActivity ? 'has-activity' : ''].filter(Boolean).join(' ')}" data-nav="batch">Batch<span class="tab-activity" aria-hidden="true"></span></button>`);
  for (const c of state.clusters) {
    const active = state.route.name === 'cluster' && state.route.id === c.id;
    const dot = c.status === 'online' ? 'ok' : c.status === 'offline' ? 'offline' : '';
    tabs.push(`<button class="tab ${active ? 'active' : ''}" data-nav="cluster" data-id="${c.id}">
      ${esc(c.name)}<span class="tab-dot ${dot}"></span></button>`);
  }
  if (canOperate) {
    tabs.push(`<button class="tab-add" data-act="add-cluster" title="Добавить кластер">+</button>`);
  }
  return tabs.join('');
}

function refreshTabs() {
  const nav = document.querySelector('.tabs');
  if (!nav) return;
  const scrollLeft = nav.scrollLeft;
  nav.innerHTML = tabsHTML();
  nav.scrollLeft = scrollLeft;
  localize(nav);
}

function shellHTML() {
  const me = state.me;
  const banner = me.must_change ? `
    <div class="banner">
      <span>Вы используете пароль по умолчанию — смените его.</span>
      <button class="btn btn-sm" data-act="change-password">Сменить пароль</button>
    </div>` : '';
  return `
    <header class="topbar glass">
      <div class="brand"><span class="brand-mark logo"><img src="/static/logo.svg"
        alt="MinIO Sync"></span><span>MinIO Sync</span></div>
      <nav class="tabs">${tabsHTML()}</nav>
      <div class="top-actions">
        <button class="icon-btn" data-act="theme" title="Сменить тему">${themeIcon()}</button>
        <button class="user-chip" data-act="user-menu">
          ${esc(me.username)}<span class="role-tag">${esc(me.role)}</span>
        </button>
      </div>
    </header>
    <div class="shell">${banner}<main class="main" id="view"></main></div>`;
}

function stateSignature() {
  return JSON.stringify({
    me: state.me,
    clusters: state.clusters.map((c) => [c.id, c.name, c.status, c.last_check_at,
      c.version, c.snapshot, c.buckets]),
    schemes: state.schemes.map((s) => [s.id, s.type, s.name, s.buckets, s.direction,
      s.enabled, s.last_error, s.pending_stuck, s.status, s.rules, s.sites]),
    settings: state.settings,
    range: state.range,
  });
}

function captureOpenDetails() {
  return $$('#view details[data-details-key]')
    .filter((element) => element.open)
    .map((element) => element.dataset.detailsKey);
}

function restoreOpenDetails(keys) {
  if (!keys.length) return;
  $$('#view details[data-details-key]').forEach((element) => {
    if (keys.includes(element.dataset.detailsKey)) element.open = true;
  });
}

function captureBucketSelection() {
  const checked = $$('.bucket-select:checked');
  if (!checked.length) return null;
  return {
    clusterId: checked[0].dataset.cluster,
    buckets: checked.map((cb) => cb.dataset.bucket),
  };
}

function restoreBucketSelection(selection) {
  if (!selection) return;
  const boxes = $$('.bucket-select');
  if (!boxes.length || boxes[0].dataset.cluster !== selection.clusterId) return;
  const selected = new Set(selection.buckets);
  boxes.forEach((cb) => { cb.checked = selected.has(cb.dataset.bucket); });
  updateBucketDeleteButton();
}

function render() {
  if (!state.me) { renderLogin(); return; }
  const scroll = window.scrollY;
  const openDetails = captureOpenDetails();
  const bucketSelection = captureBucketSelection();
  $('#app').innerHTML = shellHTML();
  renderView();
  restoreOpenDetails(openDetails);
  localize($('#app'));
  restoreBucketSelection(bucketSelection);
  updateBucketDeleteButton();
  state.lastSignature = stateSignature();
  window.scrollTo(0, scroll);
}

function refreshView(force = false) {
  if (!state.me) return;
  const signature = stateSignature();
  if (!force && signature === state.lastSignature) return;
  const scroll = window.scrollY;
  const openDetails = captureOpenDetails();
  const bucketSelection = captureBucketSelection();
  const tabs = $('.tabs');
  if (tabs) {
    const scrollLeft = tabs.scrollLeft;
    tabs.innerHTML = tabsHTML();
    tabs.scrollLeft = scrollLeft;
  }
  renderView();
  restoreOpenDetails(openDetails);
  localize($('#app'));
  restoreBucketSelection(bucketSelection);
  updateBucketDeleteButton();
  state.lastSignature = signature;
  window.scrollTo(0, scroll);
}

function renderView() {
  const view = $('#view');
  if (!view) return;
  if (state.route.name === 'batch') {
    renderBatchTab(view);
    return;
  }
  if (state.route.name === 'cluster') {
    const cluster = clusterById(state.route.id);
    if (!cluster) {
      view.innerHTML = `<div class="glass empty"><b>Кластер не найден</b>
        <button class="btn" data-nav="sync">К списку синхронизаций</button></div>`;
      return;
    }
    try {
      view.innerHTML = clusterView(cluster);
      drawClusterCharts(cluster);
      loadClusterHistory(cluster);
    } catch (error) {
      view.innerHTML = renderErrorCard(error, 'cluster view');
    }
  } else {
    try {
      view.innerHTML = syncView();
      drawCharts();
    } catch (error) {
      view.innerHTML = renderErrorCard(error, 'sync view');
    }
  }
}

/* ------------------------------------------------------------------ sync view */

function clusterById(id) { return state.clusters.find((c) => c.id === Number(id)); }
function bucketOf(cluster, name) { return (cluster.buckets || []).find((b) => b.name === name); }

function canOperate() {
  return state.me && (state.me.role === 'admin' || state.me.role === 'operator');
}
function isAdmin() { return state.me && state.me.role === 'admin'; }

function schemePill(s) {
  if (s.type === 'site' && !s.enabled) return ['bad', 'Не настроена'];
  if (s.type !== 'site' && !s.enabled) return ['warn', 'На паузе'];
  if (s.last_error) return ['bad', 'Ошибка'];
  if (s.pending_stuck) return ['warn', 'Очередь стоит'];
  if (s.type === 'site') {
    const metrics = (s.status && s.status.metrics) || {};
    if ((s.status && s.status.sites || []).some((site) => siteOnlineStatus(site) === false)) {
      return ['bad', 'Сайт offline'];
    }
    if (((metrics.errors_last_hour || 0) + (metrics.failed_count || 0)) > 0) {
      return ['bad', 'Есть ошибки'];
    }
    if ((metrics.pending_count || 0) > 0) return ['accent', 'Синхронизация'];
    return ['ok', 'Активна'];
  }
  const targets = (s.status && s.status.targets) || [];
  const targetCluster = clusterById(s.target && s.target.id);
  if ((targetCluster && targetCluster.status === 'offline')
      || targets.some((t) => t.state === 'offline')) return ['bad', 'Цель offline'];
  if ((s.rules || []).some((rule) => rule.missing)) return ['bad', 'Правило отсутствует'];
  if ((s.status && s.status.failed_count) > 0) return ['bad', 'Есть ошибки'];
  if ((s.status && s.status.pending_count) > 0) return ['accent', 'Синхронизация'];
  return ['ok', 'Активна'];
}

function siteOnlineStatus(site) {
  const cluster = site && site.cluster_id ? clusterById(site.cluster_id) : null;
  if (cluster) return cluster.status === 'online';
  return site ? site.online : undefined;
}

function nodeChip(node, clusterOnline = true) {
  const online = clusterOnline && node.state === 'online';
  const name = node.host || node.endpoint || '—';
  return `<div class="node-chip" title="${esc(node.endpoint || '')}">
    <span class="dot ${online ? 'ok' : 'bad'}"></span>
    <span class="host">${esc(name)}</span>
    <span class="state faint">${clusterOnline
      ? `${node.drives_online}/${node.drives_total}` : 'offline'}</span>
  </div>`;
}

function clusterBox(clusterRef, role, full) {
  if (!clusterRef && !full) {
    return `<div class="cluster-box offline">
      <div class="cluster-box-head">
        <span class="dot bad"></span>
        <span class="name">Цель не подключена</span>
        <span class="role">${esc(role)}</span>
      </div>
      <div class="node-list">
        <div class="node-chip faint">добавьте целевой кластер</div>
      </div>
    </div>`;
  }
  const name = full ? full.name : (clusterRef ? clusterRef.name : '—');
  const cap = (full && full.snapshot && full.snapshot.capacity) || {};
  const nodes = (full && full.snapshot && full.snapshot.nodes) || [];
  const online = full
    ? full.status === 'online'
    : Boolean(clusterRef && clusterRef.status === 'online');
  const usedPct = pct(cap.used_bytes || 0, cap.total_bytes || 0);
  const shown = nodes.slice(0, 8);
  const more = nodes.length > shown.length
    ? `<div class="node-chip faint">+${nodes.length - shown.length} ${isEnglish() ? 'more' : 'ещё'}</div>` : '';
  return `<div class="cluster-box ${online ? '' : 'offline'}">
    <div class="cluster-box-head">
      <span class="dot ${online ? 'ok' : 'bad'}"></span>
      <span class="name">${esc(name)}</span>
      <span class="role">${role}</span>
    </div>
    <div class="node-list">
      ${shown.length ? shown.map((node) => nodeChip(node, online)).join('') + more
        : `<div class="node-chip faint">нет данных об узлах</div>`}
    </div>
    <div class="cap-line">
      <div class="cap-bar"><span style="width:${usedPct.toFixed(1)}%"></span></div>
      <span>${fmtBytes(cap.used_bytes || 0)} / ${fmtBytes(cap.total_bytes || 0)}</span>
    </div>
  </div>`;
}

function arrowSVG(s) {
  const both = s.direction === 'both';
  const active = s.enabled !== false && s.available !== false;
  const id = `arrow-${s.id}`;
  const p1 = `${id}-p1`;
  const p2 = `${id}-p2`;
  const marker = (mid, color) => `
    <marker id="${mid}" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
      <path d="M0,0 L10,5 L0,10 z" fill="${color}"/>
    </marker>`;
  const accent = 'var(--accent)';
  const accent2 = 'var(--accent-2)';
  const topPath = both ? 'M10,38 C80,8 180,8 250,38' : 'M10,50 C80,20 180,20 250,50';
  const bottomPath = 'M250,62 C180,92 80,92 10,62';
  const particles = (path, count, dur) => Array.from({ length: count }, (_, i) => `
    <circle r="2.6" class="particle">
      <animateMotion dur="${dur}s" repeatCount="indefinite" begin="${(i * dur) / count}s">
        <mpath href="#${path}"/>
      </animateMotion>
    </circle>`).join('');
  return `<svg class="sync-arrow ${active ? '' : 'paused'}" viewBox="0 0 260 100" preserveAspectRatio="xMidYMid meet">
    <defs>
      <linearGradient id="${id}-g1" x1="0" y1="0" x2="1" y2="0">
        <stop offset="0" stop-color="${accent}"/><stop offset="1" stop-color="${accent2}"/>
      </linearGradient>
      ${marker(`${id}-m1`, accent2)}
      ${marker(`${id}-m2`, accent)}
    </defs>
    <path id="${p1}" class="arrow-path" d="${topPath}" stroke="url(#${id}-g1)"
      marker-end="url(#${id}-m1)"/>
    ${both ? `<path id="${p2}" class="arrow-path" d="${bottomPath}" stroke="url(#${id}-g1)"
      marker-end="url(#${id}-m2)"/>` : ''}
    ${active ? particles(p1, 3, 2.6) : ''}
    ${active && both ? particles(p2, 3, 2.6) : ''}
  </svg>`;
}

function metricTile(k, v, s, cls = '') {
  return `<div class="metric ${cls}"><span class="k">${esc(k)}</span>
    <span class="v">${v}</span><span class="s">${esc(s)}</span></div>`;
}

const DIAG_LABELS = {
  ok: 'ok', cache: 'кэш', lag: 'очередь', check: 'проверить', error: 'ошибка',
  external: 'нет цели',
};
const DIAG_PILL = {
  ok: 'ok', cache: 'warn', lag: 'warn', check: 'bad', error: 'bad', external: 'warn',
};

function diagPill(diagnosis) {
  if (!diagnosis || !diagnosis.level) return '<span class="faint">—</span>';
  const label = DIAG_LABELS[diagnosis.level] || diagnosis.level;
  const cls = DIAG_PILL[diagnosis.level] || '';
  return `<span class="pill ${cls}" title="${esc(diagnosis.text || '')}">${esc(label)}</span>`;
}

function checklistValue(item) {
  if (item.kind === 'count_bytes') {
    return `${fmtNum.format(item.count || 0)} ${isEnglish() ? 'objects' : 'объектов'} `
      + `· ${fmtBytes(item.bytes || 0)}`;
  }
  if (item.kind === 'count') return fmtNum.format(item.count || 0);
  if (item.kind === 'bytes') return fmtBytes(item.bytes || 0);
  return item.text || '';
}

function diagBlock(divergence, key) {
  const diag = (divergence && divergence.diagnosis) || null;
  const items = (divergence && divergence.checklist) || [];
  if (!diag || (!diag.text && !items.length)) return '';
  const level = diag.level || 'ok';
  const cls = level === 'ok' ? 'diag-ok'
    : (['error', 'check'].includes(level) ? 'diag-bad' : 'diag-warn');
  const icon = level === 'ok' ? icons.check : icons.warn;
  const marks = { ok: '✓', warn: '!', bad: '×', muted: '–' };
  return `<details class="diag-block ${cls}" data-details-key="diag-${key}">
    <summary>${icon}<span><strong>Диагностика:</strong> ${esc(diag.text || '')}</span>
      <span class="diag-caret">▾</span></summary>
    ${items.length ? `<div class="diag-list">${items.map((item) => `
      <div class="diag-item ${item.level || 'ok'}">
        <span class="diag-mark">${marks[item.level] || marks.muted}</span>
        <span class="diag-label">${esc(item.label)}</span>
        <span class="diag-value">${esc(checklistValue(item))}</span>
        ${item.hint ? `<span class="diag-hint">${esc(item.hint)}</span>` : ''}
      </div>`).join('')}</div>` : ''}
  </details>`;
}

function bucketRowsFor(s) {
  const source = clusterById(s.source && s.source.id);
  const target = clusterById(s.target && s.target.id);
  const statusBuckets = (s.status && s.status.buckets) || [];
  const names = statusBuckets.length ? statusBuckets.map((b) => b.bucket) : (s.buckets || []);
  const divMap = {};
  ((s.divergence && s.divergence.buckets) || []).forEach((item) => {
    divMap[item.bucket] = item.diagnosis;
  });
  return names.map((name) => {
    const bucketStatus = statusBuckets.find((b) => b.bucket === name) || {};
    const rules = (s.rules || []).filter((r) => r.bucket === name);
    const forward = rules.find((r) => r.owner === 'a');
    const remote = (forward && forward.remote_bucket) || name;
    const src = source ? bucketOf(source, name) : null;
    const tgt = target ? bucketOf(target, remote) : null;
    const srcSize = (src && src.size_bytes) || 0;
    const tgtSize = (tgt && tgt.size_bytes) || 0;
    const srcObjects = (src && src.objects) || 0;
    const tgtObjects = (tgt && tgt.objects) || 0;
    return {
      ...bucketStatus, name, remote, rules,
      srcSize, tgtSize, srcObjects, tgtObjects,
      deltaSize: srcSize - tgtSize,
      deltaObjects: srcObjects - tgtObjects,
      missing: rules.filter((r) => r.missing).length,
      diagnosis: divMap[name] || null,
    };
  });
}

function ruleTargetStatus(scheme, rule, source, target) {
  const st = rule.status || {};
  const ownerCluster = rule.owner === 'a' ? source : target;
  const destCluster = rule.owner === 'a' ? target : source;
  const ownerStatus = ownerCluster ? ownerCluster.status : null;
  const destStatus = destCluster ? destCluster.status : null;
  const offline = destStatus === 'offline' || st.state === 'offline';
  const unknown = !offline && (
    ownerStatus !== 'online'
    || destStatus !== 'online'
    || Boolean(rule.last_error)
    || !st.state
    || st.state === 'unknown'
  );
  return {
    offline,
    unknown,
    dot: offline ? 'bad' : unknown ? 'warn' : 'ok',
    text: offline ? 'офлайн' : unknown ? 'нет данных' : 'онлайн',
  };
}

function schemeCard(s) {
  if (s.type === 'site') return siteSchemeCard(s);
  const a = clusterById(s.source && s.source.id);
  const b = clusterById(s.target && s.target.id);
  const targetRef = s.target || {
    id: null,
    name: s.target_endpoint || 'Цель не подключена',
    endpoint: s.target_endpoint || '',
    status: 'unknown',
    insecure: 0,
  };
  const st = s.status || {};
  const targetList = st.targets || [];
  const targetClusterStatus = b ? b.status : (s.target ? s.target.status : null);
  const targetClusterOffline = targetClusterStatus === 'offline';
  const targetClusterUnknown = Boolean(b || s.target)
    && targetClusterStatus !== 'online';
  const targetOffline = targetClusterOffline
    || targetList.some((t) => t.state === 'offline');
  const targetUnknown = !targetOffline && (
    targetClusterUnknown
    || targetList.length === 0
    || targetList.some((t) => t.state === 'unknown')
  );
  const latency = !targetOffline && !targetUnknown && targetList.length
    ? Math.max(...targetList.map((t) => t.latency_ms || 0)) : 0;
  const rows = bucketRowsFor(s);
  const deltaSize = rows.reduce((acc, r) => acc + r.deltaSize, 0);
  const deltaObjects = rows.reduce((acc, r) => acc + r.deltaObjects, 0);
  const [pillClass, pillText] = schemePill(s);
  const errors = (s.last_error || '').split(' | ').filter(Boolean);
  const flags = Array.from(new Set((s.rules || []).flatMap((r) => r.flags || [])));
  const missing = (s.rules || []).filter((r) => r.missing).length;
  const can = canOperate();
  const resyncActive = Boolean((st.resync || []).length);
  const batchActive = Boolean(s.batch_active);
  const bucketLabel = (s.buckets || []).length === 1
    ? s.buckets[0] : bucketCountLabel((s.buckets || []).length);

  const actions = can ? `
    <button class="btn btn-sm" data-act="scheme-refresh" data-id="${s.id}" title="Обновить сейчас">${icons.refresh}</button>
    <button class="btn btn-sm" data-act="scheme-diagnose" data-id="${s.id}" title="Свежая проверка MinIO">${icons.check} Проверить</button>
    <button class="btn btn-sm" data-act="add-scheme" data-source="${s.source ? s.source.id : ''}"
      data-target="${s.target ? s.target.id : ''}" title="Добавить бакет или правило">${icons.plus} Добавить</button>
    ${s.enabled
      ? `<button class="btn btn-sm" data-act="scheme-disable" data-id="${s.id}">${icons.pause} Пауза</button>`
      : `<button class="btn btn-sm btn-warn" data-act="scheme-enable" data-id="${s.id}">${icons.play} Включить</button>`}
    <button class="btn btn-sm${resyncActive ? ' active' : ''}" data-act="scheme-resync" data-id="${s.id}" title="Перереплицировать существующие объекты">Resync</button>
    ${schemeActionsMenu(s, true)}` : '';

  const resync = st.resync || [];
  const resyncBanner = resync.length ? `<div class="resync-panel">${resync.map((item) => {
    const targets = item.info || [];
    const head = `<div class="resync-head">${icons.sync}<span>Resync: <span class="mono">${esc(item.bucket || '')}</span></span></div>`;
    return head + targets.map((target) => {
      const done = Number(target.replicationCount) || 0;
      const total = Number(item.total_objects) || 0;
      const size = Number(target.completedReplicationSize) || 0;
      const totalBytes = Number(item.total_bytes) || 0;
      const failed = Number(target.failedReplicationCount) || 0;
      const pct = total > 0
        ? Math.min(100, (done / total) * 100)
        : (totalBytes > 0 ? Math.min(100, (size / totalBytes) * 100) : null);
      return `<div class="resync-item">
        <div class="resync-line">
          <span class="resync-status">${esc(target.resyncStatus || 'Running')}</span>
          ${pct !== null ? `<b>${pct.toFixed(1)}%</b>` : ''}
          <span class="faint">${fmtNum.format(done)}${total ? ` / ~${fmtNum.format(total)}` : ''} объектов</span>
          <span class="faint">${fmtBytes(size)}${totalBytes ? ` / ~${fmtBytes(totalBytes)}` : ''}</span>
          <span class="${failed ? 'resync-failed' : 'faint'}">ошибок: ${fmtNum.format(failed)}</span>
        </div>
        ${pct !== null ? `<div class="resync-progress"><div class="resync-progress-fill" style="width:${pct.toFixed(1)}%"></div></div>` : ''}
        <div class="resync-meta faint">
          ${target.startTime ? `${isEnglish() ? 'start' : 'старт'}: ${fmtDate(target.startTime)}` : ''}
          ${target.object ? ` · ${isEnglish() ? 'current object' : 'текущий объект'}: <span class="mono">${esc(target.object)}</span>` : ''}
        </div>
      </div>`;
    }).join('');
  }).join('')}</div>` : '';

  const errorBlock = (errors.length || s.pending_stuck || missing)
    ? `<div class="scheme-errors">
        ${s.pending_stuck ? `<div class="error-line">${icons.warn}<span>Очередь не уменьшается дольше ${state.settings.pending_warn_minutes || 15} мин.</span></div>` : ''}
        ${missing ? `<div class="error-line">${icons.warn}<span>Правил не найдено в MinIO: ${missing}. Возможно, они удалены извне.</span></div>` : ''}
        ${errors.map((e) => `<div class="error-line">${icons.warn}<span>${esc(e)}</span></div>`).join('')}
      </div>` : '';

  const bucketTable = rows.length ? `
    <table class="delta-table">
      <thead><tr><th>Бакет</th><th class="num">Источник</th><th class="num">Приёмник</th>
        <th class="num">Δ размер</th><th class="num">Δ объектов</th><th class="num">Очередь</th>
        <th class="num">Ошибки за час</th><th class="num">Повторы / MRF</th>
        <th class="num">Правила</th><th>Диагностика</th></tr></thead>
      <tbody>${rows.map((r) => {
        const queueTitle = isEnglish()
          ? `Retries: hour ${r.queue_retries_last_hour || 0}, total ${r.queue_retries_total || 0}; `
            + `queue errors: hour ${r.queue_errors_last_hour || 0}, total ${r.queue_errors_total || 0}; `
            + `MRF failed 5m: ${r.mrf_failed_last5min || 0}, dropped: ${r.mrf_dropped_count || 0}`
          : `Повторы: за час ${r.queue_retries_last_hour || 0}, всего ${r.queue_retries_total || 0}; `
            + `ошибки очереди: за час ${r.queue_errors_last_hour || 0}, всего ${r.queue_errors_total || 0}; `
            + `MRF failed 5м: ${r.mrf_failed_last5min || 0}, сброшено: ${r.mrf_dropped_count || 0}`;
        return `<tr>
        <td class="mono">${esc(r.name)}${r.remote !== r.name ? `<div class="faint" style="font-size:10.5px">→ ${esc(r.remote)}</div>` : ''}</td>
        <td class="num">${fmtBytes(r.srcSize)} · ${fmtNum.format(r.srcObjects)}</td>
        <td class="num">${fmtBytes(r.tgtSize)} · ${fmtNum.format(r.tgtObjects)}</td>
        <td class="num ${r.deltaSize > 0 ? 'delta-pos' : r.deltaSize < 0 ? 'delta-neg' : 'delta-zero'}">${r.deltaSize > 0 ? '+' : ''}${fmtBytes(r.deltaSize)}</td>
        <td class="num ${r.deltaObjects > 0 ? 'delta-pos' : r.deltaObjects < 0 ? 'delta-neg' : 'delta-zero'}">${r.deltaObjects > 0 ? '+' : ''}${fmtNum.format(r.deltaObjects)}</td>
        <td class="num">${fmtBytes(r.pending_bytes || 0)}<div class="faint" style="font-size:10.5px">${fmtNum.format(r.pending_count || 0)} об.</div>${r.rules.length > 1 ? `<div class="faint" style="font-size:10px">${isEnglish() ? 'shared across rules' : 'общая для правил'}</div>` : ''}</td>
        <td class="num ${(r.failed_count || 0) > 0 ? 'delta-pos' : 'delta-zero'}">${fmtNum.format(r.failed_count || 0)}</td>
        <td class="num" title="${esc(queueTitle)}">${fmtNum.format(r.queue_retries_last_hour || 0)}
          <div class="faint" style="font-size:10.5px">MRF: ${fmtNum.format(r.mrf_failed_last5min || 0)}</div></td>
        <td class="num">${r.rules.length}${r.missing ? ` <span class="pill bad">−${r.missing}</span>` : ''}</td>
        <td>${diagPill(r.diagnosis)}</td>
      </tr>`;
      }).join('')}</tbody>
    </table>` : '';

  const ruleArnCounts = {};
  (s.rules || []).forEach((r) => {
    const key = (r.status && r.status.arn) || r.arn || `${r.bucket}:${r.owner}:${r.id}`;
    ruleArnCounts[key] = (ruleArnCounts[key] || 0) + 1;
  });
  const rulesTable = (s.rules || []).length ? `
    <details class="rules-details" data-details-key="rules-${s.id}">
      <summary>Правила (${s.rules.length})</summary>
      <div class="table-wrap"><table class="table">
        <thead><tr><th>Бакет</th><th>Сторона</th><th class="num">Приоритет</th>
          <th>Фильтр</th><th>Опции</th><th>Статус</th><th>Цель</th>
          <th class="num">Реплицировано</th><th class="num">Ошибки (час / всего)</th>
          <th></th></tr></thead>
        <tbody>${s.rules.map((r) => {
          const st = r.status || {};
          const filter = [r.prefix ? `prefix: ${r.prefix}` : '',
            r.tags ? `tags: ${r.tags}` : ''].filter(Boolean).join(' · ') || '—';
          const opts = [...(r.flags || []), r.storage_class,
            r.sync_mode ? 'sync' : ''].filter(Boolean).join(', ') || '—';
          const targetStatus = ruleTargetStatus(s, r, a, b);
          const destOffline = targetStatus.offline;
          const destUnknown = targetStatus.unknown;
          const state = r.missing ? '<span class="pill bad">нет в MinIO</span>'
            : destOffline ? '<span class="pill bad">офлайн</span>'
              : !r.enabled ? '<span class="pill warn">выключено</span>'
                : destUnknown ? '<span class="pill warn">нет данных</span>'
                  : '<span class="pill ok">активно</span>';
          const targetKey = st.arn || r.arn || `${r.bucket}:${r.owner}:${r.id}`;
          const sharedTarget = (ruleArnCounts[targetKey] || 0) > 1;
          const latency = Number(st.latency_ms) || 0;
          const latencyMax = Number(st.latency_max_ms) || 0;
          const ms = isEnglish() ? 'ms' : 'мс';
          const targetDot = targetStatus.dot;
          const targetText = targetStatus.text;
          return `<tr>
            <td class="bname">${esc(r.bucket)}${r.remote_bucket && r.remote_bucket !== r.bucket
              ? ` → ${esc(r.remote_bucket)}` : ''}</td>
            <td>${r.owner === 'a'
              ? `${esc(s.source ? s.source.name : 'A')} →`
              : `← ${esc(targetRef.name)}`}</td>
            <td class="num">${r.priority}</td>
            <td class="mono" style="font-size:11.5px">${esc(filter)}</td>
            <td class="mono" style="font-size:11.5px">${esc(opts)}</td>
            <td>${state}</td>
            <td>
              <div class="target-state"><span class="dot ${targetDot}"
                title="${esc(targetText)}" aria-label="${esc(targetText)}"></span>
                ${!destOffline && !destUnknown && st.latency_ms !== undefined ? `<span class="faint" style="font-size:10.5px">${fmtNum.format(latency)} ${esc(ms)}</span>` : ''}
              </div>
              <div class="mono" style="font-size:11px">${esc(st.endpoint || r.arn || '—')}</div>
              <div class="faint" style="font-size:10.5px">${esc(st.target_bucket || r.remote_bucket || r.bucket)}</div>
            </td>
            <td class="num">${fmtNum.format(st.replicated_count || 0)}
              <div class="faint" style="font-size:10.5px">${fmtBytes(st.replicated_bytes || 0)}</div>
              ${sharedTarget ? `<div class="faint" style="font-size:10px">${isEnglish() ? 'shared across target' : 'общие по цели'}</div>` : ''}
            </td>
            <td class="num ${(st.failed_count || 0) > 0 || (st.failed_total_count || 0) > 0 ? 'delta-pos' : 'delta-zero'}">${fmtNum.format(st.failed_count || 0)} / ${fmtNum.format(st.failed_total_count || 0)}
              <div class="faint" style="font-size:10.5px">${fmtBytes(st.failed_bytes || 0)} / ${fmtBytes(st.failed_bytes_total || 0)}</div>
            </td>
            <td class="row-actions">
              <div class="rule-actions-stack">
                ${can ? `<button class="btn btn-sm" data-act="rule-edit" data-group="${s.id}"
                  data-rule="${r.id}">Изменить</button>` : ''}
                <button class="btn btn-sm" data-act="rule-details" data-group="${s.id}"
                  data-rule="${r.id}">Подробнее</button>
              </div>
              ${can ? `<button class="btn btn-sm btn-danger" data-act="rule-delete" data-group="${s.id}"
                data-rule="${r.id}" title="Удалить правило">${icons.trash}</button>` : ''}
            </td>
          </tr>`;
        }).join('')}</tbody>
      </table></div>
    </details>` : '';

  const priorities = Array.from(new Set((s.rules || []).map((r) => r.priority)));

  return `<section class="glass scheme-card" data-scheme="${s.id}">
    <div class="scheme-head">
      <div class="scheme-title">
        <h2>${esc(s.source ? s.source.name : '?')} → ${esc(targetRef.name)}</h2>
        <span class="bucket">${esc(bucketLabel)}</span>
        <span class="pill ${pillClass}">${pillText}</span>
        <span class="pill">${s.direction === 'both' ? 'двусторонняя' : 'однонаправленная'}</span>
        ${s.enabled ? '' : '<span class="pill warn">пауза</span>'}
      </div>
      <div class="scheme-actions">${actions}</div>
    </div>

    <div class="scheme-visual">
      ${clusterBox(s.source, 'источник', a)}
      <div class="arrow-zone">
        ${arrowSVG({
          ...s,
          available: schemeArrowAvailable(s),
        })}
        <div class="arrow-label">${esc(bucketLabel)}</div>
        <div class="arrow-flags">${flags.slice(0, 4).map((f) => `<span class="flag">${esc(f)}</span>`).join('')}${flags.length > 4 ? `<span class="flag">+${flags.length - 4}</span>` : ''}</div>
        <div class="direction-note">${s.direction === 'both' ? 'в обе стороны' : 'слева направо'}</div>
      </div>
      ${clusterBox(targetRef, 'приёмник', b)}
    </div>

    ${resyncBanner}

    <div class="scheme-metrics">
      ${metricTile('В очереди', fmtBytes(st.pending_bytes || 0), `${fmtNum.format(st.pending_count || 0)} объектов`, (st.pending_count || 0) > 0 ? 'warn' : '')}
      ${metricTile('Скорость', fmtRate(st.rate_bps || 0), 'текущая репликация')}
      ${metricTile('Ошибки за час', fmtNum.format(st.failed_count || 0),
        `${fmtBytes(st.failed_bytes || 0)} за час`
          + ((st.failed_total_count || 0) || (st.failed_bytes_total || 0)
            ? ` · всего: ${fmtNum.format(st.failed_total_count || 0)} / ${fmtBytes(st.failed_bytes_total || 0)}`
            : ''),
        (st.failed_count || 0) > 0 ? 'bad' : 'good')}
      ${metricTile('Цель', targetOffline ? 'офлайн' : targetUnknown ? 'проверка' : 'онлайн',
        latency ? `${latency} мс задержка` : 'нет задержки',
        targetOffline ? 'bad' : targetUnknown ? '' : 'good')}
      ${metricTile('Реплицировано', fmtNum.format(st.replicated_count || 0), fmtBytes(st.replicated_bytes || 0))}
      ${metricTile('Расхождение', `${deltaSize > 0 ? '+' : ''}${fmtBytes(deltaSize)}`, `${deltaObjects > 0 ? '+' : ''}${fmtNum.format(deltaObjects)} объектов`, deltaSize === 0 && deltaObjects === 0 ? 'good' : '')}
    </div>

    ${schemeCharts(s)}

    ${diagBlock(s.divergence, s.id)}
    ${bucketTable}
    ${rulesTable}
    <div class="faint" style="font-size:11.5px;margin-top:-6px">
      приоритеты ${priorities.join(', ') || '—'} · обновлено ${fmtDate(st.updated_at)}
    </div>

    ${errorBlock}
  </section>`;
}

function siteLabel(site) {
  if (site.cluster_id) {
    const cluster = clusterById(site.cluster_id);
    if (cluster) return cluster.name;
  }
  return site.name || site.endpoint || '—';
}

function siteCluster(site) {
  return site.cluster_id ? clusterById(site.cluster_id) : null;
}

function siteEndpoint(site) {
  const cluster = siteCluster(site);
  return (cluster && cluster.endpoint) || site.endpoint || '';
}

function siteSchemeCard(s) {
  const st = s.status || {};
  const metrics = st.metrics || {};
  const sites = st.sites || [];
  const primary = s.source ? clusterById(s.source.id) : null;
  const primaryId = s.source ? s.source.id : null;
  const others = sites.filter((site) => site.cluster_id !== primaryId);
  const orderedSites = [
    ...sites.filter((site) => site.cluster_id === primaryId), ...others,
  ];
  const siteNames = orderedSites.map(siteLabel);
  const title = s.name || (siteNames.length ? siteNames.join(' ↔ ') : 'Site replication');
  const [pillClass, pillText] = schemePill(s);
  const can = canOperate();
  const errors = (s.last_error || '').split(' | ').filter(Boolean);
  const sitesOnline = sites.length
    ? sites.filter((site) => siteOnlineStatus(site) === true).length
    : (st.sites_online || 0);
  const sitesTotal = st.sites_total || sites.length;
  const divergence = s.divergence || {};
  const divSites = divergence.sites || [];
  const divBuckets = divergence.buckets || [];

  const actions = can ? `
    <button class="btn btn-sm" data-act="scheme-refresh" data-id="${s.id}" title="Обновить">${icons.refresh}</button>
    <button class="btn btn-sm" data-act="scheme-diagnose" data-id="${s.id}" title="Свежая проверка MinIO">${icons.check} Проверить</button>
    ${s.enabled ? `<button class="btn btn-sm" data-act="scheme-resync" data-id="${s.id}" title="Resync на все сайты">Resync</button>` : ''}
    ${schemeActionsMenu(s, isAdmin())}` : '';

  const otherOffline = others.some((site) => siteOnlineStatus(site) === false);
  const otherUnknown = others.some((site) => siteOnlineStatus(site) === null
    || siteOnlineStatus(site) === undefined);
  const otherDot = !others.length || otherUnknown ? '' : otherOffline ? 'bad' : 'ok';
  const otherPanel = `<div class="cluster-box">
    <div class="cluster-box-head">
      <span class="dot ${otherDot}"></span>
      <span class="name">Сайты</span><span class="role">${others.length}</span>
    </div>
    <div class="node-list">${others.length ? others.map((site) => {
      const siteUp = siteOnlineStatus(site);
      return `<div class="node-chip">
        <span class="dot ${siteUp === false ? 'bad' : siteUp === null || siteUp === undefined ? '' : 'ok'}"></span>
        <span class="host">${esc(siteLabel(site))}</span>
        <span class="state faint">${esc(siteEndpoint(site))}</span></div>`;
    }).join('')
      : '<div class="node-chip faint">нет данных</div>'}</div>
  </div>`;

  const sitesTable = sites.length ? `<table class="delta-table">
    <thead><tr><th>Сайт</th><th>Endpoint</th><th>Состояние</th>
      <th class="num">Бакеты</th><th class="num">IAM</th></tr></thead>
    <tbody>${sites.map((site) => {
      const stats = site.stats || {};
      const siteUp = siteOnlineStatus(site);
      const stateText = siteUp === null || siteUp === undefined
        ? 'неизвестно' : siteUp ? 'online' : 'offline';
      const dot = siteUp === false ? 'bad'
        : siteUp === null || siteUp === undefined ? '' : 'ok';
      const clusterEndpoint = siteEndpoint(site);
      const minioEndpoint = site.endpoint && site.endpoint !== clusterEndpoint
        ? site.endpoint : '';
      return `<tr><td>${esc(siteLabel(site))}</td>
        <td class="mono" style="font-size:11.5px">${esc(clusterEndpoint)}
          ${minioEndpoint ? `<div class="faint" style="font-size:10.5px">site: ${esc(minioEndpoint)}</div>` : ''}
        </td>
        <td><span class="dot ${dot}" style="display:inline-block;margin-right:6px"></span>${stateText}</td>
        <td class="num">${fmtNum.format(stats.ReplicatedBuckets || 0)} / ${fmtNum.format(stats.TotalBucketsCount || 0)}</td>
        <td class="num">${fmtNum.format(stats.ReplicatedIAMPolicies || 0)} / ${fmtNum.format(stats.TotalIAMPoliciesCount || 0)}</td></tr>`;
    }).join('')}</tbody></table>` : '';

  const divergenceTable = divSites.length > 1 && divBuckets.length ? `
    <div class="card-head" style="margin-top:4px">
      <h3 style="font-size:15px">Расхождение по бакетам</h3>
      <span class="faint" style="font-size:11.5px">usage-кэш MinIO, может отставать</span>
    </div>
    <div class="table-wrap"><table class="table">
      <thead><tr><th>Бакет</th>
        ${divSites.map((site) => `<th class="num">${esc(site.name)}</th>`).join('')}
        <th class="num">Δ размер</th><th class="num">Δ объектов</th></tr></thead>
      <tbody>${divBuckets.map((bucket) => `<tr>
        <td class="bname">${esc(bucket.bucket)}
          ${(bucket.missing || []).length
            ? `<div class="pill bad" style="margin-top:3px">нет: ${esc(bucket.missing.join(', '))}</div>`
            : ''}</td>
        ${divSites.map((site) => {
          const cell = (bucket.sites || [])
            .find((item) => item.cluster_id === site.cluster_id) || {};
          return `<td class="num">${cell.present === false
            ? '<span class="faint">—</span>'
            : `${fmtBytes(cell.size_bytes || 0)}
               <div class="faint" style="font-size:10.5px">${fmtNum.format(cell.objects || 0)} об.</div>`}</td>`;
        }).join('')}
        <td class="num ${(bucket.delta_size || 0) > 0 ? 'delta-pos' : 'delta-zero'}">
          ${fmtBytes(bucket.delta_size || 0)}</td>
        <td class="num ${(bucket.delta_objects || 0) > 0 ? 'delta-pos' : 'delta-zero'}">
          ${fmtNum.format(bucket.delta_objects || 0)}</td>
      </tr>`).join('')}</tbody>
    </table></div>` : '';

  const errorBlock = errors.length
    ? `<div class="scheme-errors">${errors.map((e) => `<div class="error-line">${icons.warn}<span>${esc(e)}</span></div>`).join('')}</div>`
    : '';

  return `<section class="glass scheme-card" data-scheme="${s.id}">
    <div class="scheme-head">
      <div class="scheme-title">
        <h2>${esc(title)}</h2>
        <span class="pill accent">site replication</span>
        <span class="pill ${pillClass}">${pillText}</span>
        <span class="pill ${s.replicate_ilm_expiry ? 'ok' : ''}">ILM expiry: ${s.replicate_ilm_expiry ? 'вкл' : 'выкл'}</span>
      </div>
      <div class="scheme-actions">${actions}</div>
    </div>

    <div class="scheme-visual">
      ${clusterBox(s.source, 'основной сайт', primary)}
      <div class="arrow-zone">
        ${arrowSVG({
          ...s,
          direction: 'both',
          available: schemeArrowAvailable(s),
        })}
        <div class="arrow-label">все бакеты и IAM</div>
        <div class="direction-note">active-active</div>
      </div>
      ${otherPanel}
    </div>

    <div class="scheme-metrics">
      ${metricTile('Сайты', `${sitesOnline} / ${sitesTotal}`, 'online / всего', sitesOnline === sitesTotal ? 'good' : 'warn')}
      ${metricTile('В очереди', fmtBytes(metrics.pending_bytes || 0), `${fmtNum.format(metrics.pending_count || 0)} объектов`, (metrics.pending_count || 0) > 0 ? 'warn' : '')}
      ${metricTile('Скорость', fmtRate(metrics.rate_bps || 0), 'текущая репликация')}
      ${metricTile('Реплицировано', fmtNum.format(metrics.replica_count || 0), fmtBytes(metrics.replica_bytes || 0))}
      ${metricTile('Ошибки за час',
        fmtNum.format((metrics.errors_last_hour || 0) + (metrics.failed_count || 0)),
        `${fmtBytes(metrics.failed_bytes || 0)} за час`
          + (((metrics.errors_total || 0) + (metrics.failed_total_count || 0)) > 0
            || (metrics.failed_bytes_total || 0) > 0
            ? ` · всего: ${fmtNum.format((metrics.errors_total || 0) + (metrics.failed_total_count || 0))}`
              + ` / ${fmtBytes(metrics.failed_bytes_total || 0)}`
            : ''),
        ((metrics.errors_last_hour || 0) + (metrics.failed_count || 0)) > 0 ? 'bad' : 'good')}
      ${metricTile('Бакеты', `${fmtNum.format(st.replicated_buckets || 0)} / ${fmtNum.format(st.buckets_total || 0)}`, 'реплицировано / всего')}
      ${metricTile('IAM', `${fmtNum.format(st.iam_replicated || 0)} / ${fmtNum.format(st.iam_total || 0)}`, 'политики')}
      ${metricTile('Расхождение', fmtBytes(divergence.total_delta_size || 0),
        `${fmtNum.format(divergence.total_delta_objects || 0)} объектов`
        + `${divergence.missing_buckets ? ` · ${isEnglish() ? 'buckets without data' : 'бакетов без данных'}: ${divergence.missing_buckets}` : ''}`,
        (divergence.total_delta_size || 0) > 0 ? 'warn' : 'good')}
    </div>

    ${schemeCharts(s)}

    ${sitesTable}
    ${diagBlock(divergence, s.id)}
    ${divergenceTable}
    ${errorBlock}
  </section>`;
}

function renderErrorCard(error, context = '') {
  console.error('UI render failed', context, error);
  const message = String(error && (error.stack || error.message || error) || 'unknown')
    .slice(0, 600);
  return `<section class="glass scheme-card">
    <div class="scheme-head">
      <div class="scheme-title">
        <h2>Ошибка отображения</h2>
        <span class="pill bad">UI error</span>
      </div>
      <div class="scheme-actions">
        <button class="btn btn-sm" data-act="reload-page">Перезагрузить</button>
      </div>
    </div>
    <div class="error-line">${icons.warn}<span>${esc(message)}</span></div>
  </section>`;
}

function safeSchemeCard(s) {
  try {
    return schemeCard(s);
  } catch (error) {
    return renderErrorCard(error, `scheme ${s && s.id}`);
  }
}

function chartCard(s, key, title, format) {
  return `<div class="chart-card">
    <div class="chart-head"><span class="t">${esc(title)}</span></div>
    <div class="chart" id="chart-${s.id}-${key}" data-key="${key}" data-scheme="${s.id}"></div>
  </div>`;
}

function schemeCharts(s) {
  return `<div class="charts-row">
    ${chartCard(s, 'lag_objects', 'Отставание, объектов', (v) => fmtNum.format(v))}
    ${chartCard(s, 'pending_bytes', 'Очередь, байты', fmtBytes)}
    ${chartCard(s, 'rate_bps', 'Скорость репликации', fmtRate)}
    ${chartCard(s, 'failed_count', 'Ошибки за час', (v) => fmtNum.format(v))}
    ${chartCard(s, 'replicated_count', 'Реплицировано, объектов', (v) => fmtNum.format(v))}
    ${chartCard(s, 'latency_ms', 'Задержка связи, мс', (v) => `${fmtNum.format(v)} мс`)}
  </div>`;
}

function groupPendingCount(s) {
  return (s.status && s.status.pending_count) ??
    ((s.status && s.status.metrics && s.status.metrics.pending_count) || 0);
}

function groupPendingBytes(s) {
  return (s.status && s.status.pending_bytes) ??
    ((s.status && s.status.metrics && s.status.metrics.pending_bytes) || 0);
}

function groupFailed(s) {
  if (s.type === 'site') {
    const metrics = (s.status && s.status.metrics) || {};
    return (metrics.errors_last_hour || 0) + (metrics.failed_count || 0);
  }
  return (s.status && s.status.failed_count) || 0;
}

function syncView() {
  const online = state.clusters.filter((c) => c.status === 'online').length;
  const pendingBytes = state.schemes.reduce((acc, s) => acc + groupPendingBytes(s), 0);
  const pendingCount = state.schemes.reduce((acc, s) => acc + groupPendingCount(s), 0);
  const failed = state.schemes.reduce((acc, s) => acc + groupFailed(s), 0);
  const problems = state.schemes.filter(
    (s) => s.last_error || s.pending_stuck || (s.rules || []).some((r) => r.missing)
  ).length;
  const canAdd = canOperate() && state.clusters.length >= 2;
  const addHint = state.clusters.length < 2
    ? 'Добавьте минимум два кластера — кнопка «+» в шапке' : 'Создать схему репликации';

  return `
    <div class="page-head">
      <div>
        <h1>Синхронизация</h1>
        <p class="subtitle">Схемы репликации и мониторинг между кластерами MinIO</p>
      </div>
      <div class="page-actions">
        ${canOperate() ? `<button class="btn" data-act="discovery-scan">
          ${icons.refresh} Проверить синхронизации</button>` : ''}
        ${canOperate() ? `<button class="btn btn-primary" data-act="add-scheme"
          ${canAdd ? '' : 'disabled'} title="${esc(addHint)}">${icons.plus} Добавить синхронизацию</button>` : ''}
      </div>
    </div>

    <div class="stats-grid">
      <div class="stat-card glass"><span class="label">Кластеры</span>
        <span class="value">${online} / ${state.clusters.length}</span>
        <span class="hint">online / всего</span></div>
      <div class="stat-card glass"><span class="label">Схемы</span>
        <span class="value">${state.schemes.filter((s) => s.enabled).length} / ${state.schemes.length}</span>
        <span class="hint">активных / всего</span></div>
      <div class="stat-card glass ${pendingCount ? 'warn' : ''}"><span class="label">Очередь репликации</span>
        <span class="value">${fmtBytes(pendingBytes)}</span>
        <span class="hint">${fmtNum.format(pendingCount)} объектов</span></div>
      <div class="stat-card glass ${failed || problems ? 'alert' : ''}"><span class="label">Ошибки за час</span>
        <span class="value">${fmtNum.format(failed)}</span>
        <span class="hint">проблемных схем: ${problems}</span></div>
    </div>

    ${state.schemes.length ? `
      <div class="range-row">
        <span class="faint" style="font-size:12px;margin-right:4px">Графики:</span>
        ${['1h', '6h', '24h', '7d', '30d'].map((r) => `
          <button class="range-btn ${state.range === r ? 'active' : ''}" data-act="range" data-range="${r}">
            ${r === '1h' ? '1 час' : r === '6h' ? '6 часов' : r === '24h' ? '24 часа' : r === '7d' ? '7 дней' : '30 дней'}
          </button>`).join('')}
      </div>
      <div class="feed">${state.schemes.map(safeSchemeCard).join('')}</div>`
    : `<section class="glass empty">
        <span class="big-icon">${icons.sync}</span>
        <b>Схем пока нет</b>
        <p>${state.clusters.length < 2
          ? 'Сначала добавьте минимум два кластера: кнопка «+» в шапке.'
          : 'Создайте схему репликации. Правила, уже существующие в MinIO, подхватятся автоматически.'}</p>
        ${canOperate() && state.clusters.length >= 2
          ? `<button class="btn btn-primary" data-act="add-scheme">${icons.plus} Добавить синхронизацию</button>` : ''}
      </section>`}`;
}

function chartColor(key) {
  if (state.chartScheme !== 'semantic') return '';
  const names = {
    lag_objects: '--warn',
    failed_count: '--bad',
    rate_bps: '--good',
  };
  return names[key] ? cssVar(names[key]) : '';
}

function drawCharts() {
  if (!state.me || state.route.name !== 'sync') return;
  for (const s of state.schemes) {
    const points = state.histories[s.id] || [];
    const specs = [
      ['lag_objects', (v) => fmtNum.format(v)],
      ['pending_bytes', fmtBytes],
      ['rate_bps', fmtRate],
      ['failed_count', (v) => fmtNum.format(v)],
      ['replicated_count', (v) => fmtNum.format(v)],
      ['latency_ms', (v) => `${fmtNum.format(v)} мс`],
    ];
    for (const [key, format] of specs) {
      const el = document.getElementById(`chart-${s.id}-${key}`);
      if (!el) continue;
      const last = points.length ? points[points.length - 1] : null;
      const sum = points.reduce((acc, point) => acc + (Number(point[key]) || 0), 0);
      const sig = `${state.range}:${points.length}:${last ? last.ts : ''}:${sum}:${el.clientWidth}:${state.chartScheme}`;
      if (el.dataset.chartSig === sig) continue;
      areaChart(el, points, {
        key, format, range: state.range,
        integer: ['lag_objects', 'failed_count', 'replicated_count'].includes(key),
        ...(chartColor(key) ? { color2: chartColor(key) } : {}),
      });
      el.dataset.chartSig = sig;
    }
  }
}

/* ------------------------------------------------------------------ cluster view */

function nodeCard(node, clusterOnline = true, load = null) {
  const online = clusterOnline && node.state === 'online';
  const cpu = load && load.cpu_pct !== null && load.cpu_pct !== undefined
    ? Number(load.cpu_pct) : null;
  const rssValue = load ? Number(load.rss_bytes) || 0 : 0;
  const rssMax = load && load.rss_max ? Number(load.rss_max) : 1;
  const cpuWidth = cpu !== null ? Math.max(0, Math.min(100, cpu)) : 0;
  const rssWidth = rssValue ? Math.max(0, Math.min(100, (rssValue / rssMax) * 100)) : 0;
  const level = (pct) => {
    if (state.chartScheme !== 'semantic') return 'calm';
    return pct >= 90 ? 'bad' : pct >= 75 ? 'high' : pct >= 50 ? 'warn' : 'ok';
  };
  const loadHtml = load ? `<div class="node-load">
      <div class="load-metric">
        <span class="load-metric-label">CPU</span>
        <div class="load-bar" title="CPU MinIO: ${cpu !== null ? `${fmtNum.format(cpu)}%` : '—'}">
          <div class="load-bar-fill ${level(cpuWidth)}" style="width:${cpuWidth.toFixed(1)}%"></div>
          <span class="load-bar-value">${cpu !== null ? `${fmtNum.format(cpu)}%` : '—'}</span>
        </div>
      </div>
      <div class="load-metric">
        <span class="load-metric-label">RSS</span>
        <div class="load-bar" title="RSS MinIO: ${rssValue ? fmtBytes(rssValue) : '—'}">
          <div class="load-bar-fill ${level(rssWidth)}" style="width:${rssWidth.toFixed(1)}%"></div>
          <span class="load-bar-value">${rssValue ? fmtBytes(rssValue) : '—'}</span>
        </div>
      </div>
    </div>` : '';
  return `<div class="node-card">
    <div class="top">
      <span class="dot ${online ? 'ok' : 'bad'}"></span>
      <span class="nm" title="${esc(node.endpoint || '')}">${esc(node.host || node.endpoint || '—')}</span>
      <span class="pill ${online ? 'ok' : 'bad'}" style="margin-left:auto">${online ? 'online' : 'offline'}</span>
    </div>
    <div class="rows">
      <div class="r"><span>Диски</span><b>${node.drives_online} / ${node.drives_total}</b></div>
      <div class="r"><span>Занято</span><b>${fmtBytes(node.used_bytes)}</b></div>
      <div class="r"><span>Свободно</span><b>${fmtBytes(node.free_bytes)}</b></div>
      <div class="r"><span>Uptime</span><b>${fmtUptime(node.uptime)}</b></div>
    </div>
    ${loadHtml}
  </div>`;
}

function clusterView(c) {
  const snap = c.snapshot || {};
  const cap = snap.capacity || {};
  const nodes = snap.nodes || [];
  const buckets = c.buckets || [];
  const online = c.status === 'online';
  const nodesOnline = online ? nodes.filter((node) => node.state === 'online').length : 0;
  const freePct = cap.total_bytes ? (cap.free_bytes / cap.total_bytes) * 100 : 0;
  const lowSpace = freePct > 0 && freePct < (state.settings.free_space_warn_pct || 20);
  const schemes = state.schemes.filter((s) => (s.source && s.source.id === c.id) || (s.target && s.target.id === c.id));
  const can = canOperate();
  const scanner = snap.scanner || {};
  const scannerSpeeds = ['slowest', 'slow', 'default', 'fast', 'fastest'];
  const scannerLabels = isEnglish()
    ? { slowest: 'very slow', slow: 'slow', default: 'default', fast: 'fast', fastest: 'maximum' }
    : { slowest: 'очень медленно', slow: 'медленно', default: 'по умолчанию', fast: 'быстро', fastest: 'максимум' };
  const activeScan = scanner.active || [];
  const scannedBuckets = new Set();
  for (const item of activeScan) {
    const text = String(item || '');
    const marker = '/data/minio/';
    const idx = text.indexOf(marker);
    const tail = idx >= 0 ? text.slice(idx + marker.length) : text.replace(/^\/+/, '');
    const bucket = tail.split('/')[0];
    if (bucket) scannedBuckets.add(bucket);
  }

  const bucketsTable = buckets.length ? `
    <div class="table-wrap"><table class="table">
      <thead><tr>${can ? `<th style="width:28px"><input type="checkbox" id="buckets-select-all"
        aria-label="Выбрать все бакеты" title="Выбрать все бакеты"></th>` : ''}
        <th>Бакет</th><th class="num">Размер</th><th class="num">Объекты</th><th class="num">Версии</th>
        <th class="num">Usage</th>
        <th class="versioning-col">Версионирование</th><th class="num">Правила</th><th>Lifecycle</th>${can ? '<th></th>' : ''}</tr></thead>
      <tbody>${buckets.map((b) => {
        const usageChanged = b.usage_changed_at || b.updated_at;
        const usageTitle = isEnglish()
          ? `Usage changed: ${usageChanged}; collected: ${b.updated_at}`
          : `Usage изменён: ${usageChanged}; собран: ${b.updated_at}`;
        return `<tr>
        ${can ? `<td><input type="checkbox" class="bucket-select" data-cluster="${c.id}"
          data-bucket="${esc(b.name)}" aria-label="Выбрать бакет ${esc(b.name)}"></td>` : ''}
        <td class="bname"><button class="link-btn" data-act="bucket-browse" data-cluster="${c.id}"
          data-bucket="${esc(b.name)}" title="Открыть файлы бакета">${esc(b.name)}</button></td>
        <td class="num">${fmtBytes(b.size_bytes)}</td>
        <td class="num">${fmtNum.format(b.objects)}</td>
        <td class="num">${fmtNum.format(b.versions)}</td>
        <td class="usage-cell" title="${esc(usageTitle)}">
          <span class="faint" style="font-size:10.5px">${esc(fmtAgo(usageChanged))}</span>
          <button class="btn btn-sm${scannedBuckets.has(b.name) ? ' scan-active' : ''}"
            ${can ? `data-act="bucket-usage-refresh" data-cluster="${c.id}" data-bucket="${esc(b.name)}"` : 'disabled'}
            title="Обновить usage" aria-label="Обновить usage">скан</button>
        </td>
        <td class="versioning-col">${b.versioning === 'Enabled'
          ? '<span class="pill ok">включено</span>'
          : `<span class="pill warn">${esc(b.versioning || 'выключено')}</span>`}</td>
        <td class="num">${b.rules_count || 0}</td>
        <td><button class="btn btn-sm" data-act="bucket-lifecycle"
          data-cluster="${c.id}" data-bucket="${esc(b.name)}">Правила</button></td>
        ${can ? `<td class="row-actions">${b.versioning === 'Enabled' ? ''
          : `<button class="btn btn-sm" data-act="bucket-versioning" data-cluster="${c.id}" data-bucket="${esc(b.name)}">Включить версионирование</button>`}
          <button class="btn btn-sm btn-danger" data-act="bucket-delete" data-cluster="${c.id}"
            data-bucket="${esc(b.name)}" aria-label="Удалить бакет ${esc(b.name)}"
            title="Удалить бакет">${icons.trash}</button></td>` : ''}
      </tr>`;
      }).join('')}</tbody>
    </table></div>` : `<div class="empty" style="padding:26px">
      <span class="big-icon">${icons.server}</span><b>Бакетов нет</b>
      <p class="faint">Создайте бакет, чтобы включить репликацию.</p></div>`;

  const schemeList = schemes.length ? `<div class="table-wrap"><table class="table">
      <thead><tr><th>Бакеты</th><th>Направление</th><th>Состояние</th><th></th></tr></thead>
      <tbody>${schemes.map((s) => {
        const [cls, text] = schemePill(s);
        const buckets = s.buckets || [];
        const label = s.type === 'site'
          ? `site replication · ${(s.sites || []).length} сайтов`
          : buckets.length === 1 ? buckets[0]
            : `${bucketCountLabel(buckets.length)}: ${buckets.slice(0, 3).join(', ')}${buckets.length > 3 ? '…' : ''}`;
        const direction = s.type === 'site'
          ? 'все сайты'
          : `${s.source ? s.source.name : '?'} → ${s.target ? s.target.name : '?'}${s.direction === 'both' ? ' (обе)' : ''}`;
        return `<tr><td class="bname">${esc(label)}</td>
          <td>${esc(direction)}</td>
          <td><span class="pill ${cls}">${text}</span></td>
          <td class="row-actions"><button class="btn btn-sm" data-nav="sync">Открыть</button></td></tr>`;
      }).join('')}</tbody></table></div>`
    : `<p class="faint" style="padding:8px 0">Кластер не участвует в схемах синхронизации.</p>`;

  const activeScanRaw = activeScan[0] || '';
  const activeScanLabel = (() => {
    const marker = '/data/minio/';
    const idx = activeScanRaw.indexOf(marker);
    const tail = idx >= 0 ? activeScanRaw.slice(idx + marker.length) : activeScanRaw;
    const slash = tail.indexOf('/');
    return slash >= 0 ? `${tail.slice(0, slash)} · ${tail.slice(slash + 1)}` : tail;
  })();
  const lastComplete = scanner.last_complete || '';
  const lastInterval = Number(scanner.last_interval_sec) || 0;
  const lastAgeSec = lastComplete
    ? Math.max(0, (Date.now() - new Date(lastComplete).getTime()) / 1000) : null;
  const scannerStale = Boolean(
    lastComplete && lastAgeSec !== null
    && lastAgeSec > Math.max(lastInterval * 3, 900),
  );
  const lastCompleteNote = lastComplete
    ? `${fmtAgo(lastComplete)}${lastInterval
      ? ` · ${isEnglish() ? 'cycle' : 'цикл'} ~${fmtDuration(lastInterval)}` : ''}`
    : 'нет данных';
  const startedNote = scanner.started
    ? `${isEnglish() ? 'started' : 'начат'} ${fmtDate(scanner.started)}`
    : (isEnglish() ? 'not running now' : 'сейчас не идёт');
  const scannerCard = `
    <section class="glass card">
      <div class="card-head">
        <h2>Сканер usage</h2>
        <div style="display:flex;align-items:center;gap:6px">
          <span class="pill ${scanner.error ? 'bad' : scanner.speed ? 'ok' : ''}">
            ${esc(scanner.speed || 'нет данных')}
          </span>
          ${can ? `<button class="btn btn-sm" data-act="scanner-refresh" data-id="${c.id}"
            title="Обновить статус сканера" aria-label="Обновить статус сканера">${icons.refresh}</button>` : ''}
        </div>
      </div>
      <div class="scheme-metrics">
        ${metricTile('Цикл', scanner.cycle ? fmtNum.format(scanner.cycle) : '—',
          startedNote)}
        ${metricTile('Последний цикл', lastComplete ? fmtDate(lastComplete) : '—',
          lastCompleteNote)}
        ${metricTile('В работе', fmtNum.format(scanner.ongoing_buckets || 0), 'бакетов')}
        ${metricTile('Объектов/мин',
          fmtNum.format(scanner.scan_objects_min ?? scanner.ops_min ?? 0), 'сканер')}
      </div>
      ${activeScanRaw ? `<div class="scanner-active" title="${esc(activeScanRaw)}">
        <div class="scanner-active-label faint">Текущий путь</div>
        <div class="mono">${esc(activeScanLabel)}${activeScan.length > 1 ? ` <span class="faint">${isEnglish() ? `+${activeScan.length - 1} more` : `+ ещё ${activeScan.length - 1}`}</span>` : ''}</div>
      </div>` : ''}
      ${scannerStale ? `<div class="inline-alert warn">${icons.warn}<span>Последний цикл сканера: ${esc(fmtAgo(lastComplete))} — usage-кэш может отставать.</span></div>` : ''}
      ${scanner.error ? `<div class="inline-alert bad">${icons.warn}<span>${esc(scanner.error)}</span></div>` : ''}
      ${isAdmin() ? `<div class="scanner-controls">
        <label class="field" style="margin:0">
          <span>Настроенная скорость</span>
          <select class="input" id="scanner-speed-${c.id}">
            ${scanner.speed ? '' : '<option value="" selected disabled>—</option>'}
            ${scannerSpeeds.map((speed) => `<option value="${speed}" ${speed === scanner.speed ? 'selected' : ''}>
              ${speed} — ${scannerLabels[speed]}
            </option>`).join('')}
          </select>
        </label>
        <button class="btn" data-act="scanner-speed" data-id="${c.id}">Применить</button>
      </div>` : ''}
      <p class="faint" style="font-size:11.5px;margin-top:9px">
        speed применяется ко всему кластеру. fast/fastest ускоряют пересчёт usage,
        но повышают нагрузку на CPU и диски.
      </p>
      <p class="faint" style="font-size:11px;margin-top:6px">
        Usage-кэш обновляется сканером; процент batch-задач зависит от его свежести.
        ${scanner.collected ? `<br>${isEnglish() ? 'Scanner status snapshot' : 'Снимок статуса сканера'}: ${fmtDate(scanner.collected)}` : ''}
      </p>
    </section>`;

  const healInfo = snap.heal || {};
  const healTask = snap.heal_task || {};
  const healTaskRunning = healTask.status === 'running';
  const healUnsupported = healInfo.supported === false
    || healInfo.status === 'unsupported'
    || healTask.status === 'unsupported';
  const healActive = healInfo.status === 'running' || healTaskRunning;
  const healStatusLabel = healUnsupported
    ? (isEnglish() ? 'not supported' : 'не поддерживается')
    : healActive ? (isEnglish() ? 'healing' : 'идёт heal')
      : (healInfo.status === 'error' || healTask.status === 'failed')
        ? (isEnglish() ? 'error' : 'ошибка')
        : (healInfo.status === 'idle' || healTask.status === 'completed')
          ? (isEnglish() ? 'idle' : 'простаивает')
          : (isEnglish() ? 'no data' : 'нет данных');
  const healTaskLabel = healTask.status === 'running'
    ? (isEnglish() ? 'running' : 'выполняется')
    : healTask.status === 'completed'
      ? (isEnglish() ? 'completed' : 'завершён')
      : healTask.status === 'failed'
        ? (isEnglish() ? 'failed' : 'ошибка')
        : healTask.status === 'unsupported'
          ? (isEnglish() ? 'not supported' : 'не поддерживается')
          : (healTask.status || '—');
  const healSets = healInfo.sets_detail || [];
  const healSetsHtml = healSets.length ? `
    <details class="rules-details" data-details-key="heal-sets-${c.id}">
      <summary>Erasure sets (${healSets.length})</summary>
      <div class="table-wrap"><table class="table">
        <thead><tr><th>Set</th><th>Heal статус</th><th>Приоритет</th>
          <th class="num">Объектов</th><th class="num">Диски</th></tr></thead>
        <tbody>${healSets.map((item) => `<tr>
          <td class="mono">${esc(item.id || '—')}</td>
          <td>${item.heal_status
            ? `<span class="pill accent">${esc(item.heal_status)}</span>`
            : '<span class="faint">—</span>'}</td>
          <td>${item.heal_priority ? esc(item.heal_priority) : '—'}</td>
          <td class="num">${fmtNum.format(item.total_objects || 0)}</td>
          <td class="num">${fmtNum.format(item.disks_ok || 0)} / ${fmtNum.format(item.disks_total || 0)}${item.disks_scanning ? ` · ${isEnglish() ? 'scan' : 'скан.'} ${item.disks_scanning}` : ''}</td>
        </tr>`).join('')}</tbody>
      </table></div>
    </details>` : '';
  const healTaskSummary = healTask.summary || {};
  const healCard = `
    <section class="glass card">
      <div class="card-head">
        <h2>Heal</h2>
        <div style="display:flex;align-items:center;gap:6px">
          <span class="pill ${healUnsupported ? 'warn' : healActive ? 'accent' : (healInfo.status === 'error' || healTask.status === 'failed') ? 'bad' : (healInfo.status || healTask.status) ? 'ok' : ''}">
            ${esc(healStatusLabel)}
          </span>
          ${can ? `<button class="btn btn-sm" data-act="heal-refresh" data-id="${c.id}"
            title="Проверить статус heal" aria-label="Проверить статус heal">${icons.refresh}</button>` : ''}
          ${isAdmin() && !healUnsupported ? `<button class="btn btn-sm btn-primary" data-act="heal-start" data-id="${c.id}"
            ${(!online || healTaskRunning) ? 'disabled' : ''}>${icons.play} Запустить heal</button>` : ''}
        </div>
      </div>
      ${healUnsupported ? '' : `
      ${healInfo.error ? `<div class="inline-alert bad">${icons.warn}<span>${esc(healInfo.error)}</span></div>` : ''}
      <div class="scheme-metrics">
        ${metricTile('Состояние', esc(healStatusLabel),
          healInfo.updated_at ? `${isEnglish() ? 'updated' : 'обновлено'} ${fmtAgo(healInfo.updated_at)}` : (isEnglish() ? 'no data' : 'нет данных'))}
        ${metricTile('Сканировано', fmtNum.format(healInfo.scanned_items || 0), isEnglish() ? 'objects' : 'объектов')}
        ${metricTile('Диски', `${fmtNum.format(healInfo.disks_ok || 0)} / ${fmtNum.format(healInfo.disks_total || 0)}`,
          `${isEnglish() ? 'offline' : 'офлайн'}: ${fmtNum.format(healInfo.disks_bad || 0)}`)}
        ${metricTile('MRF', fmtNum.format(healInfo.mrf_count || 0), isEnglish() ? 'queue' : 'очередь')}
      </div>
      ${healSetsHtml}
      ${healTask.id ? `<div class="heal-task">
        <div class="resync-line">
          <span class="pill ${healTask.status === 'completed' ? 'ok' : healTask.status === 'running' ? 'accent' : healTask.status === 'failed' ? 'bad' : 'warn'}">${esc(healTaskLabel)}</span>
          <b class="mono">${esc(healTask.bucket || '')}${healTask.prefix ? `/${esc(healTask.prefix)}` : ''}</b>
          ${healTask.scan && healTask.scan !== 'normal' ? `<span class="pill">${esc(healTask.scan)}</span>` : ''}
          ${healTask.dry_run ? '<span class="pill">dry-run</span>' : ''}
          ${healTask.remove ? '<span class="pill bad">--remove</span>' : ''}
          <span class="faint">${fmtAgo(healTask.started_at)}</span>
        </div>
        <div class="scheme-metrics">
          ${metricTile('Обработано', fmtNum.format(healTaskSummary.items_healed ?? healTaskSummary.objects_healed ?? 0), fmtBytes(healTaskSummary.bytes_healed || 0))}
          ${metricTile('Ошибки', fmtNum.format(healTaskSummary.items_failed || 0), fmtBytes(healTaskSummary.bytes_failed || 0), (healTaskSummary.items_failed || 0) ? 'bad' : 'good')}
        </div>
        ${healTask.error ? `<div class="inline-alert bad">${icons.warn}<span>${esc(healTask.error)}</span></div>` : ''}
      </div>` : ''}`}
    </section>`;

  const replicationCfg = snap.replication || {};
  const replicationWorkers = replicationCfg.max_workers;
  const replicationLrgWorkers = replicationCfg.max_lrg_workers;
  const replicationWorkersSummary = replicationWorkers !== undefined || replicationLrgWorkers !== undefined
    ? `${replicationWorkers !== undefined ? fmtNum.format(replicationWorkers) : '—'} / ${replicationLrgWorkers !== undefined ? fmtNum.format(replicationLrgWorkers) : '—'}`
    : 'нет данных';
  const replicationWorkersCard = `
    <section class="glass card">
      <div class="card-head">
        <h2>Воркеры репликации</h2>
        <span class="pill ${replicationCfg.error ? 'bad' : replicationWorkers !== undefined || replicationLrgWorkers !== undefined ? 'ok' : ''}">
          ${replicationWorkersSummary}
        </span>
      </div>
      ${replicationCfg.error ? `<div class="inline-alert bad">${icons.warn}<span>${esc(replicationCfg.error)}</span></div>` : ''}
      ${isAdmin() ? `<div class="scanner-controls" style="flex-direction:column;align-items:stretch">
        <div style="display:flex;flex-direction:column;gap:10px">
          <label class="field" style="margin:0">
            <span>replication_max_workers</span>
            <input class="input" type="number" min="1" max="500" step="1"
              id="replication-workers-${c.id}" value="${replicationWorkers ?? ''}"
              placeholder="${replicationWorkers === undefined ? 'нет данных' : ''}">
          </label>
          <label class="field" style="margin:0">
            <span>replication_max_lrg_workers</span>
            <input class="input" type="number" min="1" max="10" step="1"
              id="replication-lrg-workers-${c.id}" value="${replicationLrgWorkers ?? ''}"
              placeholder="${replicationLrgWorkers === undefined ? 'нет данных' : ''}">
          </label>
        </div>
        <div style="display:flex;justify-content:flex-end;border-top:1px solid var(--glass-border);padding-top:10px">
          <button class="btn" data-act="replication-workers" data-id="${c.id}">Применить</button>
        </div>
      </div>` : `<div class="scheme-metrics">
        ${metricTile('replication_max_workers', replicationWorkers !== undefined ? fmtNum.format(replicationWorkers) : '—', 'MinIO API')}
        ${metricTile('replication_max_lrg_workers', replicationLrgWorkers !== undefined ? fmtNum.format(replicationLrgWorkers) : '—', 'MinIO API')}
      </div>`}
      <p class="faint" style="font-size:11.5px;margin-top:9px">
        Число параллельных воркеров репликации bucket replication на кластер: обычные объекты — 1–500 (по умолчанию 500), крупные объекты от 128 МиБ — 1–10 на ноду (по умолчанию 10). Уменьшение снижает нагрузку на приёмник; параметры применяются через MinIO API.
      </p>
    </section>`;

  const load = snap.load || {};
  const loadNodes = load.nodes || [];
  const loadError = load.error || '';
  const maxRss = Math.max(1, ...loadNodes.map((node) => Number(node.rss_bytes) || 0));
  const loadByHost = {};
  for (const item of loadNodes) {
    const host = String(item.server || '').replace(/:\d+$/, '');
    loadByHost[host] = { ...item, rss_max: maxRss * 1.25 };
  }

  return `
    <section class="glass cluster-hero">
      <div class="who">
        <div class="cluster-avatar">${icons.server}</div>
        <div>
          <h1 style="display:flex;align-items:center;gap:10px;flex-wrap:wrap">
            ${esc(c.name)}
            <span class="pill ${online ? 'ok' : 'bad'}">${online ? 'online' : 'offline'}</span>
          </h1>
          <div class="endpoint">${esc(c.endpoint)}</div>
          <div class="meta">
            <span class="pill">${esc(c.version || 'версия неизвестна')}</span>
            <span class="pill">режим: ${esc(c.mode || '—')}</span>
            <span class="pill">${nodesOnline}/${nodes.length} узлов</span>
            <span class="pill">${snap.drives_online || 0}/${snap.drives_total || 0} дисков</span>
            ${c.last_ok_at ? `<span class="pill">проверен ${fmtDate(c.last_ok_at)}</span>` : ''}
          </div>
        </div>
      </div>
      <div class="page-actions">
        ${can ? `<button class="btn" data-act="cluster-refresh" data-id="${c.id}">${icons.refresh} Обновить</button>
        <button class="btn" data-act="add-scheme" data-cluster="${c.id}">${icons.sync} Синхронизация</button>
        <button class="btn" data-act="cluster-settings" data-id="${c.id}">${icons.settings} Настройки</button>` : ''}
      </div>
    </section>

    ${c.status === 'offline' && c.last_error
      ? `<div class="inline-alert bad">${esc(c.last_error)}</div>` : ''}
    ${lowSpace
      ? `<div class="inline-alert">Свободно ${freePct.toFixed(0)}% — ниже порога ${state.settings.free_space_warn_pct}%.</div>` : ''}

    <div class="cluster-grid">
      <div class="cluster-col">
        <section class="glass capacity-card">
          <div id="cluster-donut"></div>
          <div class="capacity-info">
            <span class="big">${fmtBytes(cap.used_bytes || 0)}</span>
            <span class="muted">из ${fmtBytes(cap.total_bytes || 0)}</span>
            <div class="capacity-legend" style="margin-top:6px">
              <div class="row"><span class="legend-dot" style="background:var(--accent)"></span>занято</div>
              <div class="row"><span class="legend-dot" style="background:var(--glass-strong)"></span>свободно ${fmtBytes(cap.free_bytes || 0)}</div>
              <div class="row"><span class="legend-dot" style="background:var(--good)"></span>объектов: ${fmtNum.format(snap.objects_count || 0)}</div>
              <div class="row"><span class="legend-dot" style="background:var(--accent-2)"></span>бакетов: ${fmtNum.format(snap.buckets_count || 0)}</div>
            </div>
          </div>
        </section>

        ${scannerCard}

        ${healCard}

        ${replicationWorkersCard}

        <section class="glass card">
          <div class="card-head"><h2>Занятость кластера</h2>
            <div class="range-row">
              ${['1h', '6h', '24h', '7d', '30d'].map((r) => `
                <button class="range-btn ${state.range === r ? 'active' : ''}" data-act="range" data-range="${r}">
                  ${r === '1h' ? '1ч' : r === '6h' ? '6ч' : r === '24h' ? '24ч' : r === '7d' ? '7д' : '30д'}
                </button>`).join('')}
            </div>
          </div>
          <div class="chart" id="cluster-chart"></div>
        </section>

        <section class="glass card">
          <div class="card-head"><h2>Узлы кластера</h2>
            <div style="display:flex;align-items:center;gap:8px">
              <span class="pill">${nodesOnline} / ${nodes.length}</span>
              ${can ? `<button class="btn btn-sm" data-act="cluster-load-refresh" data-id="${c.id}"
                title="Обновить нагрузку" aria-label="Обновить нагрузку">${icons.refresh}</button>` : ''}
            </div>
          </div>
          ${loadError ? `<div class="inline-alert bad">${icons.warn}<span>${esc(loadError)}</span></div>` : ''}
          ${nodes.length ? `<div class="nodes-grid">${nodes.map((node) => nodeCard(node, online, loadByHost[node.host] || null)).join('')}</div>`
            : `<p class="faint">Данных пока нет — коллектор ещё не опросил кластер.</p>`}
        </section>
      </div>

      <div class="cluster-col">
        <section class="glass card">
          <div class="card-head"><h2>Бакеты</h2>
            <div style="display:flex;gap:8px;flex-wrap:wrap">
              ${can && buckets.length ? `<button class="btn btn-sm btn-danger" id="buckets-delete-btn"
                data-act="buckets-delete-selected" data-cluster="${c.id}" disabled>
                ${icons.trash} Удалить выбранные</button>` : ''}
              ${can ? `<button class="btn btn-sm" data-act="bucket-create" data-id="${c.id}">${icons.plus} Создать бакет</button>` : ''}
            </div></div>
          ${bucketsTable}
        </section>

        <section class="glass card">
          <div class="card-head"><h2>Схемы с участием кластера</h2>
            ${can && state.clusters.length >= 2
              ? `<button class="btn btn-sm" data-act="add-scheme" data-cluster="${c.id}">${icons.plus} Схема</button>` : ''}</div>
          ${schemeList}
        </section>
      </div>
    </div>`;
}

function drawClusterCharts(c) {
  const snap = c.snapshot || {};
  const cap = snap.capacity || {};
  const donutEl = $('#cluster-donut');
  if (donutEl) {
    const donutSig = `${cap.used_bytes || 0}:${cap.total_bytes || 0}`;
    if (donutEl.dataset.donutSig !== donutSig) {
      donut(donutEl, cap.used_bytes || 0, cap.total_bytes || 0);
      donutEl.dataset.donutSig = donutSig;
    }
  }
  const chartEl = $('#cluster-chart');
  const points = state.clusterHistory[c.id];
  if (chartEl && points) {
    const last = points.length ? points[points.length - 1] : null;
    const sum = points.reduce((acc, point) => acc + (Number(point.used_bytes) || 0), 0);
    const sig = `${state.range}:${points.length}:${last ? last.ts : ''}:${sum}:${chartEl.clientWidth}`;
    if (chartEl.dataset.chartSig !== sig) {
      areaChart(chartEl, points, {
        key: 'used_bytes', format: fmtBytes, range: state.range,
      });
      chartEl.dataset.chartSig = sig;
    }
  }
}

async function loadClusterHistory(c) {
  if (state.clusterHistory[c.id]) return;
  try {
    const data = await api(`/api/clusters/${c.id}/history?range=${state.range}`);
    state.clusterHistory[c.id] = data.points || [];
    if (state.route.name === 'cluster' && state.route.id === c.id) drawClusterCharts(c);
  } catch (e) { /* ignore */ }
}

/* ------------------------------------------------------------------ modals */

let batchTimer = null;

function openModal({ title, body, footer = '', wide = false }) {
  if (batchTimer) { clearInterval(batchTimer); batchTimer = null; }
  state.batchModal = null;
  state.confirmResolve = null;
  $('#modal-root').innerHTML = `
    <div class="modal-backdrop">
      <div class="modal ${wide ? 'wide' : ''}" role="dialog" aria-modal="true">
        <div class="modal-head">
          <h2>${esc(title)}</h2>
          <button class="icon-btn" data-act="close-modal" aria-label="Закрыть">${icons.close}</button>
        </div>
        <div class="modal-body">${body}</div>
        ${footer ? `<div class="modal-actions">${footer}</div>` : ''}
      </div>
    </div>`;
  localize($('#modal-root'));
}

function closeModal() {
  if (batchTimer) { clearInterval(batchTimer); batchTimer = null; }
  state.batchModal = null;
  const resolve = state.confirmResolve;
  state.confirmResolve = null;
  $('#modal-root').innerHTML = '';
  if (resolve) resolve(false);
}

let batchLoading = false;

function batchStatusClass(status) {
  const value = String(status || '');
  if (/fail|error/i.test(value)) return 'bad';
  if (/complete|success/i.test(value)) return 'ok';
  if (/cancel/i.test(value)) return 'warn';
  return 'accent';
}

function batchContext() {
  if (state.batchModal) return { modal: state.batchModal, container: 'batch-status-section' };
  if (state.route.name === 'batch' && state.batchGlobal) {
    return { modal: state.batchGlobal, container: 'batch-global-section' };
  }
  return null;
}

async function loadBatchJobs(silent = false, refresh = false) {
  const context = batchContext();
  const modal = context && context.modal;
  if (!modal || batchLoading) return;
  batchLoading = true;
  try {
    let url = modal.schemeId ? `/api/schemes/${modal.schemeId}/batch` : '/api/batch/jobs';
    if (!modal.schemeId && refresh) url += '?refresh=1';
    const data = await api(url);
    if (batchContext()?.modal !== modal) return;
    modal.jobs = data.jobs || [];
    modal.errors = data.errors || [];
    const selected = modal.selected
      ? modal.jobs.find((job) => job.id === modal.selected.job_id
        && Number(job.cluster_id) === Number(modal.selected.cluster_id))
      : null;
    const activeJob = modal.jobs.find(
      (job) => !/complete|failed|cancel/i.test(String(job.status || '')),
    );
    const selectedInactive = selected
      && /complete|failed|cancel/i.test(String(selected.status || ''));
    let target = selected;
    if (!target) {
      target = activeJob || (!modal.schemeId && modal.jobs.length ? modal.jobs[0] : null);
    } else if (!modal.manualSelected && selectedInactive && activeJob) {
      target = activeJob;
    }
    if (target) {
      await loadBatchDetail(modal.schemeId || 0, target.id, target.cluster_id, true);
    } else {
      modal.selected = null;
      modal.detail = null;
    }
    renderBatchStatus();
    refreshTabs();
  } catch (e) {
    if (batchContext()?.modal === modal) {
      modal.errors = [e.message];
      renderBatchStatus();
    }
    if (!silent) toast(e.message, 'bad');
  } finally {
    batchLoading = false;
  }
}

async function loadBatchDetail(schemeId, jobId, clusterId, silent = false, manual = false) {
  const context = batchContext();
  const modal = context && context.modal;
  if (!modal) return;
  try {
    const url = schemeId
      ? `/api/schemes/${schemeId}/batch/status?job_id=${encodeURIComponent(jobId)}&cluster_id=${clusterId}`
      : `/api/batch/status?job_id=${encodeURIComponent(jobId)}&cluster_id=${clusterId}`;
    const data = await api(url);
    if (batchContext()?.modal !== modal) return;
    modal.selected = { job_id: jobId, cluster_id: clusterId };
    if (manual) modal.manualSelected = true;
    modal.detail = data.job;
    modal.detailError = '';
  } catch (e) {
    if (!silent) toast(e.message, 'bad');
    if (batchContext()?.modal === modal) modal.detailError = e.message;
  }
  renderBatchStatus();
}

async function selectBatchJob(jobId, clusterId) {
  const context = batchContext();
  const modal = context && context.modal;
  if (!modal || !jobId) return;
  await loadBatchDetail(modal.schemeId || 0, jobId, Number(clusterId), false, true);
}

function renderBatchStatus() {
  const context = batchContext();
  const modal = context && context.modal;
  const el = context && document.getElementById(context.container);
  if (!modal || !el) return;
  const jobs = modal.jobs || [];
  const detail = modal.detail;
  const errors = [...(modal.errors || [])];
  if (modal.detailError) errors.push(modal.detailError);
  const errorHtml = errors.length
    ? `<div class="inline-alert bad">${icons.warn}<span>${esc(errors.join(' | '))}</span></div>`
    : '';
  let html = errorHtml;
  if (!jobs.length) {
    html += '<p class="faint">Batch-задач нет.</p>';
  } else {
    html += `<div class="table-wrap"><table class="table">
      <thead><tr><th>Кластер</th><th>Job ID</th><th>Тип</th><th>Статус</th>
        <th>Прогресс</th><th>Запущен</th><th></th></tr></thead>
      <tbody>${jobs.map((job) => {
        const status = String(job.status || '—');
        const active = !/complete|failed|cancel/i.test(status);
        const selected = modal.selected
          && job.id === modal.selected.job_id
          && Number(job.cluster_id) === Number(modal.selected.cluster_id);
        let progress = '—';
        if (selected && detail) {
          const pct = detail.progress_percent;
          progress = `${fmtNum.format(detail.objects || 0)}`
            + (detail.total_objects ? ` / ~${fmtNum.format(detail.total_objects)}` : '')
            + (pct !== null && pct !== undefined ? `<div class="faint">${pct.toFixed(1)}%</div>` : '');
        }
        return `<tr class="batch-job-row${selected ? ' selected' : ''}" data-act="batch-select"
          data-job="${esc(job.id || '')}" data-cluster="${job.cluster_id}">
          <td>${esc(job.cluster_name || job.cluster_id || '—')}</td>
          <td class="mono" style="font-size:11px">${esc(job.id || '—')}</td>
          <td>${esc(job.type || '—')}</td>
          <td><span class="pill ${batchStatusClass(status)}">${esc(status)}</span></td>
          <td class="num">${progress}</td>
          <td>${job.started ? fmtDate(job.started) : '—'}</td>
          <td class="row-actions">
            ${active ? `<button class="btn btn-sm btn-danger" data-act="batch-cancel"
              data-id="${modal.schemeId || 0}" data-mode="${modal.schemeId ? 'scheme' : 'global'}"
              data-job="${esc(job.id || '')}" data-cluster="${job.cluster_id}">Отменить</button>`
            : `<button class="btn btn-sm" data-act="batch-dismiss"
              data-job="${esc(job.id || '')}" data-cluster="${job.cluster_id}">Закрыть</button>`}
          </td></tr>`;
      }).join('')}</tbody></table></div>`;
  }
  if (detail) {
    const pct = detail.progress_percent;
    const statusLower = String(detail.status || '').toLowerCase();
    const complete = Boolean(detail.complete) || statusLower.includes('complete');
    const failed = Boolean(detail.failed) || statusLower.includes('fail');
    const canceled = statusLower.includes('cancel');
    let resultBanner = '';
    if (failed) {
      resultBanner = `<div class="batch-result-banner bad">${icons.warn}<span>Batch-задача завершилась с ошибкой: обработано ${fmtNum.format(detail.objects || 0)} объектов, ошибок ${fmtNum.format(detail.objects_failed || 0)}.</span></div>`;
    } else if (canceled) {
      resultBanner = `<div class="batch-result-banner warn">${icons.warn}<span>Batch-задача отменена: обработано ${fmtNum.format(detail.objects || 0)} объектов.</span></div>`;
    } else if (complete) {
      resultBanner = `<div class="batch-result-banner ok">${icons.check}<span>Batch-задача завершена: обработано ${fmtNum.format(detail.objects || 0)} объектов, передано ${fmtNum.format(detail.bytes_transferred || 0)}, ошибок ${fmtNum.format(detail.objects_failed || 0)}.</span></div>`;
    }
    const progressHtml = pct !== null && pct !== undefined
      ? `<div class="batch-progress-head"><span>Прогресс</span><b>${pct.toFixed(1)}%</b></div>
        <div class="resync-progress"><div class="resync-progress-fill" style="width:${pct.toFixed(1)}%"></div></div>`
      : '';
    const scopeNote = detail.scope_limited
      ? 'Оценка от всех объектов бакета (usage-кэш); у задачи задан prefix/фильтр, поэтому процент занижен.'
      : 'Оценка от всех объектов бакета (usage-кэш).';
    const params = detail.params || {};
    const sourceP = params.source || {};
    const targetP = params.target || {};
    const flagsP = params.flags || {};
    const filterP = flagsP.filter || {};
    const retryP = flagsP.retry || {};
    const snowP = sourceP.snowball || {};
    const fmtParam = (value) => {
      if (value === null || value === undefined || value === '') return '—';
      if (Array.isArray(value)) return value.join(', ') || '—';
      if (typeof value === 'object') return JSON.stringify(value);
      return String(value);
    };
    const filterEntries = Object.entries(filterP).filter(([, value]) => (
      value !== null && value !== undefined && value !== ''
      && !(Array.isArray(value) && !value.length)
    ));
    const filterText = filterEntries.length
      ? filterEntries.map(([key, value]) => `${key}=${fmtParam(value)}`).join(', ')
      : '—';
    const snowballText = Object.keys(snowP).length
      ? Object.entries(snowP).map(([key, value]) => `${key}=${fmtParam(value)}`).join(', ')
      : '—';
    const paramsHtml = Object.keys(params).length ? `<div class="batch-params">
      <div class="batch-param"><span>Источник</span><b>${esc(fmtParam(sourceP.bucket))}${sourceP.prefix ? ` · prefix: ${esc(fmtParam(sourceP.prefix))}` : ''}</b></div>
      <div class="batch-param"><span>Приёмник</span><b>${esc(fmtParam(targetP.bucket))}${targetP.prefix ? ` · prefix: ${esc(fmtParam(targetP.prefix))}` : ''} · ${esc(fmtParam(targetP.endpoint))}</b></div>
      <div class="batch-param"><span>Фильтр</span><b>${esc(filterText)}</b></div>
      <div class="batch-param"><span>Retry</span><b>attempts: ${esc(fmtParam(retryP.attempts))}, delay: ${esc(fmtParam(retryP.delay))}</b></div>
      <div class="batch-param"><span>Snowball</span><b>${esc(snowballText)}</b></div>
    </div>` : '';
    html += `<div class="batch-detail">
      <div class="card-head" style="margin-bottom:8px">
        <h3 style="font-size:13px">Статус задачи</h3>
        <span class="pill ${batchStatusClass(detail.status)}">${esc(detail.status || '—')}</span>
      </div>
      ${resultBanner}
      ${progressHtml}
      ${pct !== null && pct !== undefined ? `<div class="faint" style="font-size:10.5px;margin:4px 0 8px">${esc(scopeNote)}</div>` : ''}
      <div class="scheme-metrics">
        ${metricTile('Обработано', fmtNum.format(detail.objects || 0),
          detail.total_objects ? `из ~${fmtNum.format(detail.total_objects)} объектов` : 'объектов')}
        ${metricTile('Осталось',
          detail.remaining_objects !== null && detail.remaining_objects !== undefined
            ? `~${fmtNum.format(detail.remaining_objects)}` : '—', 'оценка по usage-кэшу')}
        ${metricTile('Передано', fmtBytes(detail.bytes_transferred || 0),
          detail.total_bytes ? `из ~${fmtBytes(detail.total_bytes)}` : 'bytes')}
        ${metricTile('Ошибок объектов', fmtNum.format(detail.objects_failed || 0), 'failed', (detail.objects_failed || 0) > 0 ? 'bad' : 'good')}
        ${metricTile('Ошибок байт', fmtBytes(detail.bytes_failed || 0), 'failed', (detail.bytes_failed || 0) > 0 ? 'bad' : 'good')}
        ${metricTile('Delete markers', fmtNum.format(detail.delete_markers || 0), `ошибок: ${fmtNum.format(detail.delete_markers_failed || 0)}`)}
        ${metricTile('Retry', fmtNum.format(detail.retry_attempts || 0), 'попыток')}
      </div>
      ${paramsHtml}
      <div class="faint" style="font-size:11.5px;margin-top:8px">
        ${detail.start_time ? `Старт: ${fmtDate(detail.start_time)}. ` : ''}
        ${detail.last_update ? `Обновлено: ${fmtDate(detail.last_update)}. ` : ''}
        ${detail.last_bucket ? `Последний бакет: ${esc(detail.last_bucket)}. ` : ''}
        ${detail.last_object ? `Последний объект: <span class="mono">${esc(detail.last_object)}</span>` : ''}
      </div>
    </div>`;
  }
  if (el._mssHtml !== html) {
    el.innerHTML = html;
    el._mssHtml = html;
    localize(el);
  }
}

function openBatchModal(schemeId) {
  const scheme = state.schemes.find((item) => item.id === Number(schemeId));
  if (!scheme || scheme.type === 'site') return;
  const rules = scheme.rules || [];
  if (!rules.length) {
    toast('У схемы нет правил для batch-репликации', 'bad');
    return;
  }
  const ruleOptions = rules.map((rule) => `<option value="${rule.id}">
    ${esc(rule.bucket)}${rule.remote_bucket && rule.remote_bucket !== rule.bucket ? ` → ${esc(rule.remote_bucket)}` : ''}
    · ${rule.owner === 'a' ? 'вперёд' : 'назад'} · приоритет ${rule.priority}
  </option>`).join('');
  openModal({
    title: `Batch-репликация: ${scheme.source ? scheme.source.name : '?'} → ${scheme.target ? scheme.target.name : '?'}`,
    wide: true,
    body: `
      <div class="inline-alert">Batch-репликация копирует существующие объекты отдельной серверной задачей.
        Это тяжёлая операция: нагружает CPU, диски и сеть; обычные правила репликации не заменяет.</div>
      <form data-form="batch-start" data-id="${scheme.id}">
        <div class="form-row">
          <div class="field"><label>Бакет / правило</label>
            <select class="input" name="rule_id">${ruleOptions}</select></div>
          <div class="field"><label>Префикс</label>
            <input class="input" name="prefix" placeholder="опционально, например 2026-10/"></div>
        </div>
        <details class="batch-details">
          <summary>Дополнительные настройки</summary>
          <div class="form-row">
            <div class="field"><label>olderThan</label><input class="input" name="older_than" placeholder="например 30d"></div>
            <div class="field"><label>newerThan</label><input class="input" name="newer_than" placeholder="например 7d"></div>
          </div>
          <div class="form-row">
            <div class="field"><label>createdAfter</label><input class="input" name="created_after" placeholder="дата/время"></div>
            <div class="field"><label>createdBefore</label><input class="input" name="created_before" placeholder="дата/время"></div>
          </div>
          <div class="form-row">
            <div class="field"><label>retry attempts</label>
              <input class="input" type="number" name="retry_attempts" value="10" min="1" max="100"></div>
            <div class="field"><label>retry delay</label>
              <input class="input" name="retry_delay" value="500ms"></div>
          </div>
          <div class="form-row">
            <div class="field"><label>snowball batch</label>
              <input class="input" type="number" name="snowball_batch" value="100" min="1" max="100000"></div>
            <div class="field"><label>snowball smallerThan</label>
              <input class="input" name="snowball_smaller_than" value="256KiB"></div>
          </div>
          <div class="form-row">
            <label class="checkbox"><input type="checkbox" name="snowball_disable"> отключить snowball</label>
            <label class="checkbox"><input type="checkbox" name="snowball_inmemory" checked> inmemory</label>
          </div>
          <div class="form-row">
            <label class="checkbox"><input type="checkbox" name="snowball_compress"> compress</label>
            <label class="checkbox"><input type="checkbox" name="snowball_skip_errs"> skipErrs</label>
          </div>
        </details>
        <div class="error"></div>
        <div style="margin-top:12px">
          <button type="button" class="btn btn-primary" data-act="batch-start" data-id="${scheme.id}">
            Запустить batch</button>
        </div>
      </form>
      <div class="sep" style="height:1px;background:var(--line);margin:16px 0"></div>
      <div class="card-head" style="margin-bottom:8px">
        <h3 style="font-size:14px">Batch-задачи</h3>
        <button class="btn btn-sm" data-act="batch-refresh" data-id="${scheme.id}">
          ${icons.refresh} Обновить</button>
      </div>
      <div id="batch-status-section" class="batch-status-section"><p class="faint">Загрузка...</p></div>`,
    footer: `<button class="btn" data-act="close-modal">Закрыть</button>`,
  });
  state.batchModal = {
    schemeId: Number(schemeId), jobs: [], errors: [], detail: null,
    selected: null, detailError: '',
  };
  loadBatchJobs();
  batchTimer = setInterval(() => {
    if (!state.batchModal || !document.getElementById('batch-status-section')) return;
    loadBatchJobs(true);
  }, 5000);
}

async function startBatchJob(schemeId) {
  const root = document.getElementById('modal-root');
  if (!root) return;
  const field = (name) => root.querySelector(`[name="${name}"]`);
  const ruleEl = field('rule_id');
  if (!ruleEl || !ruleEl.value) {
    toast('Выберите бакет/правило', 'bad');
    return;
  }
  const payload = {
    rule_id: Number(ruleEl.value),
    prefix: (field('prefix') || {}).value || '',
    older_than: (field('older_than') || {}).value || '',
    newer_than: (field('newer_than') || {}).value || '',
    created_after: (field('created_after') || {}).value || '',
    created_before: (field('created_before') || {}).value || '',
    retry_attempts: Number((field('retry_attempts') || {}).value || 10),
    retry_delay: (field('retry_delay') || {}).value || '500ms',
    snowball_disable: Boolean((field('snowball_disable') || {}).checked),
    snowball_batch: Number((field('snowball_batch') || {}).value || 100),
    snowball_inmemory: Boolean((field('snowball_inmemory') || {}).checked),
    snowball_compress: Boolean((field('snowball_compress') || {}).checked),
    snowball_smaller_than: (field('snowball_smaller_than') || {}).value || '256KiB',
    snowball_skip_errs: Boolean((field('snowball_skip_errs') || {}).checked),
  };
  const ok = await confirmDialog(
    'Запустить batch-репликацию?',
    'MinIO запустит отдельную серверную задачу копирования существующих объектов. '
      + 'Это может занять много времени и нагрузить кластеры.',
    'Запустить',
    false,
  );
  if (!ok) {
    openBatchModal(schemeId);
    return;
  }
  try {
    const result = await api(`/api/schemes/${schemeId}/batch/start`, {
      method: 'POST', body: JSON.stringify(payload),
    });
    toast(`Batch запущен${result.job && result.job.id ? `: ${result.job.id}` : ''}`);
  } catch (e) {
    toast(e.message, 'bad');
  }
  openBatchModal(schemeId);
}

async function cancelBatchJob(schemeId, jobId, clusterId, mode = 'scheme') {
  const global = mode === 'global';
  const ok = await confirmDialog(
    'Отменить batch-задачу?',
    `Задача ${jobId} будет остановлена.`,
    'Отменить',
    true,
  );
  if (!ok) {
    if (global) loadBatchJobs(true); else openBatchModal(schemeId);
    return;
  }
  try {
    const url = global
      ? '/api/batch/cancel'
      : `/api/schemes/${schemeId}/batch/cancel`;
    await api(url, {
      method: 'POST', body: JSON.stringify({ job_id: jobId, cluster_id: clusterId }),
    });
    toast('Batch-задача отменена', 'warn');
  } catch (e) {
    toast(e.message, 'bad');
  }
  if (global) loadBatchJobs(true); else openBatchModal(schemeId);
}

async function dismissBatchJob(jobId, clusterId) {
  if (!jobId || !clusterId) return;
  const modal = batchContext()?.modal;
  try {
    await api('/api/batch/dismiss', {
      method: 'POST',
      body: JSON.stringify({ job_id: jobId, cluster_id: Number(clusterId) }),
    });
    if (modal) {
      modal.jobs = (modal.jobs || []).filter((job) => !(
        job.id === jobId && Number(job.cluster_id) === Number(clusterId)
      ));
      if (modal.selected && modal.selected.job_id === jobId
          && Number(modal.selected.cluster_id) === Number(clusterId)) {
        modal.selected = null;
        modal.detail = null;
        modal.detailError = '';
        modal.manualSelected = false;
      }
      renderBatchStatus();
    }
    toast('Задача закрыта');
    await loadBatchJobs(true);
  } catch (e) {
    toast(e.message, 'bad');
  }
}

function renderBatchTab(view) {
  const can = canOperate();
  if (view.querySelector('#batch-global-section')) return;
  view.innerHTML = `
    <div class="page-head">
      <div>
        <h1>Batch-репликация</h1>
        <p class="subtitle">Разовые задачи копирования существующих объектов между кластерами MinIO</p>
      </div>
      <div class="page-actions">
        ${can ? `<button class="btn btn-primary" data-act="batch-new">${icons.plus} Новая batch-задача</button>` : ''}
      </div>
    </div>
    <div class="inline-alert">Batch-репликация копирует существующие объекты отдельной серверной задачей.
      Это тяжёлая операция: нагружает CPU, диски и сеть; обычные правила репликации не заменяет.</div>
    <section class="glass card">
      <div class="card-head">
        <h2>Batch-задачи</h2>
        <button class="btn btn-sm" data-act="batch-global-refresh">${icons.refresh} Обновить</button>
      </div>
      <div id="batch-global-section" class="batch-status-section"><p class="faint">Загрузка...</p></div>
    </section>`;
  localize(view);
  if (state.batchGlobal.jobs.length || state.batchGlobal.detail) {
    renderBatchStatus();
    loadBatchJobs(true, true);
  } else {
    loadBatchJobs(false, true);
  }
}

function globalBatchBucketOptions(sourceId, selected = '') {
  const source = clusterById(sourceId);
  const buckets = ((source && source.buckets) || []).map((item) => item.name).sort();
  if (!buckets.length) return '<option value="" disabled selected>нет бакетов</option>';
  return buckets.map((name) => `<option value="${esc(name)}" ${name === selected ? 'selected' : ''}>${esc(name)}</option>`).join('');
}

function updateGlobalBatchBuckets() {
  const sourceEl = document.getElementById('batch-source-cluster');
  const bucketEl = document.getElementById('batch-bucket');
  if (!sourceEl || !bucketEl) return;
  bucketEl.innerHTML = globalBatchBucketOptions(Number(sourceEl.value), bucketEl.value);
}

function openGlobalBatchModal() {
  if (!canOperate()) return;
  if (state.clusters.length < 2) {
    toast('Нужны минимум два кластера', 'bad');
    return;
  }
  const sourceId = state.clusters[0].id;
  const targetId = state.clusters[1].id;
  const clusterOptions = (selected) => state.clusters.map((cluster) => (
    `<option value="${cluster.id}" ${cluster.id === selected ? 'selected' : ''}>${esc(cluster.name)}</option>`
  )).join('');
  openModal({
    title: 'Новая batch-задача',
    wide: true,
    body: `
      <div class="inline-alert">Batch-репликация копирует выбранный бакет на целевой кластер.
        IAM и остальные бакеты не синхронизируются; это не замена site replication.</div>
      <form data-form="batch-global-start">
        <div class="form-row">
          <div class="field"><label>Источник</label>
            <select class="input" id="batch-source-cluster">${clusterOptions(sourceId)}</select></div>
          <div class="field"><label>Приёмник</label>
            <select class="input" id="batch-target-cluster">${clusterOptions(targetId)}</select></div>
        </div>
        <div class="form-row">
          <div class="field"><label>Бакет</label>
            <select class="input" id="batch-bucket">${globalBatchBucketOptions(sourceId)}</select></div>
          <div class="field"><label>Префикс</label>
            <input class="input" id="batch-prefix" placeholder="опционально, например 2026-10/"></div>
        </div>
        <details class="batch-details">
          <summary>Дополнительные настройки</summary>
          <div class="form-row">
            <div class="field"><label>olderThan</label><input class="input" id="batch-older-than" placeholder="например 30d"></div>
            <div class="field"><label>newerThan</label><input class="input" id="batch-newer-than" placeholder="например 7d"></div>
          </div>
          <div class="form-row">
            <div class="field"><label>createdAfter</label><input class="input" id="batch-created-after" placeholder="дата/время"></div>
            <div class="field"><label>createdBefore</label><input class="input" id="batch-created-before" placeholder="дата/время"></div>
          </div>
          <div class="form-row">
            <div class="field"><label>retry attempts</label>
              <input class="input" type="number" id="batch-retry-attempts" value="10" min="1" max="100"></div>
            <div class="field"><label>retry delay</label>
              <input class="input" id="batch-retry-delay" value="500ms"></div>
          </div>
          <div class="form-row">
            <div class="field"><label>snowball batch</label>
              <input class="input" type="number" id="batch-snowball-batch" value="100" min="1" max="100000"></div>
            <div class="field"><label>snowball smallerThan</label>
              <input class="input" id="batch-snowball-smaller" value="256KiB"></div>
          </div>
          <div class="form-row">
            <label class="checkbox"><input type="checkbox" id="batch-snowball-disable"> отключить snowball</label>
            <label class="checkbox"><input type="checkbox" id="batch-snowball-inmemory" checked> inmemory</label>
          </div>
          <div class="form-row">
            <label class="checkbox"><input type="checkbox" id="batch-snowball-compress"> compress</label>
            <label class="checkbox"><input type="checkbox" id="batch-snowball-skip-errs"> skipErrs</label>
          </div>
        </details>
      </form>`,
    footer: `<button class="btn" data-act="close-modal">Отмена</button>
      <button class="btn btn-primary" data-act="batch-global-start">Запустить batch</button>`,
  });
  const sourceEl = document.getElementById('batch-source-cluster');
  if (sourceEl) sourceEl.addEventListener('change', updateGlobalBatchBuckets);
}

async function startGlobalBatchJob() {
  const val = (id) => {
    const el = document.getElementById(id);
    return el ? el.value : '';
  };
  const checked = (id) => {
    const el = document.getElementById(id);
    return Boolean(el && el.checked);
  };
  const sourceId = Number(val('batch-source-cluster'));
  const targetId = Number(val('batch-target-cluster'));
  const bucket = val('batch-bucket');
  if (!sourceId || !targetId || !bucket) {
    toast('Выберите кластеры и бакет', 'bad');
    return;
  }
  const payload = {
    source_cluster_id: sourceId,
    target_cluster_id: targetId,
    bucket,
    target_bucket: bucket,
    prefix: val('batch-prefix'),
    older_than: val('batch-older-than'),
    newer_than: val('batch-newer-than'),
    created_after: val('batch-created-after'),
    created_before: val('batch-created-before'),
    retry_attempts: Number(val('batch-retry-attempts') || 10),
    retry_delay: val('batch-retry-delay') || '500ms',
    snowball_disable: checked('batch-snowball-disable'),
    snowball_batch: Number(val('batch-snowball-batch') || 100),
    snowball_inmemory: checked('batch-snowball-inmemory'),
    snowball_compress: checked('batch-snowball-compress'),
    snowball_smaller_than: val('batch-snowball-smaller') || '256KiB',
    snowball_skip_errs: checked('batch-snowball-skip-errs'),
  };
  const ok = await confirmDialog(
    'Запустить batch-репликацию?',
    'MinIO запустит отдельную серверную задачу копирования существующих объектов. '
      + 'Это может занять много времени и нагрузить кластеры.',
    'Запустить',
    false,
  );
  if (!ok) return;
  try {
    const result = await api('/api/batch/start', {
      method: 'POST', body: JSON.stringify(payload),
    });
    toast(`Batch запущен${result.job && result.job.id ? `: ${result.job.id}` : ''}`);
    if (state.batchGlobal) {
      state.batchGlobal.selected = null;
      state.batchGlobal.detail = null;
      state.batchGlobal.detailError = '';
      state.batchGlobal.manualSelected = false;
    }
    if (state.route.name !== 'batch') navigate('#/batch');
    else loadBatchJobs(true);
  } catch (e) {
    toast(e.message, 'bad');
  }
}

function confirmDialog(title, text, confirmLabel = 'Удалить', danger = true) {
  return new Promise((resolve) => {
    openModal({
      title,
      body: `<p class="muted" style="padding:4px 0 6px">${esc(text)}</p>`,
      footer: `<button class="btn" data-act="confirm-no">Отмена</button>
        <button class="btn ${danger ? 'btn-danger' : 'btn-primary'}" data-act="confirm-yes">${esc(confirmLabel)}</button>`,
    });
    state.confirmResolve = resolve;
  });
}

function schemeClusterIds(scheme) {
  const ids = new Set();
  if (scheme.source && scheme.source.id) ids.add(scheme.source.id);
  if (scheme.target && scheme.target.id) ids.add(scheme.target.id);
  (scheme.sites || []).forEach((site) => {
    if (site.cluster_id) ids.add(site.cluster_id);
  });
  return [...ids];
}

function schemeActionsMenu(scheme, canStop) {
  const items = [];
  if (canStop) {
    items.push(`<button class="menu-item danger" data-act="scheme-stop"
      data-id="${scheme.id}">Остановить синхронизацию</button>`);
  }
  if (scheme.type === 'site' && isAdmin()) {
    items.push(`<button class="menu-item" data-act="set-ilm-expiry"
      data-id="${scheme.id}" data-enabled="${scheme.replicate_ilm_expiry ? '0' : '1'}">
      ${scheme.replicate_ilm_expiry ? 'Выключить ILM expiry' : 'Включить ILM expiry'}
    </button>`);
  }
  if (isAdmin()) {
    items.push(`<button class="menu-item" data-act="scheme-remove-ui"
      data-id="${scheme.id}">Удалить из интерфейса</button>`);
  }
  if (!items.length) return '';
  return `<details class="action-menu">
    <summary class="btn btn-sm" title="Другие действия">⋯</summary>
    <div class="action-menu-list">${items.join('')}</div>
  </details>`;
}

function schemeTitle(scheme) {
  if (!scheme) return '';
  if (scheme.type === 'site') {
    const names = (scheme.sites || []).map(siteLabel).filter(Boolean);
    return scheme.name || (names.length ? names.join(' ↔ ') : 'site replication');
  }
  return `${scheme.source ? scheme.source.name : '?'} → `
    + `${scheme.target ? scheme.target.name : (scheme.target_endpoint || '?')}`;
}

function confirmHtmlDialog(title, html, confirmLabel = 'Удалить', danger = true) {
  return new Promise((resolve) => {
    openModal({
      title,
      body: html,
      footer: `<button class="btn" data-act="confirm-no">Отмена</button>
        <button class="btn ${danger ? 'btn-danger' : 'btn-primary'}" data-act="confirm-yes">${esc(confirmLabel)}</button>`,
    });
    state.confirmResolve = resolve;
  });
}

function setFormError(form, message) {
  const el = form.querySelector('.error');
  if (el) {
    el.textContent = message || '';
    localize(el);
  }
}

function toast(message, kind = 'ok') {
  const root = $('#toast-root');
  const el = document.createElement('div');
  el.className = `toast ${kind}`;
  el.textContent = message;
  root.appendChild(el);
  localize(el);
  setTimeout(() => {
    el.style.transition = 'opacity .3s';
    el.style.opacity = '0';
    setTimeout(() => el.remove(), 350);
  }, 4200);
}

/* ------------------------------------------------------------------ cluster modals */

function openAddCluster() {
  openModal({
    title: 'Добавить кластер',
    body: `<form data-form="cluster-add">
      <div class="field"><label>Название кластера</label>
        <input class="input" name="name" required maxlength="64" placeholder="например, s3-cluster-1">
        <span class="hint">Это имя станет названием вкладки.</span></div>
      <div class="field"><label>Endpoint</label>
        <input class="input" name="endpoint" required placeholder="http://minio.example:9000">
        <span class="hint">Алгоритм S3 (admin API) — только MinIO. Адрес должен быть доступен из контейнера.</span></div>
      <div class="form-row">
        <div class="field"><label>Access key</label><input class="input" name="access_key" required autocomplete="off"></div>
        <div class="field"><label>Secret key</label><input class="input" type="password" name="secret_key" required autocomplete="new-password"></div>
      </div>
      <div class="form-row">
        <div class="field"><label>Region (необязательно)</label><input class="input" name="region" placeholder="us-east-1"></div>
        <div class="field"><label>&nbsp;</label>
          <label class="checkbox"><input type="checkbox" name="insecure"> Не проверять TLS-сертификат</label></div>
      </div>
      <div id="cluster-probe"></div>
      <div class="error"></div>
    </form>`,
    footer: `<button class="btn" data-act="close-modal">Отмена</button>
      <button class="btn" data-act="probe-cluster">Проверить</button>
      <button class="btn btn-primary" data-act="submit-form" data-form="cluster-add">Добавить</button>`,
  });
}

function readAddCluster(form) {
  const fd = new FormData(form);
  return {
    name: (fd.get('name') || '').toString().trim(),
    endpoint: (fd.get('endpoint') || '').toString().trim(),
    access_key: (fd.get('access_key') || '').toString(),
    secret_key: (fd.get('secret_key') || '').toString(),
    insecure: fd.get('insecure') === 'on',
    region: (fd.get('region') || '').toString().trim(),
  };
}

async function probeCluster(btn) {
  const form = $('form[data-form="cluster-add"]');
  const box = $('#cluster-probe');
  const body = readAddCluster(form);
  if (!body.endpoint || !body.access_key || !body.secret_key) {
    box.innerHTML = '<div class="inline-alert">Заполните endpoint, access key и secret key.</div>';
    return;
  }
  btn.disabled = true;
  box.innerHTML = '<div class="inline-alert">Проверяю подключение…</div>';
  try {
    const res = await api('/api/clusters/probe', { method: 'POST', body: JSON.stringify(body) });
    box.innerHTML = `<div class="inline-alert good">Подключение успешно: ${esc(res.version || 'MinIO')},
      ${res.nodes_total} узл., ${res.buckets_count} бакетов.</div>`;
  } catch (e) {
    box.innerHTML = `<div class="inline-alert bad">${esc(e.message)}</div>`;
  } finally {
    btn.disabled = false;
  }
}

function openClusterSettings(id) {
  const c = clusterById(id);
  if (!c) return;
  openModal({
    title: `Настройки: ${c.name}`,
    body: `<form data-form="cluster-edit" data-id="${c.id}">
      <div class="field"><label>Название</label><input class="input" name="name" value="${esc(c.name)}" required></div>
      <div class="field"><label>Endpoint</label><input class="input" name="endpoint" value="${esc(c.endpoint)}" required></div>
      <div class="form-row">
        <div class="field"><label>Access key</label>
          <input class="input" name="access_key" placeholder="оставить ${esc(c.access_key_masked)}" autocomplete="off"></div>
        <div class="field"><label>Secret key</label>
          <input class="input" type="password" name="secret_key" placeholder="оставить без изменений" autocomplete="new-password"></div>
      </div>
      <div class="form-row">
        <div class="field"><label>Region</label><input class="input" name="region" value="${esc(c.region || '')}"></div>
        <div class="field"><label>&nbsp;</label>
          <label class="checkbox"><input type="checkbox" name="insecure" ${c.insecure ? 'checked' : ''}> Не проверять TLS</label></div>
      </div>
      <div class="error"></div>
      ${isAdmin() ? `<div class="sep" style="height:1px;background:var(--line);margin:14px 0"></div>
        <button type="button" class="btn btn-danger" data-act="cluster-delete" data-id="${c.id}">
          ${icons.trash} Удалить кластер</button>` : ''}
    </form>`,
    footer: `<button class="btn" data-act="close-modal">Отмена</button>
      <button class="btn btn-primary" data-act="submit-form" data-form="cluster-edit">Сохранить</button>`,
  });
}

function lifecycleRuleSummary(rule) {
  const parts = [];
  if (rule.prefix) parts.push(`prefix: ${rule.prefix}`);
  if (rule.tags) parts.push(`tags: ${rule.tags}`);
  if (rule.expire_days !== null && rule.expire_days !== undefined) {
    parts.push(`expire: ${rule.expire_days} d`);
  }
  if (rule.noncurrent_expire_days !== null && rule.noncurrent_expire_days !== undefined) {
    parts.push(`noncurrent: ${rule.noncurrent_expire_days} d`);
  }
  if (rule.newer_noncurrent) parts.push(`keep newer: ${rule.newer_noncurrent}`);
  if (rule.expire_delete_marker) parts.push('delete markers');
  if (rule.expire_all_versions) parts.push('all versions');
  return parts.join(' · ') || '—';
}

function renderLifecycleModal(clusterId, bucket, rules) {
  const body = $('#modal-root .modal-body');
  if (!body) return;
  const can = canOperate();
  const rows = rules.length ? `<div class="table-wrap"><table class="table">
    <thead><tr><th>ID</th><th>Статус</th><th>Фильтр и действие</th>${can ? '<th></th>' : ''}</tr></thead>
    <tbody>${rules.map((rule) => `<tr>
      <td class="mono">${esc(rule.id)}</td>
      <td><span class="pill ${rule.status === 'Enabled' ? 'ok' : 'warn'}">
        ${rule.status === 'Enabled' ? 'активно' : 'выключено'}</span></td>
      <td style="font-size:12px">${esc(lifecycleRuleSummary(rule))}</td>
      ${can ? `<td class="row-actions">
        <button class="btn btn-sm btn-danger" data-act="lifecycle-delete"
          data-cluster="${clusterId}" data-bucket="${esc(bucket)}"
          data-rule="${esc(rule.id)}" title="Удалить правило">${icons.trash}</button>
      </td>` : ''}
    </tr>`).join('')}</tbody></table></div>`
    : '<p class="faint">Правил lifecycle нет.</p>';
  const form = can ? `
    <div class="card-head" style="margin-top:14px"><h3 style="font-size:14px">Добавить правило</h3></div>
    <form data-form="lifecycle-add" data-cluster="${clusterId}" data-bucket="${esc(bucket)}">
      <div class="form-row">
        <div class="field"><label>Префикс</label>
          <input class="input" name="prefix" placeholder="например, logs/"></div>
        <div class="field"><label>Теги</label>
          <input class="input" name="tags" placeholder="key=value&key2=value2"></div>
      </div>
      <div class="form-row">
        <div class="field"><label>Удалить текущие версии через, дней</label>
          <input class="input" type="number" name="expire_days" min="1"></div>
        <div class="field"><label>Удалить noncurrent через, дней</label>
          <input class="input" type="number" name="noncurrent_expire_days" min="1"></div>
      </div>
      <label class="checkbox"><input type="checkbox" name="expire_delete_marker">
        Удалять delete-маркеры без версий</label>
      <label class="checkbox"><input type="checkbox" name="expire_all_versions">
        Удалять все версии объекта</label>
      <div class="error"></div>
      <button class="btn btn-primary" type="submit">Добавить правило</button>
    </form>` : '';
  body.innerHTML = rows + form;
  localize(body);
}

async function reloadLifecycle(clusterId, bucket) {
  const data = await api(
    `/api/clusters/${clusterId}/buckets/${encodeURIComponent(bucket)}/lifecycle`,
  );
  renderLifecycleModal(clusterId, bucket, data.rules || []);
}

async function openLifecycle(clusterId, bucket) {
  const cluster = clusterById(clusterId);
  if (!cluster) return;
  openModal({
    title: `Lifecycle · ${cluster.name}/${bucket}`,
    wide: true,
    body: '<p class="faint">Загрузка…</p>',
    footer: '<button class="btn" data-act="close-modal">Закрыть</button>',
  });
  try {
    await reloadLifecycle(clusterId, bucket);
  } catch (e) {
    const body = $('#modal-root .modal-body');
    if (body) {
      body.innerHTML = `<div class="inline-alert bad">${esc(e.message)}</div>`;
      localize(body);
    }
  }
}

function openBucketCreate(clusterId) {
  const c = clusterById(clusterId);
  if (!c) return;
  openModal({
    title: `Новый бакет · ${c.name}`,
    body: `<form data-form="bucket-create" data-cluster="${c.id}">
      <div class="field"><label>Имя бакета</label>
        <input class="input" name="name" required placeholder="например, ppi-search-results" autofocus>
        <span class="hint">3–63 символа: a-z, 0-9, точка, дефис.</span></div>
      <div class="error"></div>
    </form>`,
    footer: `<button class="btn" data-act="close-modal">Отмена</button>
      <button class="btn btn-primary" data-act="submit-form" data-form="bucket-create">Создать</button>`,
  });
}

function bucketDeleteLabel(count) {
  if (isEnglish()) return count ? `Delete selected (${count})` : 'Delete selected';
  return count ? `Удалить выбранные (${count})` : 'Удалить выбранные';
}

function updateBucketDeleteButton() {
  const btn = $('#buckets-delete-btn');
  if (!btn) return;
  const all = $$('.bucket-select');
  const selected = all.filter((cb) => cb.checked);
  btn.disabled = selected.length === 0;
  btn.innerHTML = `${icons.trash} ${bucketDeleteLabel(selected.length)}`;
  const selectAll = $('#buckets-select-all');
  if (selectAll) {
    selectAll.checked = all.length > 0 && selected.length === all.length;
    selectAll.indeterminate = selected.length > 0 && selected.length < all.length;
  }
}

async function deleteBuckets(clusterId, bucketNames, triggerEl) {
  const names = [...new Set((bucketNames || []).filter(Boolean))];
  if (!names.length) return;
  const en = isEnglish();
  const related = new Set();
  let hasSiteReplication = false;
  for (const scheme of state.schemes) {
    if (!schemeClusterIds(scheme).includes(clusterId)) continue;
    if (scheme.type === 'site') {
      hasSiteReplication = true;
      continue;
    }
    (scheme.buckets || []).forEach((bucket) => {
      if (names.includes(bucket)) related.add(bucket);
    });
  }
  const title = names.length === 1
    ? (en ? `Delete bucket ${names[0]}?` : `Удалить бакет ${names[0]}?`)
    : (en ? `Delete selected buckets (${names.length})?` : `Удалить выбранные бакеты (${names.length})?`);
  const list = names.map((name) => `<li><code>${esc(name)}</code></li>`).join('');
  const warning = en
    ? 'All objects, nested folders and all versions will be permanently deleted. This cannot be undone.'
    : 'Будут безвозвратно удалены все объекты, вложенные папки и все версии. Восстановить данные невозможно.';
  const relatedWarning = related.size
    ? (en
      ? `Buckets involved in replication: ${[...related].join(', ')}. Deletion may affect related clusters.`
      : `Бакеты участвуют в репликации: ${[...related].join(', ')}. Удаление может затронуть связанные кластеры.`)
    : '';
  const siteWarning = hasSiteReplication
    ? (en
      ? 'The cluster participates in site replication — deletion may propagate to other sites.'
      : 'Кластер участвует в site replication — удаление может распространиться на другие сайты.')
    : '';
  const html = `
    <p class="muted" style="margin:4px 0 8px">${en ? 'Buckets to delete:' : 'Будут удалены бакеты:'}</p>
    <ul style="margin:0 0 12px;padding-left:22px">${list}</ul>
    <div class="inline-alert bad">${icons.warn}<span>${warning}</span></div>
    ${relatedWarning ? `<div class="inline-alert bad" style="margin-top:8px">${icons.warn}<span>${esc(relatedWarning)}</span></div>` : ''}
    ${siteWarning ? `<div class="inline-alert bad" style="margin-top:8px">${icons.warn}<span>${esc(siteWarning)}</span></div>` : ''}`;
  const ok = await confirmHtmlDialog(title, html, en ? 'Delete permanently' : 'Удалить навсегда');
  if (!ok) return;
  const oldHtml = triggerEl ? triggerEl.innerHTML : '';
  if (triggerEl) {
    triggerEl.disabled = true;
    triggerEl.innerHTML = `<span class="spinner"></span> ${en ? 'Deleting…' : 'Удаляю…'}`;
  }
  try {
    const result = await api(`/api/clusters/${clusterId}/buckets/delete`, {
      method: 'POST',
      body: JSON.stringify({ buckets: names, force: true }),
    });
    const deleted = result.deleted || [];
    const errors = result.errors || [];
    if (deleted.length) {
      const message = en
        ? `Deleted ${deleted.length} ${deleted.length === 1 ? 'bucket' : 'buckets'}`
        : (deleted.length === 1 ? `Бакет ${deleted[0]} удалён` : `Удалено бакетов: ${deleted.length}`);
      toast(message, 'warn');
    }
    if (errors.length) {
      const message = errors.map((item) => `${item.bucket}: ${item.message}`).join('; ');
      toast(message, 'bad');
    }
    await refreshAll();
    refreshView(true);
  } finally {
    if (triggerEl && triggerEl.isConnected) {
      triggerEl.disabled = false;
      triggerEl.innerHTML = oldHtml;
      updateBucketDeleteButton();
    }
  }
}

let bucketBrowser = null;
let bucketBrowserReq = 0;
let bucketBrowserSort = { key: 'name', dir: 'asc' };

function bucketBrowserCrumbs(clusterId, bucket, prefix) {
  const parts = String(prefix || '').split('/').filter(Boolean);
  const crumbs = [];
  crumbs.push(parts.length
    ? `<button class="link-btn crumb" data-act="bucket-browse-crumb" data-cluster="${clusterId}"
        data-bucket="${esc(bucket)}" data-prefix="">${esc(bucket)}</button>`
    : `<span class="crumb current">${esc(bucket)}</span>`);
  let acc = '';
  parts.forEach((part, index) => {
    acc += `${part}/`;
    crumbs.push('<span class="crumb-sep">/</span>');
    if (index === parts.length - 1) {
      crumbs.push(`<span class="crumb current">${esc(part)}</span>`);
    } else {
      crumbs.push(`<button class="link-btn crumb" data-act="bucket-browse-crumb"
        data-cluster="${clusterId}" data-bucket="${esc(bucket)}"
        data-prefix="${esc(acc)}">${esc(part)}</button>`);
    }
  });
  return crumbs.join('');
}

function bucketBrowserSelect(clusterId, bucket) {
  const cluster = clusterById(clusterId);
  const names = ((cluster && cluster.buckets) || []).map((b) => b.name);
  if (!names.includes(bucket)) names.unshift(bucket);
  return `<select class="input" data-act="bucket-browse-select" data-cluster="${clusterId}"
    aria-label="Бакет">
    ${names.map((name) => `<option value="${esc(name)}" ${name === bucket ? 'selected' : ''}>
      ${esc(name)}</option>`).join('')}
  </select>`;
}

function fmtObjectDate(value) {
  if (!value) return '—';
  return fmtDate(String(value).replace(/(\.\d{3})\d+/, '$1'));
}

function bucketBrowserTargetPath(item) {
  if (item.type === 'folder') return item.prefix || `${item.path}/`;
  return item.path || item.name;
}

function sortedBucketItems(items) {
  const key = bucketBrowserSort.key;
  const dir = bucketBrowserSort.dir === 'desc' ? -1 : 1;
  const text = (value) => String(value || '').toLocaleLowerCase(locale());
  const compareText = (a, b) => text(a).localeCompare(text(b), locale(), { numeric: true });
  const time = (value) => {
    if (!value) return 0;
    const parsed = Date.parse(String(value).replace(/(\.\d{3})\d+/, '$1'));
    return Number.isNaN(parsed) ? 0 : parsed;
  };
  return [...items].sort((a, b) => {
    if (a.type !== b.type) return a.type === 'folder' ? -1 : 1;
    let cmp = 0;
    if (key === 'size' && a.type === 'file') {
      cmp = (Number(a.size) || 0) - (Number(b.size) || 0);
    } else if (key === 'modified') {
      cmp = time(a.modified) - time(b.modified);
      if (!cmp) cmp = compareText(a.name, b.name);
    } else {
      cmp = compareText(a.name, b.name);
    }
    return cmp * dir;
  });
}

function bucketSortHeader(key, label, cls = '') {
  const active = bucketBrowserSort.key === key;
  const arrow = active ? (bucketBrowserSort.dir === 'asc' ? ' ↑' : ' ↓') : '';
  return `<th${cls ? ` class="${cls}"` : ''}><button class="link-btn sort-btn${active ? ' active' : ''}"
    data-act="bucket-sort" data-key="${key}">${label}${arrow}</button></th>`;
}

function updateBucketItemDeleteButton() {
  const btn = $('#bucket-items-delete-btn');
  if (!btn) return;
  const all = $$('.bucket-item-select');
  const selected = all.filter((cb) => cb.checked);
  btn.disabled = selected.length === 0;
  btn.innerHTML = `${icons.trash} ${bucketDeleteLabel(selected.length)}`;
  if (bucketBrowser) {
    bucketBrowser.selected = new Set(selected.map((cb) => cb.dataset.path));
  }
  const selectAll = $('#bucket-items-select-all');
  if (selectAll) {
    selectAll.checked = all.length > 0 && selected.length === all.length;
    selectAll.indeterminate = selected.length > 0 && selected.length < all.length;
  }
}

function bucketBrowserHTML(data) {
  const en = isEnglish();
  const canWrite = canOperate();
  const clusterId = data.cluster_id;
  const bucket = data.bucket;
  const prefix = data.prefix || '';
  const items = data.items || [];
  const sorted = sortedBucketItems(items);
  const stats = data.bucket_stats || {};
  const selected = (bucketBrowser && bucketBrowser.selected) || new Set();
  const folderCount = items.filter((item) => item.type === 'folder').length;
  const fileCount = items.length - folderCount;
  const rows = sorted.length ? sorted.map((item) => {
    const targetPath = bucketBrowserTargetPath(item);
    const checked = selected.has(targetPath) ? 'checked' : '';
    const checkbox = canWrite ? `<td><input type="checkbox" class="bucket-item-select"
      data-path="${esc(targetPath)}" ${checked} aria-label="${en ? 'Select' : 'Выбрать'} ${esc(item.name)}"></td>` : '';
    if (item.type === 'folder') {
      return `<tr>
        ${checkbox}
        <td><button class="link-btn folder-link" data-act="bucket-browse-folder"
          data-cluster="${clusterId}" data-bucket="${esc(bucket)}"
          data-prefix="${esc(item.prefix || '')}">${icons.folder}<span>${esc(item.name)}/</span></button></td>
        <td class="num">—</td>
        <td>${fmtObjectDate(item.modified)}</td>
        <td class="row-actions">${canWrite ? `<button class="btn btn-sm btn-danger"
          data-act="bucket-item-delete" data-path="${esc(targetPath)}" data-type="folder"
          title="${en ? 'Delete' : 'Удалить'}" aria-label="${en ? 'Delete' : 'Удалить'}">${icons.trash}</button>` : ''}</td>
      </tr>`;
    }
    const size = Number(item.size) || 0;
    const downloadUrl = `/api/clusters/${clusterId}/buckets/${encodeURIComponent(bucket)}`
      + `/download?path=${encodeURIComponent(item.path || item.name)}`;
    return `<tr>
      ${checkbox}
      <td class="bname">${esc(item.name)}</td>
      <td class="num" title="${esc(String(size))} ${en ? 'bytes' : 'байт'}">${fmtBytes(size)}</td>
      <td>${fmtObjectDate(item.modified)}</td>
      <td class="row-actions">
        <a class="btn btn-sm btn-icon" href="${esc(downloadUrl)}"
          download="${esc(item.name)}" title="${en ? 'Download' : 'Скачать'}"
          aria-label="${en ? 'Download' : 'Скачать'}">${icons.download}</a>
        ${canWrite ? `<button class="btn btn-sm btn-danger" data-act="bucket-item-delete"
          data-path="${esc(targetPath)}" data-type="file"
          title="${en ? 'Delete' : 'Удалить'}" aria-label="${en ? 'Delete' : 'Удалить'}">${icons.trash}</button>` : ''}
      </td>
    </tr>`;
  }).join('') : `<tr><td colspan="${canWrite ? 5 : 4}"><div class="empty" style="padding:24px">${
    en ? (prefix ? 'Folder is empty' : 'Bucket is empty')
      : (prefix ? 'Папка пуста' : 'В бакете нет объектов')
  }</div></td></tr>`;
  const folderForm = canWrite ? `
    <div id="bucket-new-folder" class="bucket-folder-form" hidden>
      <form data-form="bucket-folder" data-cluster="${clusterId}"
        data-bucket="${esc(bucket)}" data-prefix="${esc(prefix)}">
        <input class="input" name="name" required autocomplete="off"
          placeholder="${en ? 'Folder name, e.g. docs/2026' : 'Имя папки, например docs/2026'}">
        <button class="btn btn-sm btn-primary" type="submit">${en ? 'Create' : 'Создать'}</button>
        <button class="btn btn-sm" type="button" data-act="bucket-folder-cancel">
          ${en ? 'Cancel' : 'Отмена'}</button>
        <div class="error"></div>
      </form>
    </div>` : '';
  if (selected.size && !items.some((item) => selected.has(bucketBrowserTargetPath(item)))) {
    selected.clear();
  }
  return `<div class="bucket-browser">
    <div class="bucket-browser-bar">
      ${bucketBrowserSelect(clusterId, bucket)}
      <div style="display:flex;gap:8px;flex-wrap:wrap">
        ${canWrite ? `<button class="btn btn-sm" data-act="bucket-browse-new-folder">
          ${icons.folder} ${en ? 'New folder' : 'Новая папка'}</button>
        <button class="btn btn-sm" data-act="bucket-browse-upload">
          ${icons.upload} ${en ? 'Upload files' : 'Загрузить файлы'}</button>
        <button class="btn btn-sm btn-danger" id="bucket-items-delete-btn"
          data-act="bucket-items-delete-selected" disabled>${icons.trash} ${bucketDeleteLabel(0)}</button>
        <input type="file" id="bucket-upload-input" multiple hidden>` : ''}
        <button class="btn btn-sm" data-act="bucket-browse-refresh">
          ${icons.refresh} ${en ? 'Refresh' : 'Обновить'}</button>
      </div>
    </div>
    <div class="breadcrumbs">${bucketBrowserCrumbs(clusterId, bucket, prefix)}</div>
    <div class="bucket-browser-stats">
      <span>${en ? 'Bucket size' : 'Размер бакета'}: <b>${fmtBytes(stats.size_bytes || 0)}</b></span>
      <span>${en ? 'Objects' : 'Объектов'}: <b>${fmtNum.format(stats.objects || 0)}</b></span>
      <span>${en ? 'Versions' : 'Версий'}: <b>${fmtNum.format(stats.versions || 0)}</b></span>
      <span>${en ? 'Folders' : 'Папок'}: <b>${folderCount}</b></span>
      <span>${en ? 'Files' : 'Файлов'}: <b>${fileCount}</b></span>
    </div>
    ${folderForm}
    <div id="bucket-upload-status" class="bucket-upload-status" hidden></div>
    <div class="table-wrap"><table class="table">
      <thead><tr>
        ${canWrite ? `<th style="width:28px"><input type="checkbox" id="bucket-items-select-all"
          aria-label="${en ? 'Select all' : 'Выбрать все'}"></th>` : ''}
        ${bucketSortHeader('name', en ? 'Name' : 'Имя')}
        ${bucketSortHeader('size', en ? 'Size' : 'Размер', 'num')}
        ${bucketSortHeader('modified', en ? 'Modified' : 'Изменён')}
        <th></th>
      </tr></thead>
      <tbody>${rows}</tbody>
    </table></div>
  </div>`;
}

async function openBucketBrowser(clusterId, bucket, prefix = '') {
  const cluster = clusterById(clusterId);
  openModal({
    title: `Файлы · ${cluster ? cluster.name : clusterId}/${bucket}`,
    wide: true,
    body: '<p class="faint">Загрузка…</p>',
    footer: '<button class="btn" data-act="close-modal">Закрыть</button>',
  });
  await loadBucketBrowser(clusterId, bucket, prefix);
}

async function loadBucketBrowser(clusterId, bucket, prefix = '') {
  const req = ++bucketBrowserReq;
  bucketBrowser = { clusterId, bucket, prefix, data: null, selected: new Set() };
  const initialBody = $('#modal-root .modal-body');
  if (initialBody) {
    initialBody.innerHTML = '<p class="faint">Загрузка…</p>';
    localize(initialBody);
  }
  try {
    const data = await api(
      `/api/clusters/${clusterId}/buckets/${encodeURIComponent(bucket)}/browse`
        + `?prefix=${encodeURIComponent(prefix || '')}`,
    );
    if (req !== bucketBrowserReq) return;
    bucketBrowser = {
      clusterId, bucket, prefix: data.prefix || '', data, selected: new Set(),
    };
    const body = $('#modal-root .modal-body');
    if (!body) return;
    body.innerHTML = bucketBrowserHTML(data);
    localize(body);
    updateBucketItemDeleteButton();
  } catch (e) {
    if (req !== bucketBrowserReq) return;
    const body = $('#modal-root .modal-body');
    if (body) {
      body.innerHTML = `<div class="inline-alert bad">${icons.warn}<span>${esc(e.message)}</span></div>`;
      localize(body);
    }
  }
}

async function deleteBucketItems(paths, triggerEl) {
  if (!bucketBrowser || !paths || !paths.length) return;
  const names = [...new Set(paths)];
  const en = isEnglish();
  const { clusterId, bucket, prefix } = bucketBrowser;
  const displayNames = names.map((path) => path);
  let title;
  if (displayNames.length === 1) {
    title = en ? `Delete ${displayNames[0]}?` : `Удалить ${displayNames[0]}?`;
  } else {
    title = en
      ? `Delete selected items (${displayNames.length})?`
      : `Удалить выбранные (${displayNames.length})?`;
  }
  const info = en
    ? 'Selected files and folders will be permanently deleted. Folders are deleted with all contents. All object versions will also be removed.'
    : 'Выбранные файлы и папки будут удалены безвозвратно. Папки удаляются со всем содержимым. Все версии объектов также будут удалены.';
  const html = `
    <p class="muted" style="margin:4px 0 8px">${en ? 'To be deleted:' : 'Будет удалено:'}</p>
    <ul style="margin:0 0 12px;padding-left:22px">${displayNames.map((name) => `<li><code>${esc(name)}</code></li>`).join('')}</ul>
    <div class="inline-alert bad">${icons.warn}<span>${info}</span></div>`;
  const ok = await confirmHtmlDialog(
    title, html, en ? 'Delete permanently' : 'Удалить навсегда',
  );
  if (!ok) return;
  const oldHtml = triggerEl ? triggerEl.innerHTML : '';
  if (triggerEl) {
    triggerEl.disabled = true;
    triggerEl.innerHTML = `<span class="spinner"></span> ${en ? 'Deleting…' : 'Удаляю…'}`;
  }
  try {
    const result = await api(
      `/api/clusters/${clusterId}/buckets/${encodeURIComponent(bucket)}/objects/delete`,
      { method: 'POST', body: JSON.stringify({ paths: names }) },
    );
    const deleted = result.deleted || [];
    const errors = result.errors || [];
    if (deleted.length) {
      toast(en ? `Deleted: ${deleted.length}` : `Удалено: ${deleted.length}`, 'warn');
    }
    if (errors.length) {
      toast(errors.map((item) => `${item.path}: ${item.message}`).join('; '), 'bad');
    }
    await refreshAll();
    if (bucketBrowser && bucketBrowser.clusterId === clusterId
        && bucketBrowser.bucket === bucket) {
      await loadBucketBrowser(clusterId, bucket, prefix);
    }
  } finally {
    if (triggerEl && triggerEl.isConnected) {
      triggerEl.disabled = false;
      triggerEl.innerHTML = oldHtml;
      updateBucketItemDeleteButton();
    }
  }
}

let bucketUploadBusy = false;

async function uploadBucketFiles(files) {
  if (!bucketBrowser || bucketUploadBusy) return;
  const en = isEnglish();
  const { clusterId, bucket, prefix } = bucketBrowser;
  bucketUploadBusy = true;
  const setStatus = (html) => {
    const node = $('#bucket-upload-status');
    if (!node) return;
    node.hidden = false;
    node.innerHTML = html;
  };
  let uploaded = 0;
  const errors = [];
  try {
    for (let i = 0; i < files.length; i += 1) {
      const file = files[i];
      setStatus(`<span class="spinner"></span> ${en ? 'Uploading' : 'Загрузка'} ${i + 1}/${files.length}: <b>${esc(file.name)}</b>`);
      try {
        const res = await fetch(
          `/api/clusters/${clusterId}/buckets/${encodeURIComponent(bucket)}/upload`
            + `?prefix=${encodeURIComponent(prefix)}&filename=${encodeURIComponent(file.name)}`,
          {
            method: 'POST',
            credentials: 'same-origin',
            headers: { 'Content-Type': file.type || 'application/octet-stream' },
            body: file,
          },
        );
        let data = null;
        try { data = await res.json(); } catch (e) { /* ignore */ }
        if (res.status === 401) {
          state.me = null;
          renderLogin();
          throw new Error(en ? 'Authorization required' : 'Требуется авторизация');
        }
        if (!res.ok) {
          throw new Error((data && (data.detail || data.message)) || `HTTP ${res.status}`);
        }
        uploaded += 1;
      } catch (e) {
        errors.push(`${file.name}: ${e.message}`);
      }
    }
  } finally {
    bucketUploadBusy = false;
  }
  if (!state.me) return;
  const statusNode = $('#bucket-upload-status');
  if (statusNode) {
    statusNode.innerHTML = `<span>${en ? 'Uploaded' : 'Загружено'}: <b>${uploaded}</b>${
      errors.length ? ` · ${en ? 'errors' : 'ошибок'}: <b>${errors.length}</b>` : ''}</span>`;
  }
  if (errors.length) toast(errors.join('; '), 'bad');
  if (uploaded) {
    toast(en ? `Uploaded files: ${uploaded}` : `Загружено файлов: ${uploaded}`);
  }
  await refreshAll();
  if (bucketBrowser && bucketBrowser.clusterId === clusterId
      && bucketBrowser.bucket === bucket && bucketBrowser.prefix === prefix) {
    await loadBucketBrowser(clusterId, bucket, prefix);
  }
}

/* ------------------------------------------------------------------ scheme modal */

let schemeModal = null;

function defaultRule() {
  return {
    flags: ['delete', 'delete-marker', 'existing-objects'],
    prefix: '', tags: '', storage_class: '', bandwidth: '', sync: false, priority: '',
  };
}

function openAddScheme(preselectSource, preselectTarget) {
  if (state.clusters.length < 2) {
    toast('Нужно минимум два кластера', 'bad');
    return;
  }
  schemeModal = {
    type: 'bucket',
    buckets: [],
    rules: [defaultRule()],
    direction: 'one_way',
  };
  const options = state.clusters.map((c) => `<option value="${c.id}">${esc(c.name)}</option>`).join('');
  const src = Number(preselectSource) || state.clusters[0].id;
  const requestedTarget = Number(preselectTarget) || 0;
  const tgt = requestedTarget && requestedTarget !== src
    && state.clusters.some((c) => c.id === requestedTarget)
    ? requestedTarget
    : state.clusters.find((c) => c.id !== src).id;
  const siteChecks = state.clusters.map((c, index) => `
    <label class="checkbox"><input type="checkbox" name="site-cluster" value="${c.id}"
      ${index < 2 ? 'checked' : ''}> ${esc(c.name)}</label>`).join('');

  openModal({
    title: 'Новая схема синхронизации',
    wide: true,
    body: `<form data-form="scheme-add">
      <div class="field"><label>Тип схемы</label>
        <div class="form-row" style="grid-template-columns:1fr 1fr">
          <label class="checkbox"><input type="radio" name="scheme-type" value="bucket" checked>
            Bucket replication</label>
          <label class="checkbox"><input type="radio" name="scheme-type" value="site">
            Site replication</label>
        </div>
      </div>

      <div id="scheme-bucket-section">
        <div class="form-row">
          <div class="field"><label>Кластер-источник</label>
            <select class="input" id="sc-source" name="source_id">${options}</select></div>
          <div class="field"><label>Кластер-приёмник</label>
            <select class="input" id="sc-target" name="target_id">${options}</select></div>
        </div>

        <div class="field"><label>Бакеты</label>
          <div style="display:flex;gap:8px">
            <input class="input" id="sc-bucket" list="sc-bucket-list"
              placeholder="имя бакета, Enter — добавить">
            <button type="button" class="btn" data-act="scheme-add-bucket">Добавить</button>
          </div>
          <datalist id="sc-bucket-list"></datalist>
          <div id="sc-bucket-chips" class="kv" style="margin-top:8px"></div>
          <span class="hint">Можно добавить несколько бакетов — правила создадутся для каждого.</span>
        </div>

        <div id="scheme-precheck"></div>

        <div class="field"><label>Направление</label>
          <label class="checkbox"><input type="radio" name="direction" value="one_way" checked>
            Однонаправленная — источник → приёмник</label>
          <label class="checkbox"><input type="radio" name="direction" value="both">
            Двусторонняя — создаются два правила на бакет</label></div>

        <div class="field"><label>Правила</label>
          <div id="sc-rules"></div>
          <button type="button" class="btn btn-sm" data-act="scheme-add-rule">${icons.plus} Правило</button>
          <span class="hint">Несколько правил на бакет: разные фильтры (prefix/теги), приоритеты, флаги.</span>
        </div>

        <details style="margin:8px 0 4px">
          <summary class="muted" style="cursor:pointer;font-size:13px">Дополнительно</summary>
          <div class="field" style="margin-top:10px"><label>Своё имя целевого бакета</label>
            <input class="input" name="target_bucket" placeholder="только для одного бакета и one-way">
            <span class="hint">По умолчанию имя бакета на приёмнике совпадает с источником.</span></div>
        </details>
      </div>

      <div id="scheme-site-section" class="hidden">
        <div class="field"><label>Сайты (минимум 2)</label>
          <div class="kv">${siteChecks}</div></div>
        <label class="checkbox"><input type="checkbox" name="replicate_ilm_expiry">
          Реплицировать ILM expiry</label>
        <div class="inline-alert">Site replication реплицирует все бакеты, IAM и конфигурацию.
          Выбрать отдельные бакеты нельзя. Если она уже настроена, схема появится
          автоматически — повторно создавать не нужно.</div>
      </div>

      <div class="error"></div>
    </form>`,
    footer: `<button class="btn" data-act="close-modal">Отмена</button>
      <button class="btn btn-primary" data-act="submit-form" data-form="scheme-add">Создать схему</button>`,
  });

  const sourceSelect = $('#sc-source');
  const targetSelect = $('#sc-target');
  sourceSelect.value = String(src);
  targetSelect.value = String(tgt);
  fillBucketDatalist();
  renderBucketChips();
  renderRuleBlocks();

  sourceSelect.addEventListener('change', () => {
    if (targetSelect.value === sourceSelect.value) {
      const alt = state.clusters.find((c) => String(c.id) !== sourceSelect.value);
      if (alt) targetSelect.value = String(alt.id);
    }
    fillBucketDatalist();
    schedulePrecheck();
  });
  targetSelect.addEventListener('change', schedulePrecheck);
  $('#sc-bucket').addEventListener('keydown', (e) => {
    if (e.key === 'Enter') {
      e.preventDefault();
      addSchemeBucket();
    }
  });
  $$('input[name="scheme-type"]').forEach((radio) => {
    radio.addEventListener('change', () => {
      if (!radio.checked) return;
      schemeModal.type = radio.value;
      $('#scheme-bucket-section').classList.toggle('hidden', radio.value !== 'bucket');
      $('#scheme-site-section').classList.toggle('hidden', radio.value !== 'site');
    });
  });
}

function fillBucketDatalist() {
  const source = clusterById(Number($('#sc-source')?.value));
  const list = $('#sc-bucket-list');
  if (!list) return;
  list.innerHTML = (source?.buckets || [])
    .map((b) => `<option value="${esc(b.name)}"></option>`).join('');
}

function addSchemeBucket() {
  const input = $('#sc-bucket');
  if (!input || !schemeModal) return;
  const name = (input.value || '').trim();
  if (!/^[a-z0-9][a-z0-9.\-]{1,61}[a-z0-9]$/.test(name) || name.includes('..')) {
    toast('Некорректное имя бакета', 'bad');
    return;
  }
  if (!schemeModal.buckets.includes(name)) schemeModal.buckets.push(name);
  input.value = '';
  renderBucketChips();
  schedulePrecheck();
}

function renderBucketChips() {
  const box = $('#sc-bucket-chips');
  if (!box || !schemeModal) return;
  box.innerHTML = schemeModal.buckets.map((bucket) => `<span class="pill accent"
    style="gap:6px;padding-right:4px">${esc(bucket)}
    <button type="button" class="icon-btn" style="width:18px;height:18px;padding:0"
      data-act="scheme-remove-bucket" data-bucket="${esc(bucket)}">${icons.close}</button></span>`).join('');
}

function ruleBlockHTML(rule, index) {
  const flag = (value, label) => `<label class="checkbox">
    <input type="checkbox" data-rule="flags" value="${value}"
      ${(rule.flags || []).includes(value) ? 'checked' : ''}> ${label}</label>`;
  return `<div class="glass" style="padding:12px 14px;margin-bottom:10px" data-rule-index="${index}">
    <div style="display:flex;align-items:center;justify-content:space-between;gap:8px">
      <b style="font-size:12.5px">Правило ${index + 1}</b>
      ${index > 0 ? `<button type="button" class="btn btn-sm btn-ghost"
        data-act="scheme-remove-rule" data-index="${index}">${icons.close}</button>` : ''}
    </div>
    <div class="form-row" style="grid-template-columns:1fr 1fr;margin-top:6px">
      ${flag('delete', 'Удаления')}
      ${flag('delete-marker', 'Delete-маркеры')}
      ${flag('existing-objects', 'Существующие объекты')}
      ${flag('metadata-sync', 'Метаданные')}
    </div>
    <div class="form-row">
      <div class="field"><label>Префикс</label>
        <input class="input" data-rule="prefix" value="${esc(rule.prefix || '')}"
          placeholder="например, logs/"></div>
      <div class="field"><label>Теги</label>
        <input class="input" data-rule="tags" value="${esc(rule.tags || '')}"
          placeholder="key1=value1&key2=value2"></div>
    </div>
    <div class="form-row">
      <div class="field"><label>Приоритет</label>
        <input class="input" type="number" min="1" max="1000" data-rule="priority"
          value="${esc(rule.priority || '')}" placeholder="авто"></div>
      <div class="field"><label>Storage class</label>
        <select class="input" data-rule="storage_class">
          ${['', 'STANDARD', 'REDUCED_REDUNDANCY'].map((value) => `
            <option value="${value}" ${rule.storage_class === value ? 'selected' : ''}>
              ${value || 'по умолчанию'}</option>`).join('')}
        </select></div>
    </div>
    <div class="form-row">
      <div class="field"><label>Ограничение полосы</label>
        <input class="input" data-rule="bandwidth" value="${esc(rule.bandwidth || '')}"
          placeholder="например, 200MB">
        <span class="hint">минимум 100MBps (ограничение MinIO)</span></div>
      <div class="field"><label>&nbsp;</label>
        <label class="checkbox"><input type="checkbox" data-rule="sync"
          ${rule.sync ? 'checked' : ''}> Синхронная</label></div>
    </div>
  </div>`;
}

function renderRuleBlocks() {
  const box = $('#sc-rules');
  if (!box || !schemeModal) return;
  box.innerHTML = schemeModal.rules.map(ruleBlockHTML).join('');
  $$('[data-rule-index]', box).forEach((block) => {
    const tags = $('[data-rule="tags"]', block);
    const deleteMarker = $('input[data-rule="flags"][value="delete-marker"]', block);
    if (tags && deleteMarker) {
      deleteMarker.disabled = Boolean(tags.value.trim());
      if (deleteMarker.disabled) deleteMarker.checked = false;
    }
  });
}

function serializeRules() {
  const blocks = $$('#sc-rules [data-rule-index]');
  if (!blocks.length) return schemeModal ? schemeModal.rules : [];
  return blocks.map((block) => ({
    flags: $$('input[data-rule="flags"]:checked', block).map((input) => input.value),
    prefix: ($('[data-rule="prefix"]', block)?.value || '').trim(),
    tags: ($('[data-rule="tags"]', block)?.value || '').trim(),
    storage_class: ($('[data-rule="storage_class"]', block)?.value || '').trim(),
    bandwidth: ($('[data-rule="bandwidth"]', block)?.value || '').trim(),
    sync: Boolean($('[data-rule="sync"]', block)?.checked),
    priority: ($('[data-rule="priority"]', block)?.value || '').trim(),
  }));
}

function openRuleDetails(groupId, ruleRowId) {
  const scheme = state.schemes.find((item) => item.id === Number(groupId));
  const rule = scheme && (scheme.rules || []).find((item) => item.id === Number(ruleRowId));
  if (!scheme || !rule) {
    toast('Правило не найдено', 'bad');
    return;
  }
  const source = clusterById(scheme.source && scheme.source.id);
  const target = clusterById(scheme.target && scheme.target.id);
  const st = rule.status || {};
  const targetStatus = ruleTargetStatus(scheme, rule, source, target);
  const filter = [rule.prefix ? `prefix: ${rule.prefix}` : '',
    rule.tags ? `tags: ${rule.tags}` : ''].filter(Boolean).join(' · ') || '—';
  const opts = [...(rule.flags || []), rule.storage_class,
    rule.sync_mode ? 'sync' : ''].filter(Boolean).join(', ') || '—';
  const direction = rule.owner === 'a'
    ? `${scheme.source ? scheme.source.name : 'A'} → ${scheme.target ? scheme.target.name : '?'}`
    : `${scheme.target ? scheme.target.name : '?'} → ${scheme.source ? scheme.source.name : 'A'}`;
  const arn = st.arn || rule.arn || '';
  const sharedTarget = Boolean(arn) && (scheme.rules || []).filter((item) => (
    ((item.status && item.status.arn) || item.arn) === arn
  )).length > 1;
  const latency = Number(st.latency_ms) || 0;
  const latencyMax = Number(st.latency_max_ms) || 0;
  const ms = isEnglish() ? 'ms' : 'мс';
  const updated = st.updated_at || rule.updated_at || '';
  const rateHtml = (st.rate_bps || st.avg_rate_bps || st.peak_rate_bps) ? `
    <div><span>Скорость цели</span><b>${fmtRate(st.rate_bps || 0)} · ${isEnglish() ? 'avg' : 'сред.'} ${fmtRate(st.avg_rate_bps || 0)} · ${isEnglish() ? 'peak' : 'пик'} ${fmtRate(st.peak_rate_bps || 0)}</b></div>` : '';
  const body = `
    <div class="rule-detail-modal">
      <div class="rule-modal-head">
        <div>
          <b class="mono">${esc(rule.bucket)}${rule.remote_bucket && rule.remote_bucket !== rule.bucket
            ? ` → ${esc(rule.remote_bucket)}` : ''}</b>
          <div class="faint" style="font-size:11px">${esc(direction)} · ${isEnglish() ? 'priority' : 'приоритет'} ${rule.priority}</div>
        </div>
        <span class="rule-target-state"><span class="dot ${targetStatus.dot}"
          title="${esc(targetStatus.text)}" aria-label="${esc(targetStatus.text)}"></span>
          ${esc(targetStatus.text)}</span>
      </div>
      <div class="scheme-metrics">
        ${metricTile('Реплицировано', fmtNum.format(st.replicated_count || 0), fmtBytes(st.replicated_bytes || 0))}
        ${metricTile('Ошибки за час', fmtNum.format(st.failed_count || 0), fmtBytes(st.failed_bytes || 0), (st.failed_count || 0) > 0 ? 'bad' : 'good')}
        ${metricTile('Ошибки всего', fmtNum.format(st.failed_total_count || 0), fmtBytes(st.failed_bytes_total || 0), (st.failed_total_count || 0) > 0 ? 'bad' : 'good')}
        ${metricTile('Задержка', `${fmtNum.format(latency)} ${esc(ms)}`,
          `${isEnglish() ? 'max' : 'макс'} ${fmtNum.format(latencyMax)} ${esc(ms)}`)}
      </div>
      <div class="rule-detail-grid">
        <div><span>Правило</span><b class="mono">${esc(rule.rule_id || rule.id)}</b></div>
        <div><span>Направление</span><b>${esc(direction)}</b></div>
        <div><span>Приоритет</span><b>${rule.priority}</b></div>
        <div><span>Фильтр</span><b class="mono">${esc(filter)}</b></div>
        <div><span>Опции</span><b class="mono">${esc(opts)}</b></div>
        <div><span>Цель</span><b class="mono">${esc(st.endpoint || arn || '—')}</b></div>
        <div><span>Бакет назначения</span><b class="mono">${esc(st.target_bucket || rule.remote_bucket || rule.bucket)}</b></div>
        ${arn ? `<div><span>ARN</span><b class="mono">${esc(arn)}</b></div>` : ''}
        ${st.last_online ? `<div><span>Последний online</span><b>${fmtDate(st.last_online)}</b></div>` : ''}
        <div><span>Офлайн-проверок</span><b>${fmtNum.format(st.offline_count || 0)}</b></div>
        ${rateHtml}
        ${sharedTarget ? `<div><span>Статистика</span><b>${isEnglish() ? 'shared across target' : 'общие по цели'}</b></div>` : ''}
        ${updated ? `<div><span>Обновлено</span><b>${fmtDate(updated)}</b></div>` : ''}
        ${rule.last_error ? `<div><span>Ошибка</span><b>${esc(rule.last_error)}</b></div>` : ''}
      </div>
    </div>`;
  openModal({
    title: 'Детали правила',
    body,
    footer: '<button class="btn" data-act="close-modal">Закрыть</button>',
  });
}

function openRuleEdit(groupId, ruleRowId) {
  const group = state.schemes.find((s) => s.id === Number(groupId));
  const rule = group && (group.rules || []).find((r) => r.id === Number(ruleRowId));
  if (!group || !rule) {
    toast('Правило не найдено', 'bad');
    return;
  }
  const flag = (value, label) => `<label class="checkbox">
    <input type="checkbox" data-rule="flags" value="${value}"
      ${(rule.flags || []).includes(value) ? 'checked' : ''}> ${label}</label>`;
  openModal({
    title: `Изменить правило · ${rule.bucket}`,
    body: `<form data-form="rule-edit" data-group="${group.id}" data-rule="${rule.id}">
      <div class="faint mono" style="font-size:11.5px;margin-bottom:8px">
        ${esc(rule.bucket)} · ${rule.owner === 'a'
          ? `${esc(group.source ? group.source.name : 'A')} →`
          : `← ${esc(group.target ? group.target.name : 'B')}`}
        · ID ${esc(rule.rule_id || '—')}
      </div>
      <div class="form-row" style="grid-template-columns:1fr 1fr">
        ${flag('delete', 'Удаления')}
        ${flag('delete-marker', 'Delete-маркеры')}
        ${flag('existing-objects', 'Существующие объекты')}
        ${flag('metadata-sync', 'Метаданные')}
      </div>
      <div class="form-row">
        <div class="field"><label>Префикс</label>
          <input class="input" data-rule="prefix" value="${esc(rule.prefix || '')}"
            placeholder="например, logs/"></div>
        <div class="field"><label>Теги</label>
          <input class="input" data-rule="tags" value="${esc(rule.tags || '')}"
            placeholder="key1=value1&key2=value2"></div>
      </div>
      <div class="form-row">
        <div class="field"><label>Приоритет</label>
          <input class="input" type="number" min="1" max="1000" data-rule="priority"
            value="${rule.priority}"></div>
        <div class="field"><label>Storage class</label>
          <select class="input" data-rule="storage_class">
            ${['', 'STANDARD', 'REDUCED_REDUNDANCY'].map((value) => `
              <option value="${value}" ${rule.storage_class === value ? 'selected' : ''}>
                ${value || 'по умолчанию'}</option>`).join('')}
          </select></div>
      </div>
      <div class="form-row">
        <div class="field"><label>Ограничение полосы</label>
          <input class="input" data-rule="bandwidth" value="${esc(rule.bandwidth || '')}"
            placeholder="например, 200MB">
          <span class="hint">минимум 100MBps (ограничение MinIO)</span></div>
        <div class="field"><label>&nbsp;</label>
          <label class="checkbox"><input type="checkbox" data-rule="sync"
            ${rule.sync_mode ? 'checked' : ''}> Синхронная</label></div>
      </div>
      <label class="checkbox"><input type="checkbox" data-rule="enabled"
        ${rule.enabled ? 'checked' : ''}> Правило включено</label>
      <div class="error"></div>
    </form>`,
    footer: `<button class="btn" data-act="close-modal">Отмена</button>
      <button class="btn btn-primary" data-act="submit-form" data-form="rule-edit">Сохранить</button>`,
  });
  const form = $('form[data-form="rule-edit"]');
  const tags = form.querySelector('[data-rule="tags"]');
  const deleteMarker = form.querySelector('input[data-rule="flags"][value="delete-marker"]');
  if (tags && tags.value.trim() && deleteMarker) {
    deleteMarker.disabled = true;
    deleteMarker.checked = false;
  }
}

const schedulePrecheck = debounce(runPrecheck, 300);

async function runPrecheck() {
  const box = $('#scheme-precheck');
  if (!box || !schemeModal || schemeModal.type !== 'bucket') return;
  const sourceId = Number($('#sc-source')?.value);
  const targetId = Number($('#sc-target')?.value);
  const buckets = schemeModal.buckets;
  if (!sourceId || !targetId || !buckets.length) { box.innerHTML = ''; return; }
  if (sourceId === targetId) {
    box.innerHTML = '<div class="inline-alert bad">Источник и приёмник совпадают.</div>';
    return;
  }
  box.innerHTML = '<div class="inline-alert">Проверяю бакеты и версионирование…</div>';
  try {
    const res = await api('/api/schemes/precheck-batch', {
      method: 'POST',
      body: JSON.stringify({ source_id: sourceId, target_id: targetId, buckets }),
    });
    const item = (ok) => `<span class="ic">${ok ? icons.check : icons.cross}</span>`;
    const blocks = buckets.map((bucket) => {
      const check = res.buckets[bucket] || { source: {}, target: {}, messages: [] };
      const src = check.source || {};
      const tgt = check.target || {};
      const srcOk = src.exists && src.versioning === 'Enabled';
      const tgtOk = tgt.exists && tgt.versioning === 'Enabled';
      const en = isEnglish();
      const yes = en ? 'yes' : 'есть';
      const no = en ? 'no' : 'нет';
      const on = en ? 'on' : 'вкл';
      const off = en ? 'off' : 'выкл';
      const versioning = en ? 'versioning' : 'версионирование';
      return `<div class="check-item ${srcOk && tgtOk ? 'ok' : 'bad'}">
        ${item(srcOk && tgtOk)}
        <span><b class="mono">${esc(bucket)}</b> — ${en ? 'source' : 'источник'}: ${src.exists ? yes : no},
          ${versioning} ${src.versioning === 'Enabled' ? on : off};
          ${en ? 'target' : 'приёмник'}: ${tgt.exists ? yes : no},
          ${versioning} ${tgt.versioning === 'Enabled' ? on : off}</span>
      </div>
      ${!src.exists ? `<button type="button" class="btn btn-sm" data-act="precheck-create-bucket"
        data-cluster="${sourceId}" data-bucket="${esc(bucket)}">Создать на источнике</button>` : ''}
      ${!tgt.exists ? `<button type="button" class="btn btn-sm" data-act="precheck-create-bucket"
        data-cluster="${targetId}" data-bucket="${esc(bucket)}">Создать на приёмнике</button>` : ''}
      ${src.exists && src.versioning !== 'Enabled' ? `<button type="button" class="btn btn-sm"
        data-act="precheck-versioning" data-cluster="${sourceId}"
        data-bucket="${esc(bucket)}">Версионирование на источнике</button>` : ''}
      ${tgt.exists && tgt.versioning !== 'Enabled' ? `<button type="button" class="btn btn-sm"
        data-act="precheck-versioning" data-cluster="${targetId}"
        data-bucket="${esc(bucket)}">Версионирование на приёмнике</button>` : ''}`;
    });
    box.innerHTML = `<div class="checklist">${blocks.join('')}</div>`;
  } catch (e) {
    box.innerHTML = `<div class="inline-alert bad">${esc(e.message)}</div>`;
  }
}

async function precheckCreateBucket(btn) {
  const clusterId = Number(btn.dataset.cluster);
  const bucket = btn.dataset.bucket;
  btn.disabled = true;
  try {
    await api(`/api/clusters/${clusterId}/buckets`, { method: 'POST', body: JSON.stringify({ name: bucket }) });
    toast('Бакет создан');
    await refreshAll();
    await runPrecheck();
  } catch (e) {
    toast(e.message, 'bad');
    btn.disabled = false;
  }
}

async function precheckVersioning(btn) {
  const clusterId = Number(btn.dataset.cluster);
  const bucket = btn.dataset.bucket;
  btn.disabled = true;
  try {
    await api(`/api/clusters/${clusterId}/buckets/${encodeURIComponent(bucket)}/versioning`, {
      method: 'POST', body: JSON.stringify({ enabled: true }),
    });
    toast('Версионирование включено');
    await refreshAll();
    await runPrecheck();
  } catch (e) {
    toast(e.message, 'bad');
    btn.disabled = false;
  }
}

/* ------------------------------------------------------------------ settings / users / audit */

function openGlobalSettings() {
  const s = state.settings;
  openModal({
    title: 'Настройки',
    body: `<form data-form="settings">
      <div class="form-row">
        <div class="field"><label>Интервал опроса кластеров, сек</label>
          <input class="input" type="number" name="poll_interval_sec" min="5" max="3600" value="${s.poll_interval_sec || 20}"></div>
        <div class="field"><label>Обновление бакетов, сек</label>
          <input class="input" type="number" name="bucket_refresh_sec" min="10" max="86400" value="${s.bucket_refresh_sec || 60}"></div>
      </div>
      <div class="form-row">
        <div class="field"><label>История, дней</label>
          <input class="input" type="number" name="retention_days" min="1" max="3650" value="${s.retention_days || 30}"></div>
        <div class="field"><label>Порог свободного места, %</label>
          <input class="input" type="number" name="free_space_warn_pct" min="1" max="99" value="${s.free_space_warn_pct || 20}"></div>
      </div>
      <div class="form-row">
        <div class="field"><label>Очередь «стоит», минут</label>
          <input class="input" type="number" name="pending_warn_minutes" min="1" max="1440" value="${s.pending_warn_minutes || 15}"></div>
        <div class="field"></div>
      </div>
      <div class="error"></div>
    </form>`,
    footer: `<button class="btn" data-act="close-modal">Отмена</button>
      <button class="btn btn-primary" data-act="submit-form" data-form="settings">Сохранить</button>`,
  });
}

function roleOptions(current) {
  return ['viewer', 'operator', 'admin'].map((r) => `<option value="${r}" ${r === current ? 'selected' : ''}>${r}</option>`).join('');
}

async function openUsers() {
  try {
    const users = await api('/api/users');
    const rows = users.map((u) => `<tr>
      <td>${esc(u.username)}</td>
      <td><select class="input" data-act="user-role" data-id="${u.id}" data-name="${esc(u.username)}"
        style="padding:4px 8px">${roleOptions(u.role)}</select></td>
      <td>${u.must_change ? '<span class="pill warn">пароль по умолчанию</span>' : ''}</td>
      <td class="row-actions">
        <button class="btn btn-sm" data-act="user-password" data-id="${u.id}" data-name="${esc(u.username)}">Пароль</button>
        ${u.id !== state.me.id ? `<button class="btn btn-sm btn-danger" data-act="user-delete" data-id="${u.id}" data-name="${esc(u.username)}">Удалить</button>` : ''}
      </td></tr>`).join('');
    openModal({
      title: 'Пользователи',
      wide: true,
      body: `<div class="table-wrap"><table class="table">
        <thead><tr><th>Логин</th><th>Роль</th><th></th><th></th></tr></thead>
        <tbody>${rows}</tbody></table></div>
        <form data-form="user-add" style="margin-top:16px">
          <h3 style="margin-bottom:10px">Новый пользователь</h3>
          <div class="form-row">
            <div class="field"><label>Логин</label><input class="input" name="username" required></div>
            <div class="field"><label>Пароль</label><input class="input" type="password" name="password" required></div>
          </div>
          <div class="field"><label>Роль</label><select class="input" name="role">${roleOptions('viewer')}</select></div>
          <div class="error"></div>
          <button class="btn btn-primary" type="submit">Добавить</button>
        </form>`,
    });
  } catch (e) { toast(e.message, 'bad'); }
}

function openUserPassword(userId, name) {
  openModal({
    title: `Пароль: ${name}`,
    body: `<form data-form="user-password" data-id="${userId}">
      <div class="field"><label>Новый пароль</label>
        <input class="input" type="password" name="password" required minlength="4" autofocus></div>
      <div class="error"></div>
    </form>`,
    footer: `<button class="btn" data-act="close-modal">Отмена</button>
      <button class="btn btn-primary" data-act="submit-form" data-form="user-password">Сохранить</button>`,
  });
}

async function openAudit() {
  try {
    const data = await api('/api/audit?limit=200');
    const rows = (data.items || []).map((item) => `<tr>
      <td class="nowrap">${fmtDate(item.ts)}</td>
      <td>${esc(item.username)}</td>
      <td class="mono">${esc(item.action)}</td>
      <td>${esc(item.object_type)} ${esc(item.object_id)}</td>
      <td class="faint">${esc(item.details || '')}</td>
      <td class="nowrap">${esc(item.ip || '')}</td>
    </tr>`).join('');
    openModal({
      title: 'Журнал действий',
      wide: true,
      body: `<div class="table-wrap"><table class="table">
        <thead><tr><th>Время</th><th>Пользователь</th><th>Действие</th><th>Объект</th><th>Детали</th><th>IP</th></tr></thead>
        <tbody>${rows || '<tr><td colspan="6" class="faint">Пока пусто</td></tr>'}</tbody></table></div>`,
    });
  } catch (e) { toast(e.message, 'bad'); }
}

function openChangePassword() {
  openModal({
    title: 'Сменить пароль',
    body: `<form data-form="password">
      <div class="field"><label>Текущий пароль</label>
        <input class="input" type="password" name="old_password" required autocomplete="current-password"></div>
      <div class="field"><label>Новый пароль</label>
        <input class="input" type="password" name="new_password" required minlength="4" autocomplete="new-password"></div>
      <div class="error"></div>
    </form>`,
    footer: `<button class="btn" data-act="close-modal">Отмена</button>
      <button class="btn btn-primary" data-act="submit-form" data-form="password">Сохранить</button>`,
  });
}

/* ------------------------------------------------------------------ user menu / theme */

let popoverEl = null;

function closePopover() {
  if (popoverEl) { popoverEl.remove(); popoverEl = null; }
}

function openUserMenu(anchor) {
  closePopover();
  const me = state.me;
  const rect = anchor.getBoundingClientRect();
  popoverEl = document.createElement('div');
  popoverEl.className = 'popover';
  popoverEl.innerHTML = `
    <div class="userline">${esc(me.username)} · ${esc(me.role)}</div>
    <button class="item" data-act="change-password">${icons.key} Сменить пароль</button>
    <div class="sep"></div>
    <div class="submenu-wrap">
      <button class="item submenu-trigger" data-act="lang-menu">
        ${icons.globe}<span>Язык</span><span class="chev">›</span>
      </button>
      <div class="submenu" id="lang-submenu" hidden>
        <button class="item lang-item" data-act="set-lang" data-lang="ru">
          <span class="lang-check">${getLanguage() === 'ru' ? icons.check : ''}</span>
          <span>Русский</span>
        </button>
        <button class="item lang-item" data-act="set-lang" data-lang="en">
          <span class="lang-check">${getLanguage() === 'en' ? icons.check : ''}</span>
          <span>Английский</span>
        </button>
      </div>
    </div>
    <div class="submenu-wrap">
      <button class="item submenu-trigger" data-act="chart-menu">
        ${icons.chart}<span>Цвета графиков</span><span class="chev">›</span>
      </button>
      <div class="submenu" id="chart-submenu" hidden>
        <button class="item lang-item" data-act="set-chart-scheme" data-scheme="semantic">
          <span class="lang-check">${state.chartScheme === 'semantic' ? icons.check : ''}</span>
          <span>Семантические</span>
        </button>
        <button class="item lang-item" data-act="set-chart-scheme" data-scheme="calm">
          <span class="lang-check">${state.chartScheme === 'calm' ? icons.check : ''}</span>
          <span>Спокойные</span>
        </button>
      </div>
    </div>
    ${isAdmin() ? `
      <div class="sep"></div>
      <button class="item" data-act="open-settings">${icons.settings} Настройки</button>
      <button class="item" data-act="open-users">${icons.users} Пользователи</button>
      <button class="item" data-act="open-audit">${icons.list} Журнал действий</button>` : ''}
    <div class="sep"></div>
    <button class="item" data-act="logout">${icons.logout} Выйти</button>`;
  document.body.appendChild(popoverEl);
  localize(popoverEl);
  const top = rect.bottom + 8;
  const right = Math.max(8, window.innerWidth - rect.right);
  popoverEl.style.top = `${top}px`;
  popoverEl.style.right = `${right}px`;
}

function toggleTheme() {
  const current = document.documentElement.dataset.theme;
  const next = current === 'dark' ? 'light' : 'dark';
  document.documentElement.dataset.theme = next;
  try { localStorage.setItem('mss-theme', next); } catch (e) { /* ignore */ }
  if (state.me) render();
}

/* ------------------------------------------------------------------ discovery */

async function runDiscoveryScan(button) {
  const original = button ? button.innerHTML : '';
  if (button) {
    button.disabled = true;
    button.innerHTML = '<span class="spinner"></span> Проверяю…';
    localize(button);
  }
  try {
    const data = await api('/api/discovery/scan', { method: 'POST' });
    await refreshAll();
    refreshView(true);
    showDiscoveryReport(data);
  } catch (error) {
    toast(error.message, 'bad');
  } finally {
    if (button) {
      button.disabled = false;
      button.innerHTML = original;
    }
  }
}

function showDiscoveryReport(data) {
  const en = isEnglish();
  const clusters = data.clusters || [];
  const blocks = clusters.map((item) => {
    const report = item.report || {};
    const skipped = Array.isArray(report.skipped) ? report.skipped : [];
    const errors = Array.isArray(report.errors) ? report.errors : [];
    const site = report.site || {};
    const counts = en
      ? `Rules found: ${report.rules_found || 0} · imported ${report.imported || 0}`
        + ` · updated ${report.updated || 0} · buckets ${report.buckets || 0}`
      : `Найдено правил: ${report.rules_found || 0} · импортировано `
        + `${report.imported || 0} · обновлено ${report.updated || 0} · `
        + `бакетов ${report.buckets || 0}`;
    const siteLine = site.enabled
      ? `<div class="faint" style="font-size:12px">${en ? 'site replication: sites' : 'site replication: сайтов'} `
        + `${site.sites || 0}, ${en ? 'mapped' : 'сопоставлено'} ${site.mapped || 0}`
        + `${site.removed_groups && site.removed_groups.length
          ? (en ? `, extra groups removed ${site.removed_groups.length}`
            : `, удалено лишних групп ${site.removed_groups.length}`) : ''}</div>`
      : '';
    const skippedBlock = skipped.length
      ? `<details style="margin-top:6px"><summary class="faint"
          style="cursor:pointer;font-size:12px">Пропущено (${skipped.length})</summary>
          <div class="faint" style="font-size:11.5px;margin-top:4px">${skipped.slice(0, 30)
            .map((entry) => `• ${esc(entry.bucket ? entry.bucket + ': ' : '')}`
              + `${esc(entry.reason || '')}`
              + `${entry.rule_id ? ` (${esc(entry.rule_id)})` : ''}`).join('<br>')}</div>
        </details>` : '';
    const errorsBlock = errors.length
      ? `<div class="scheme-errors" style="margin-top:6px">${errors.slice(0, 20)
        .map((entry) => `<div class="error-line">${icons.warn}<span>${
          esc((entry.bucket ? entry.bucket + ': ' : '') + (entry.message || entry))
        }</span></div>`).join('')}</div>`
      : '<div class="inline-alert good" style="margin-top:8px">Ошибок нет</div>';
    const timestamp = item.updated_at ? ` · ${fmtDate(item.updated_at)}` : '';
    return `<div class="glass" style="padding:14px;margin-bottom:12px">
      <div style="display:flex;justify-content:space-between;gap:8px;align-items:center">
        <b>${esc(item.name)}</b>
        <span class="pill ${item.status === 'online' ? 'ok' : 'bad'}">${esc(item.status)}</span>
      </div>
      <div class="faint" style="font-size:12px;margin-top:2px">${counts}${timestamp}</div>
      ${siteLine}
      ${item.cluster_error
        ? `<div class="inline-alert bad" style="margin-top:6px">${esc(item.cluster_error)}</div>`
        : ''}
      ${skippedBlock}
      ${errorsBlock}
    </div>`;
  }).join('');
  openModal({
    title: 'Проверка синхронизаций',
    wide: true,
    body: blocks || '<p class="faint">Кластеров нет</p>',
  });
}

/* ------------------------------------------------------------------ actions */

async function schemeAction(id, action) {
  const scheme = state.schemes.find((s) => s.id === Number(id));
  if (!scheme) return;
  if (action === 'delete') {
    const ids = schemeClusterIds(scheme);
    const names = ids.map(clusterById).filter(Boolean).map((cluster) => cluster.name).join(', ');
    const text = scheme.type === 'site'
      ? `Site replication будет удалена со всех сайтов. Схема исчезнет из интерфейса, синхронизация остановится. `
        + `Кластеры останутся в интерфейсе${names ? `: ${names}` : ''}. Данные на кластерах останутся.`
      : `Правила репликации для бакетов (${(scheme.buckets || []).join(', ')}) будут удалены с кластеров. `
        + `Схема исчезнет из интерфейса, синхронизация остановится. `
        + `Кластеры останутся в интерфейсе${names ? `: ${names}` : ''}. Данные на кластерах останутся.`;
    const ok = await confirmDialog(
      scheme.type === 'site' ? 'Остановить site replication?' : 'Остановить синхронизацию?',
      text,
      'Остановить',
    );
    if (!ok) return;
  }
  if (action === 'resync') {
    const ok = await confirmDialog(
      'Запустить resync?',
      scheme.type === 'site'
        ? 'MinIO заново отправит данные на остальные сайты. Это может занять время и нагрузить сеть.'
        : 'MinIO заново отправит ранее реплицированные объекты на приёмник. Это может занять время нагрузить сеть.',
      'Запустить',
      false,
    );
    if (!ok) return;
  }
  try {
    if (action === 'delete') {
      await api(`/api/schemes/${scheme.id}`, { method: 'DELETE' });
      toast('Синхронизация остановлена', 'warn');
    } else {
      await api(`/api/schemes/${scheme.id}/action`, {
        method: 'POST', body: JSON.stringify({ action }),
      });
      toast(action === 'resync' ? 'Resync запущен' : 'Готово');
    }
    await refreshAll();
    refreshView(true);
  } catch (e) { toast(e.message, 'bad'); }
}

async function removeSchemeFromUi(id) {
  const scheme = state.schemes.find((s) => s.id === Number(id));
  if (!scheme || !isAdmin()) return;
  try {
    const impact = await api(`/api/schemes/${id}/ui-impact`);
    const clusters = impact.clusters || [];
    const recommended = new Set(impact.recommended_cluster_ids || []);
    const removeClusters = clusters.filter((item) => recommended.has(item.id));
    const stayClusters = clusters.filter((item) => !recommended.has(item.id));
    if (!removeClusters.length) {
      toast('Нет кластеров для удаления из интерфейса', 'bad');
      return;
    }
    const otherIds = impact.other_scheme_ids || [];
    const otherTitles = otherIds.map((otherId) => {
      const other = state.schemes.find((item) => item.id === otherId);
      return other ? schemeTitle(other) : `Схема #${otherId}`;
    });
    const names = removeClusters.map((item) => item.name).join(', ') || '—';
    const stayNames = stayClusters.map((item) => item.name).join(', ');
    const otherHtml = otherTitles.slice(0, 8).map((title) => `• ${esc(title)}`).join('<br>')
      + (otherTitles.length > 8 ? `<br>• и ещё ${otherTitles.length - 8}` : '');
    let html = `<p class="muted">Настройки на MinIO не изменятся. Синхронизация продолжит работать.</p>
      <p>Из интерфейса ${removeClusters.length > 1 ? 'будут удалены кластеры' : 'будет удалён кластер'}:
        <b>${esc(names)}</b>.</p>`;
    if (stayNames) {
      html += `<p class="faint">Останутся в интерфейсе: ${esc(stayNames)}.</p>`;
    }
    html += otherIds.length
      ? `<div class="inline-alert bad"><div><b>Будут затронуты другие схемы:</b><br>${otherHtml}</div></div>`
      : '<p class="faint">Другие схемы не затрагиваются.</p>';
    html += '<p class="faint">Схема исчезнет из UI. Вернуть её можно, добавив кластеры заново.</p>';
    const ok = await confirmHtmlDialog(
      'Удалить синхронизацию из интерфейса?', html, 'Удалить из UI',
    );
    if (!ok) return;
    const result = await api(`/api/schemes/${id}/remove-ui`, {
      method: 'POST',
      body: JSON.stringify({
        cluster_ids: [...recommended],
        force: otherIds.length > 0,
      }),
    });
    toast(result.removed_clusters && result.removed_clusters.length
      ? `Из интерфейса удалены: ${result.removed_clusters.join(', ')}`
      : 'Схема убрана из интерфейса', 'warn');
    await refreshAll();
    if (state.route.name === 'cluster' && !clusterById(state.route.id)) {
      navigate('#/sync');
      return;
    }
    refreshView(true);
  } catch (e) {
    toast(e.message, 'bad');
  }
}

async function setSiteIlmExpiry(id, enabled) {
  const scheme = state.schemes.find((s) => s.id === Number(id));
  if (!scheme) return;
  const ok = await confirmDialog(
    enabled ? 'Включить ILM expiry?' : 'Выключить ILM expiry?',
    enabled
      ? 'Правила lifecycle будут применяться согласованно на всех сайтах. Удаление объектов по сроку будет распространяться на все сайты.'
      : 'Репликация ILM expiry будет отключена. Сайты перестанут согласованно применять удаление по lifecycle.',
    'Применить',
    false,
  );
  if (!ok) return;
  try {
    await api(`/api/schemes/${id}/ilm-expiry`, {
      method: 'POST',
      body: JSON.stringify({ enabled }),
    });
    toast(enabled ? 'ILM expiry включено' : 'ILM expiry выключено', enabled ? 'ok' : 'warn');
    await refreshAll();
    refreshView(true);
  } catch (e) {
    toast(e.message, 'bad');
  }
}

async function runSchemeDiagnose(btn) {
  const id = Number(btn.dataset.id);
  const old = btn.innerHTML;
  btn.disabled = true;
  btn.innerHTML = `${icons.sync} Проверяю…`;
  localize(btn);
  try {
    const result = await api(`/api/schemes/${id}/diagnose`, { method: 'POST' });
    const index = state.schemes.findIndex((s) => s.id === id);
    if (index >= 0) state.schemes[index] = result.scheme;
    refreshView(true);
    const card = document.querySelector(`[data-scheme="${id}"]`);
    const details = card && card.querySelector('details.diag-block');
    if (details) details.open = true;
    toast('Свежая диагностика получена');
  } catch (e) {
    toast(e.message, 'bad');
  } finally {
    if (btn.isConnected) {
      btn.disabled = false;
      btn.innerHTML = old;
    }
  }
}

async function submitFormById(formId) {
  const form = $(`form[data-form="${formId}"]`);
  if (form) await handleForm(form);
}

async function handleForm(form) {
  const kind = form.dataset.form;
  const fd = new FormData(form);
  const val = (k) => (fd.get(k) || '').toString().trim();
  const btn = form.closest('.modal') ? $('.modal-actions .btn-primary') : null;
  const originalBtn = btn ? btn.innerHTML : '';
  if (btn) btn.disabled = true;
  if (btn && kind === 'bucket-create') {
    btn.innerHTML = '<span class="spinner"></span> Создаю и обновляю…';
    localize(btn);
  }
  try {
    if (kind === 'login') {
      const res = await api('/api/login', {
        method: 'POST',
        body: JSON.stringify({ username: val('username'), password: (fd.get('password') || '').toString() }),
      });
      state.me = res.user;
      await refreshAll();
      render();
      return;
    }

    if (kind === 'cluster-add') {
      const body = readAddCluster(form);
      const created = await api('/api/clusters', { method: 'POST', body: JSON.stringify(body) });
      closeModal();
      toast('Кластер добавлен');
      await refreshAll();
      location.hash = `#/cluster/${created.id}`;
      render();
      return;
    }

    if (kind === 'cluster-edit') {
      const id = Number(form.dataset.id);
      const body = {
        name: val('name'),
        endpoint: val('endpoint'),
        insecure: fd.get('insecure') === 'on',
        region: val('region'),
      };
      if (val('access_key')) body.access_key = val('access_key');
      if (val('secret_key')) body.secret_key = val('secret_key');
      await api(`/api/clusters/${id}`, { method: 'PATCH', body: JSON.stringify(body) });
      closeModal();
      toast('Настройки сохранены');
      await refreshAll();
      refreshView(true);
      return;
    }

    if (kind === 'scheme-add') {
      if (!schemeModal) throw new Error('Форма устарела — откройте её заново');
      if (schemeModal.type === 'site') {
        const clusterIds = $$('input[name="site-cluster"]:checked')
          .map((input) => Number(input.value));
        if (clusterIds.length < 2) {
          setFormError(form, 'Выберите минимум два сайта');
          return;
        }
        await api('/api/schemes', {
          method: 'POST',
          body: JSON.stringify({
            type: 'site',
            cluster_ids: clusterIds,
            replicate_ilm_expiry: fd.get('replicate_ilm_expiry') === 'on',
          }),
        });
      } else {
        const buckets = schemeModal.buckets;
        if (!buckets.length) {
          setFormError(form, 'Добавьте хотя бы один бакет');
          return;
        }
        const rules = serializeRules().map((rule) => ({
          flags: rule.flags,
          prefix: rule.prefix,
          tags: rule.tags,
          storage_class: rule.storage_class,
          bandwidth: rule.bandwidth,
          sync: rule.sync,
          priority: rule.priority ? Number(rule.priority) : null,
        }));
        await api('/api/schemes', {
          method: 'POST',
          body: JSON.stringify({
            type: 'bucket',
            source_id: Number(val('source_id')),
            target_id: Number(val('target_id')),
            buckets,
            direction: fd.get('direction') || 'one_way',
            target_bucket: val('target_bucket'),
            rules,
          }),
        });
      }
      schemeModal = null;
      closeModal();
      toast('Схема создана');
      await refreshAll();
      navigate('#/sync');
      return;
    }

    if (kind === 'rule-edit') {
      const groupId = Number(form.dataset.group);
      const ruleRowId = Number(form.dataset.rule);
      const body = {
        flags: $$('input[data-rule="flags"]:checked', form).map((input) => input.value),
        prefix: ($('[data-rule="prefix"]', form)?.value || '').trim(),
        tags: ($('[data-rule="tags"]', form)?.value || '').trim(),
        storage_class: ($('[data-rule="storage_class"]', form)?.value || '').trim(),
        bandwidth: ($('[data-rule="bandwidth"]', form)?.value || '').trim(),
        sync: Boolean($('[data-rule="sync"]', form)?.checked),
        priority: Number($('[data-rule="priority"]', form)?.value || 1),
        enabled: Boolean($('[data-rule="enabled"]', form)?.checked),
      };
      await api(`/api/schemes/${groupId}/rules/${ruleRowId}`, {
        method: 'PATCH',
        body: JSON.stringify(body),
      });
      closeModal();
      toast('Правило обновлено');
      await refreshAll();
      refreshView(true);
      return;
    }

    if (kind === 'bucket-create') {
      const id = Number(form.dataset.cluster);
      const result = await api(`/api/clusters/${id}/buckets`, {
        method: 'POST', body: JSON.stringify({ name: val('name') }),
      });
      closeModal();
      toast(result && result.refreshed
        ? 'Бакет создан, список обновлён'
        : 'Бакет создан, но список не обновился', result && result.refreshed ? 'ok' : 'warn');
      await refreshAll();
      refreshView(true);
      return;
    }

    if (kind === 'bucket-folder') {
      const clusterId = Number(form.dataset.cluster);
      const bucket = form.dataset.bucket;
      const prefix = form.dataset.prefix || '';
      const submitBtn = form.querySelector('button[type="submit"]');
      const oldHtml = submitBtn ? submitBtn.innerHTML : '';
      if (submitBtn) {
        submitBtn.disabled = true;
        submitBtn.innerHTML = '<span class="spinner"></span>';
      }
      try {
        await api(
          `/api/clusters/${clusterId}/buckets/${encodeURIComponent(bucket)}/folders`,
          {
            method: 'POST',
            body: JSON.stringify({ prefix, name: val('name') }),
          },
        );
        toast('Папка создана');
        await refreshAll();
        await loadBucketBrowser(clusterId, bucket, prefix);
      } finally {
        if (submitBtn && submitBtn.isConnected) {
          submitBtn.disabled = false;
          submitBtn.innerHTML = oldHtml;
        }
      }
      return;
    }

    if (kind === 'lifecycle-add') {
      const clusterId = Number(form.dataset.cluster);
      const bucket = form.dataset.bucket;
      const numberOrNull = (key) => {
        const value = val(key);
        return value ? Number(value) : null;
      };
      const body = {
        prefix: val('prefix'),
        tags: val('tags'),
        expire_days: numberOrNull('expire_days'),
        noncurrent_expire_days: numberOrNull('noncurrent_expire_days'),
        expire_delete_marker: fd.get('expire_delete_marker') === 'on',
        expire_all_versions: fd.get('expire_all_versions') === 'on',
      };
      await api(
        `/api/clusters/${clusterId}/buckets/${encodeURIComponent(bucket)}/lifecycle`,
        { method: 'POST', body: JSON.stringify(body) },
      );
      toast('Lifecycle-правило добавлено');
      await reloadLifecycle(clusterId, bucket);
      await refreshAll();
      return;
    }

    if (kind === 'settings') {
      const body = {};
      for (const key of ['poll_interval_sec', 'bucket_refresh_sec', 'retention_days',
        'free_space_warn_pct', 'pending_warn_minutes']) {
        if (val(key)) body[key] = Number(val(key));
      }
      state.settings = await api('/api/settings', { method: 'PUT', body: JSON.stringify(body) });
      closeModal();
      toast('Настройки сохранены');
      await refreshAll();
      refreshView(true);
      return;
    }

    if (kind === 'user-add') {
      await api('/api/users', {
        method: 'POST',
        body: JSON.stringify({ username: val('username'), password: (fd.get('password') || '').toString(), role: val('role') }),
      });
      toast('Пользователь добавлен');
      await openUsers();
      return;
    }

    if (kind === 'user-password') {
      const id = Number(form.dataset.id);
      await api(`/api/users/${id}`, {
        method: 'PATCH', body: JSON.stringify({ password: (fd.get('password') || '').toString() }),
      });
      closeModal();
      toast('Пароль изменён');
      return;
    }

    if (kind === 'password') {
      await api('/api/me/password', {
        method: 'POST',
        body: JSON.stringify({
          old_password: (fd.get('old_password') || '').toString(),
          new_password: (fd.get('new_password') || '').toString(),
        }),
      });
      closeModal();
      toast('Пароль изменён');
      const me = await api('/api/me');
      state.me = me.user;
      render();
      return;
    }
  } catch (e) {
    setFormError(form, e.message);
    if (kind === 'login') {
      const el = $('#login-error');
      if (el) {
        el.textContent = e.message;
        localize(el);
      }
    }
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.innerHTML = originalBtn;
    }
  }
}

/* ------------------------------------------------------------------ events */

let lastUiErrorAt = 0;

function reportUiError(message) {
  if (window.__integrityLocked) return;
  const now = Date.now();
  if (now - lastUiErrorAt < 2000) return;
  lastUiErrorAt = now;
  toast(`Ошибка интерфейса: ${String(message || 'unknown').slice(0, 180)}`, 'bad');
}

window.addEventListener('error', (event) => {
  reportUiError(event.message);
});
window.addEventListener('unhandledrejection', (event) => {
  const reason = event.reason;
  reportUiError(reason && (reason.message || reason));
});

document.addEventListener('submit', async (e) => {
  const form = e.target.closest('form[data-form]');
  if (!form) return;
  e.preventDefault();
  await handleForm(form);
});

document.addEventListener('click', async (e) => {
  if (!e.target.closest('.popover') && !e.target.closest('[data-act="user-menu"]')) closePopover();
  if (!e.target.closest('.action-menu')) {
    $$('.action-menu[open]').forEach((el) => { el.open = false; });
  }

  if (e.target.classList.contains('modal-backdrop')) { closeModal(); return; }

  const nav = e.target.closest('[data-nav]');
  if (nav) {
    e.preventDefault();
    if (nav.dataset.nav === 'sync') navigate('#/sync');
    else if (nav.dataset.nav === 'batch') navigate('#/batch');
    else navigate(`#/cluster/${nav.dataset.id}`);
    return;
  }

  const el = e.target.closest('[data-act]');
  if (!el) return;
  const act = el.dataset.act;
  const id = Number(el.dataset.id || 0);

  try {
    switch (act) {
      case 'close-modal': closeModal(); break;
      case 'theme': toggleTheme(); break;
      case 'lang-menu': {
        const other = $('#chart-submenu');
        if (other) other.hidden = true;
        const submenu = $('#lang-submenu');
        if (submenu) {
          submenu.hidden = !submenu.hidden;
          if (!submenu.hidden) localize(submenu);
        }
        break;
      }
      case 'chart-menu': {
        const other = $('#lang-submenu');
        if (other) other.hidden = true;
        const submenu = $('#chart-submenu');
        if (submenu) {
          submenu.hidden = !submenu.hidden;
          if (!submenu.hidden) localize(submenu);
        }
        break;
      }
      case 'set-chart-scheme': {
        state.chartScheme = el.dataset.scheme === 'calm' ? 'calm' : 'semantic';
        try {
          localStorage.setItem('mss-chart-scheme', state.chartScheme);
        } catch (e) { /* ignore */ }
        closePopover();
        refreshView(true);
        break;
      }
      case 'set-lang':
        setLanguage(el.dataset.lang);
        refreshFormatters();
        closePopover();
        render();
        break;
      case 'user-menu': openUserMenu(el); break;
      case 'logout':
        await api('/api/logout', { method: 'POST' });
        state.me = null;
        location.hash = '#/sync';
        renderLogin();
        break;
      case 'add-cluster': openAddCluster(); break;
      case 'probe-cluster': await probeCluster(el); break;
      case 'add-scheme': openAddScheme(
        Number(el.dataset.source || el.dataset.cluster) || null,
        Number(el.dataset.target) || null,
      ); break;
      case 'scheme-add-bucket': addSchemeBucket(); break;
      case 'scheme-remove-bucket':
        if (schemeModal) {
          schemeModal.buckets = schemeModal.buckets.filter((bucket) => bucket !== el.dataset.bucket);
          renderBucketChips();
          schedulePrecheck();
        }
        break;
      case 'scheme-add-rule':
        if (schemeModal) {
          schemeModal.rules = serializeRules();
          schemeModal.rules.push(defaultRule());
          renderRuleBlocks();
        }
        break;
      case 'scheme-remove-rule':
        if (schemeModal) {
          const index = Number(el.dataset.index);
          schemeModal.rules = serializeRules();
          schemeModal.rules.splice(index, 1);
          if (!schemeModal.rules.length) schemeModal.rules.push(defaultRule());
          renderRuleBlocks();
        }
        break;
      case 'cluster-refresh': await clusterRefresh(id); break;
      case 'cluster-load-refresh': await refreshClusterLoad(id); break;
      case 'cluster-settings': openClusterSettings(id); break;
      case 'scanner-refresh': await refreshScannerStatus(id); break;
      case 'heal-refresh': await refreshClusterHeal(id); break;
      case 'heal-start': openHealModal(id); break;
      case 'heal-start-confirm': await startClusterHeal(id); break;
      case 'bucket-usage-refresh':
        await refreshBucketUsage(Number(el.dataset.cluster), el.dataset.bucket);
        break;
      case 'scanner-speed': await changeScannerSpeed(id); break;
      case 'replication-workers': await changeReplicationWorkers(id); break;
      case 'bucket-create': openBucketCreate(id); break;
      case 'bucket-browse':
        await openBucketBrowser(Number(el.dataset.cluster), el.dataset.bucket);
        break;
      case 'bucket-browse-folder':
      case 'bucket-browse-crumb':
        await loadBucketBrowser(Number(el.dataset.cluster), el.dataset.bucket, el.dataset.prefix || '');
        break;
      case 'bucket-browse-refresh':
        if (bucketBrowser) {
          await loadBucketBrowser(bucketBrowser.clusterId, bucketBrowser.bucket, bucketBrowser.prefix);
        }
        break;
      case 'bucket-browse-new-folder': {
        const wrap = $('#bucket-new-folder');
        if (wrap) {
          wrap.hidden = false;
          const input = wrap.querySelector('input[name="name"]');
          if (input) input.focus();
        }
        break;
      }
      case 'bucket-folder-cancel': {
        const wrap = $('#bucket-new-folder');
        if (wrap) {
          wrap.hidden = true;
          const form = wrap.querySelector('form');
          if (form) form.reset();
          const error = wrap.querySelector('.error');
          if (error) error.textContent = '';
        }
        break;
      }
      case 'bucket-browse-upload': {
        const input = $('#bucket-upload-input');
        if (input) input.click();
        break;
      }
      case 'bucket-sort': {
        const key = el.dataset.key || 'name';
        if (bucketBrowserSort.key === key) {
          bucketBrowserSort.dir = bucketBrowserSort.dir === 'asc' ? 'desc' : 'asc';
        } else {
          bucketBrowserSort.key = key;
          bucketBrowserSort.dir = 'asc';
        }
        if (bucketBrowser && bucketBrowser.data) {
          const body = $('#modal-root .modal-body');
          if (body) {
            body.innerHTML = bucketBrowserHTML(bucketBrowser.data);
            localize(body);
            updateBucketItemDeleteButton();
          }
        }
        break;
      }
      case 'bucket-item-delete':
        await deleteBucketItems([el.dataset.path], el);
        break;
      case 'bucket-items-delete-selected': {
        const selected = $$('.bucket-item-select:checked').map((cb) => cb.dataset.path);
        await deleteBucketItems(selected, el);
        break;
      }
      case 'bucket-delete':
        await deleteBuckets(Number(el.dataset.cluster), [el.dataset.bucket], el);
        break;
      case 'buckets-delete-selected': {
        const clusterId = Number(el.dataset.cluster);
        const selected = $$('.bucket-select:checked').map((cb) => cb.dataset.bucket);
        await deleteBuckets(clusterId, selected, el);
        break;
      }
      case 'bucket-versioning': await enableVersioning(Number(el.dataset.cluster), el.dataset.bucket, el); break;
      case 'bucket-lifecycle': await openLifecycle(Number(el.dataset.cluster), el.dataset.bucket); break;
      case 'lifecycle-delete': {
        const clusterId = Number(el.dataset.cluster);
        const bucket = el.dataset.bucket;
        const ruleId = el.dataset.rule;
        const ok = await confirmDialog(
          'Удалить lifecycle-правило?',
          `Правило ${ruleId} будет удалено с бакета ${bucket}.`,
          'Удалить',
        );
        if (!ok) return;
        try {
          await api(
            `/api/clusters/${clusterId}/buckets/${encodeURIComponent(bucket)}`
              + `/lifecycle/${encodeURIComponent(ruleId)}`,
            { method: 'DELETE' },
          );
          toast('Lifecycle-правило удалено', 'warn');
          await reloadLifecycle(clusterId, bucket);
        } catch (e) {
          toast(e.message, 'bad');
        }
        break;
      }
      case 'set-ilm-expiry': await setSiteIlmExpiry(id, el.dataset.enabled === '1'); break;
      case 'scheme-enable': await schemeAction(id, 'enable'); break;
      case 'scheme-disable': await schemeAction(id, 'disable'); break;
      case 'scheme-resync': await schemeAction(id, 'resync'); break;
      case 'scheme-batch': openBatchModal(id); break;
      case 'batch-new': openGlobalBatchModal(); break;
      case 'batch-global-start': await startGlobalBatchJob(); break;
      case 'batch-global-refresh': await loadBatchJobs(true, true); break;
      case 'batch-dismiss':
        await dismissBatchJob(el.dataset.job, Number(el.dataset.cluster));
        break;
      case 'batch-select':
        await selectBatchJob(el.dataset.job, Number(el.dataset.cluster));
        break;
      case 'batch-start': await startBatchJob(id); break;
      case 'batch-refresh': await loadBatchJobs(); break;
      case 'batch-status':
        await loadBatchDetail(id, el.dataset.job, Number(el.dataset.cluster));
        break;
      case 'batch-cancel':
        await cancelBatchJob(id, el.dataset.job, Number(el.dataset.cluster),
          el.dataset.mode || 'scheme');
        break;
      case 'scheme-delete': await schemeAction(id, 'delete'); break;
      case 'scheme-stop': await schemeAction(id, 'delete'); break;
      case 'scheme-remove-ui': await removeSchemeFromUi(id); break;
      case 'scheme-refresh': await schemeAction(id, 'refresh'); break;
      case 'scheme-diagnose': await runSchemeDiagnose(el); break;
      case 'discovery-scan': await runDiscoveryScan(el); break;
      case 'reload-page': location.reload(); break;
      case 'rule-details':
        openRuleDetails(Number(el.dataset.group), Number(el.dataset.rule));
        break;
      case 'rule-edit':
        openRuleEdit(Number(el.dataset.group), Number(el.dataset.rule));
        break;
      case 'rule-delete': {
        const group = state.schemes.find((s) => s.id === Number(el.dataset.group));
        const rule = group && (group.rules || []).find((r) => r.id === Number(el.dataset.rule));
        const ok = await confirmDialog(
          'Удалить правило?',
          `Правило для бакета ${rule ? rule.bucket : ''} будет удалено из MinIO. Данные останутся на месте.`,
          'Удалить правило',
        );
        if (!ok) return;
        const result = await api(
          `/api/schemes/${el.dataset.group}/rules/${el.dataset.rule}`,
          { method: 'DELETE' },
        );
        toast(result.group_removed ? 'Схема удалена' : 'Правило удалено', 'warn');
        await refreshAll();
        refreshView(true);
        break;
      }
      case 'range':
        state.range = el.dataset.range;
        state.histories = {};
        state.clusterHistory = {};
        await refreshAll();
        refreshView(true);
        break;
      case 'confirm-yes': {
        const resolve = state.confirmResolve;
        state.confirmResolve = null;
        $('#modal-root').innerHTML = '';
        if (resolve) resolve(true);
        break;
      }
      case 'confirm-no': closeModal(); break;
      case 'cluster-delete': {
        const c = clusterById(id);
        const ok = await confirmDialog(
          'Удалить кластер из интерфейса?',
          `Кластер «${c ? c.name : id}» и связанные схемы исчезнут из приложения. `
            + 'Синхронизация на MinIO продолжится. Если кластер используется в других схемах, '
            + 'те тоже пропадут из UI, но продолжат работать. Повторное добавление кластера '
            + 'вернёт схемы, у которых снова будут подключены все участники.',
          'Удалить из UI',
        );
        if (!ok) return;
        await api(`/api/clusters/${id}`, { method: 'DELETE' });
        toast('Кластер удалён', 'warn');
        closeModal();
        await refreshAll();
        navigate('#/sync');
        render();
        break;
      }
      case 'precheck-create-bucket': await precheckCreateBucket(el); break;
      case 'precheck-versioning': await precheckVersioning(el); break;
      case 'change-password': openChangePassword(); break;
      case 'open-settings': openGlobalSettings(); break;
      case 'open-users': await openUsers(); break;
      case 'open-audit': await openAudit(); break;
      case 'submit-form': await submitFormById(el.dataset.form); break;
      case 'user-password': openUserPassword(id, el.dataset.name); break;
      case 'user-delete': {
        const name = el.dataset.name;
        const ok = await confirmDialog('Удалить пользователя?', `Пользователь «${name}» будет удалён.`, 'Удалить');
        if (!ok) return;
        await api(`/api/users/${id}`, { method: 'DELETE' });
        toast('Пользователь удалён', 'warn');
        await openUsers();
        break;
      }
      default: break;
    }
  } catch (err) {
    toast(err.message || 'Ошибка', 'bad');
  }
});

document.addEventListener('keydown', (e) => {
  if (e.key !== 'Escape') return;
  if ($('.modal-backdrop')) closeModal();
  else closePopover();
});

document.addEventListener('input', (e) => {
  if (!e.target.matches('[data-rule="tags"]')) return;
  const block = e.target.closest('[data-rule-index]') || e.target.closest('form');
  const deleteMarker = block
    ? block.querySelector('input[data-rule="flags"][value="delete-marker"]') : null;
  if (deleteMarker) {
    deleteMarker.disabled = Boolean(e.target.value.trim());
    if (deleteMarker.disabled) deleteMarker.checked = false;
  }
});

document.addEventListener('change', async (e) => {
  if (e.target.id === 'bucket-upload-input') {
    const files = Array.from(e.target.files || []);
    e.target.value = '';
    if (files.length) await uploadBucketFiles(files);
    return;
  }
  if (e.target.id === 'bucket-items-select-all') {
    const checked = e.target.checked;
    $$('.bucket-item-select').forEach((cb) => { cb.checked = checked; });
    updateBucketItemDeleteButton();
    return;
  }
  if (e.target.classList && e.target.classList.contains('bucket-item-select')) {
    updateBucketItemDeleteButton();
    return;
  }
  if (e.target.id === 'buckets-select-all') {
    const checked = e.target.checked;
    $$('.bucket-select').forEach((cb) => { cb.checked = checked; });
    updateBucketDeleteButton();
    return;
  }
  if (e.target.classList && e.target.classList.contains('bucket-select')) {
    updateBucketDeleteButton();
    return;
  }
  const browseSelect = e.target.closest('[data-act="bucket-browse-select"]');
  if (browseSelect) {
    await openBucketBrowser(Number(browseSelect.dataset.cluster), browseSelect.value);
    return;
  }
  const roleSelect = e.target.closest('[data-act="user-role"]');
  if (roleSelect) {
    try {
      await api(`/api/users/${roleSelect.dataset.id}`, {
        method: 'PATCH', body: JSON.stringify({ role: roleSelect.value }),
      });
      toast('Роль обновлена');
    } catch (err) {
      toast(err.message, 'bad');
      await openUsers();
    }
  }
});

async function clusterRefresh(id) {
  try {
    await api(`/api/clusters/${id}/test`, { method: 'POST' });
    toast('Кластер доступен');
  } catch (e) {
    toast(e.message, 'bad');
  }
  await refreshAll();
  refreshView(true);
}

async function refreshClusterLoad(clusterId) {
  const cluster = clusterById(clusterId);
  try {
    const result = await api(`/api/clusters/${clusterId}/load/refresh`, { method: 'POST' });
    if (cluster && cluster.snapshot) cluster.snapshot.load = result.load;
    toast('Нагрузка обновлена');
    refreshView(true);
  } catch (e) {
    toast(e.message, 'bad');
  }
}

async function changeReplicationWorkers(clusterId) {
  const cluster = clusterById(clusterId);
  const input = document.getElementById(`replication-workers-${clusterId}`);
  const lrgInput = document.getElementById(`replication-lrg-workers-${clusterId}`);
  if (!cluster || !input) return;
  const value = Number(input.value);
  if (!Number.isInteger(value) || value < 1 || value > 500) {
    toast('Введите целое число от 1 до 500', 'bad');
    return;
  }
  const lrgValue = lrgInput ? Number(lrgInput.value) : undefined;
  if (lrgInput && (!Number.isInteger(lrgValue) || lrgValue < 1 || lrgValue > 10)) {
    toast('Введите целое число от 1 до 10', 'bad');
    return;
  }
  const ok = await confirmDialog(
    'Изменить воркеры репликации?',
    `Кластер ${cluster.name}: replication_max_workers=${value}`
      + (lrgInput ? `, replication_max_lrg_workers=${lrgValue}` : '') + '. '
      + 'Параметры действуют на весь кластер MinIO и определяют число параллельных воркеров репликации bucket replication '
      + 'для обычных объектов и для крупных объектов от 128 МиБ (1–10 на ноду). '
      + 'Уменьшение снижает нагрузку на приёмник, но замедляет переливание; увеличение повышает нагрузку.',
    'Применить',
    false,
  );
  if (!ok) return;
  try {
    const payload = { max_workers: value };
    if (lrgInput) payload.max_lrg_workers = lrgValue;
    const result = await api(`/api/clusters/${clusterId}/replication-workers`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
    if (cluster.snapshot) {
      cluster.snapshot.replication = {
        ...(cluster.snapshot.replication || {}),
        max_workers: result.max_workers,
        max_lrg_workers: result.max_lrg_workers,
        updated_at: new Date().toISOString(),
        error: '',
      };
    }
    toast(`replication_max_workers: ${result.max_workers}`
      + (result.max_lrg_workers !== undefined ? `, replication_max_lrg_workers: ${result.max_lrg_workers}` : ''));
    refreshView(true);
  } catch (e) {
    toast(e.message, 'bad');
  }
}

async function refreshScannerStatus(clusterId) {
  const cluster = clusterById(clusterId);
  try {
    const result = await api(`/api/clusters/${clusterId}/scanner/refresh`, {
      method: 'POST',
    });
    if (cluster && cluster.snapshot) {
      cluster.snapshot.scanner = result.scanner;
    }
    toast('Статус сканера обновлён');
    refreshView(true);
  } catch (e) {
    toast(e.message, 'bad');
  }
}

async function refreshBucketUsage(clusterId, bucket) {
  const cluster = clusterById(clusterId);
  const ok = await confirmDialog(
    'Пересчитать usage бакета?',
    `Бакет ${bucket}. Для небольших бакетов выполняется mc du (обход объектов, нагрузка на кластер), `
      + 'для больших — чтение usage-кэша сканера.',
    'Обновить',
    false,
  );
  if (!ok) return;
  try {
    const result = await api(
      `/api/clusters/${clusterId}/buckets/${encodeURIComponent(bucket)}/usage/refresh`,
      { method: 'POST' },
    );
    if (cluster && Array.isArray(cluster.buckets)) {
      const index = cluster.buckets.findIndex((item) => item.name === bucket);
      if (index >= 0) {
        cluster.buckets[index] = { ...cluster.buckets[index], ...result.bucket };
      }
    }
    toast(`Usage бакета ${bucket} обновлён`);
    refreshView(true);
  } catch (e) {
    toast(e.message, 'bad');
  }
}

async function refreshClusterHeal(clusterId) {
  const cluster = clusterById(clusterId);
  try {
    const result = await api(`/api/clusters/${clusterId}/heal/refresh`, {
      method: 'POST',
    });
    if (cluster && cluster.snapshot) {
      cluster.snapshot.heal = result.heal;
    }
    toast('Статус heal обновлён');
    refreshView(true);
  } catch (e) {
    toast(e.message, 'bad');
  }
}

function openHealModal(clusterId) {
  if (!isAdmin()) return;
  const cluster = clusterById(clusterId);
  if (!cluster) return;
  if (cluster.status !== 'online') {
    toast('Кластер offline', 'bad');
    return;
  }
  const buckets = (cluster.buckets || []).map((item) => item.name).sort();
  if (!buckets.length) {
    toast('Бакетов нет', 'bad');
    return;
  }
  const options = buckets.map((name) => (
    `<option value="${esc(name)}">${esc(name)}</option>`
  )).join('');
  openModal({
    title: 'Запустить heal',
    body: `
      <div class="inline-alert">Heal запускает восстановление повреждённых или отсутствующих данных.
        Операция может быть тяжёлой для дисков и сети.</div>
      <form data-form="cluster-heal">
        <div class="form-row">
          <div class="field"><label>Бакет</label>
            <select class="input" id="heal-bucket">${options}</select></div>
          <div class="field"><label>Префикс</label>
            <input class="input" id="heal-prefix" placeholder="опционально"></div>
        </div>
        <div class="form-row">
          <div class="field"><label>Глубина проверки</label>
            <select class="input" id="heal-scan">
              <option value="normal">${isEnglish() ? 'normal — standard' : 'normal — обычная'}</option>
              <option value="deep">${isEnglish() ? 'deep — deep' : 'deep — глубокая'}</option>
            </select></div>
          <div class="field"><label>&nbsp;</label>
            <label class="checkbox"><input type="checkbox" id="heal-dry-run">
              dry-run (только проверка)</label></div>
        </div>
        <details class="batch-details">
          <summary>Дополнительно</summary>
          <label class="checkbox"><input type="checkbox" id="heal-remove">
            Удалять невосстановимые объекты (--remove)</label>
          <div class="inline-alert bad" style="margin-top:8px">Внимание: объекты, которые MinIO не сможет восстановить, будут удалены безвозвратно.</div>
        </details>
      </form>`,
    footer: `<button class="btn" data-act="close-modal">Отмена</button>
      <button class="btn btn-primary" data-act="heal-start-confirm" data-id="${cluster.id}">Запустить heal</button>`,
  });
}

async function startClusterHeal(clusterId) {
  const bucketEl = document.getElementById('heal-bucket');
  const prefixEl = document.getElementById('heal-prefix');
  const dryEl = document.getElementById('heal-dry-run');
  const scanEl = document.getElementById('heal-scan');
  const removeEl = document.getElementById('heal-remove');
  const bucket = bucketEl ? bucketEl.value : '';
  if (!bucket) {
    toast('Выберите бакет', 'bad');
    return;
  }
  const payload = {
    bucket,
    prefix: prefixEl ? prefixEl.value.trim() : '',
    dry_run: Boolean(dryEl && dryEl.checked),
    scan: scanEl ? scanEl.value : 'normal',
    remove: Boolean(removeEl && removeEl.checked),
  };
  if (payload.remove) {
    const ok = await confirmDialog(
      'Запустить heal с --remove?',
      `Бакет ${bucket}: объекты, которые MinIO не сможет восстановить, будут удалены безвозвратно.`,
      'Запустить с удалением',
      true,
    );
    if (!ok) return;
  }
  try {
    await api(`/api/clusters/${clusterId}/heal`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
    toast('Heal запущен');
    closeModal();
    await refreshAll();
    refreshView(true);
  } catch (e) {
    toast(e.message, 'bad');
  }
}

async function changeScannerSpeed(clusterId) {
  const cluster = clusterById(clusterId);
  const select = document.getElementById(`scanner-speed-${clusterId}`);
  if (!cluster || !select) return;
  const speed = select.value;
  if (!speed) return;
  const ok = await confirmDialog(
    'Изменить скорость сканера?',
    `Кластер ${cluster.name}: speed=${speed}. Режимы fast и fastest ускоряют пересчёт usage, `
      + 'но повышают нагрузку на CPU и диски.',
    'Применить',
    false,
  );
  if (!ok) return;
  try {
    const result = await api(`/api/clusters/${clusterId}/scanner-speed`, {
      method: 'POST',
      body: JSON.stringify({ speed }),
    });
    if (cluster.snapshot && cluster.snapshot.scanner) {
      cluster.snapshot.scanner.speed = result.speed;
    }
    toast(`Скорость сканера: ${result.speed}`);
    refreshView(true);
  } catch (e) {
    toast(e.message, 'bad');
  }
}

async function enableVersioning(clusterId, bucket, btn) {
  const ok = await confirmDialog(
    'Включить версионирование?',
    `На бакете ${bucket} будет включено версионирование — это обязательно для репликации.`,
    'Включить',
    false,
  );
  if (!ok) return;
  try {
    await api(`/api/clusters/${clusterId}/buckets/${encodeURIComponent(bucket)}/versioning`, {
      method: 'POST', body: JSON.stringify({ enabled: true }),
    });
    toast('Версионирование включено');
    await refreshAll();
    refreshView(true);
  } catch (e) { toast(e.message, 'bad'); }
}

/* ------------------------------------------------------------------ integrity */

const EXPECTED_FOOTER = 'С нами БОГ! God is with us! · MinIO Sync — Created by Eduard. '
  + '© 2026 Eduard. All rights reserved.';

function integrityLock(reason) {
  if (window.__integrityLocked) return;
  if (state.pollTimer) {
    clearInterval(state.pollTimer);
    state.pollTimer = null;
  }
  if (typeof window.__integrityLock === 'function') {
    window.__integrityLock(reason);
    return;
  }
  document.body.innerHTML = '';
}

function installIntegrityGuard() {
  const footer = document.getElementById('app-footer');
  const sentinel = document.getElementById('integrity-sentinel');
  if (!footer || !sentinel) return;

  const checkStatic = () => {
    if (window.__integrityLocked) return;
    const currentSentinel = document.getElementById('integrity-sentinel');
    const currentFooter = document.getElementById('app-footer');
    const footerText = currentFooter
      ? currentFooter.textContent.replace(/\s+/g, ' ').trim() : '';
    if (!currentSentinel
      || currentSentinel.getAttribute('data-integrity') !== 'mss-2026') {
      integrityLock('Protected sentinel is missing or modified.');
      return;
    }
    if (!currentFooter || footerText !== EXPECTED_FOOTER) {
      integrityLock('Protected footer is modified.');
    }
  };

  const observer = new MutationObserver((mutations) => {
    if (window.__integrityLocked) return;
    for (const mutation of mutations) {
      if (mutation.type === 'childList') {
        for (const node of mutation.addedNodes) {
          if (node.nodeType === 1
            && ['SCRIPT', 'STYLE', 'LINK', 'IFRAME', 'OBJECT', 'EMBED'].includes(node.tagName)) {
            integrityLock('External asset injected.');
            return;
          }
        }
        for (const node of mutation.removedNodes) {
          if (node.nodeType === 1
            && (node.id === 'app-footer' || node.id === 'integrity-sentinel')) {
            integrityLock('Protected element removed.');
            return;
          }
        }
      } else if (mutation.type === 'attributes') {
        const target = mutation.target;
        if (target.id === 'app-footer' || target.id === 'integrity-sentinel') {
          integrityLock('Protected element modified.');
          return;
        }
        if (['SCRIPT', 'LINK', 'STYLE'].includes(target.tagName)) {
          integrityLock('Protected asset element modified.');
          return;
        }
      } else if (mutation.type === 'characterData') {
        const parent = mutation.target.parentElement;
        if (parent && parent.closest('#app-footer, #integrity-sentinel')) {
          integrityLock('Protected text modified.');
          return;
        }
      }
    }
  });
  observer.observe(document.documentElement, {
    subtree: true, childList: true, attributes: true, characterData: true,
  });
  setInterval(checkStatic, 1500);
  checkStatic();
}

/* ------------------------------------------------------------------ start */

installIntegrityGuard();
init();
