let uid = 0;

export function cssVar(name) {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

function esc(s) {
  return String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

function niceMax(v) {
  if (v <= 0) return 1;
  const exp = Math.floor(Math.log10(v));
  const base = Math.pow(10, exp);
  const n = v / base;
  const step = n <= 1 ? 1 : n <= 2 ? 2 : n <= 2.5 ? 2.5 : n <= 5 ? 5 : 10;
  return step * base;
}

function niceIntMax(v, gridCount) {
  const raw = Math.max(0, Number(v) || 0);
  return Math.max(gridCount, Math.ceil((raw * 1.08) / gridCount) * gridCount);
}

function polylinePath(pts) {
  if (!pts.length) return '';
  return `M${pts.map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(' L')}`;
}

function fmtTime(ts, range) {
  const d = new Date(ts);
  if (Number.isNaN(d.getTime())) return '';
  const loc = document.documentElement.lang === 'en' ? 'en-US' : 'ru-RU';
  if (range === '7d' || range === '30d') {
    return d.toLocaleString(loc, { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' });
  }
  return d.toLocaleString(loc, { hour: '2-digit', minute: '2-digit' });
}

let tipEl = null;
function getTip() {
  if (!tipEl) {
    tipEl = document.createElement('div');
    tipEl.className = 'chart-tip';
    tipEl.style.display = 'none';
    document.body.appendChild(tipEl);
  }
  return tipEl;
}

export function areaChart(container, points, opts = {}) {
  if (!container) return;
  const format = opts.format || (v => String(v));
  const range = opts.range || '24h';
  const accent = opts.color || cssVar('--accent');
  const accent2 = opts.color2 || cssVar('--accent-2');
  const width = Math.max(180, container.clientWidth || 300);
  const height = opts.height || 118;
  const padL = 10, padR = 10, padT = 10, padB = 18;
  const w = width - padL - padR;
  const h = height - padT - padB;

  container.innerHTML = '';
  const parsed = (points || []).map(p => {
    const raw = p[opts.key];
    const v = raw === null || raw === undefined || raw === '' ? NaN : Number(raw);
    return { p, t: new Date(p.ts).getTime(), v };
  }).filter(item => Number.isFinite(item.t) && Number.isFinite(item.v));
  if (!parsed.length) {
    container.innerHTML = `<div class="faint" style="font-size:12px;padding:34px 0;text-align:center">${
      document.documentElement.lang === 'en' ? 'No data' : 'Нет данных'
    }</div>`;
    return;
  }

  const validPoints = parsed.map(item => item.p);
  const values = parsed.map(item => item.v);
  const times = parsed.map(item => item.t);
  const t0 = times[0];
  const t1 = times[times.length - 1];
  const span = Math.max(1, t1 - t0);
  const gridCount = 3;
  const maxV = opts.integer
    ? niceIntMax(Math.max(...values, 0), gridCount)
    : niceMax(Math.max(...values, 0) * 1.08 || 1);

  const x = t => padL + ((t - t0) / span) * w;
  const y = v => padT + h - (v / maxV) * h;

  const pts = times.map((t, i) => [x(t), y(values[i])]);
  const gapMs = Math.max(5 * 60 * 1000, span * 0.05);
  const segments = [];
  let segment = [];
  for (let i = 0; i < pts.length; i++) {
    if (segment.length && times[i] - times[i - 1] > gapMs) {
      segments.push(segment);
      segment = [];
    }
    segment.push(pts[i]);
  }
  if (segment.length) segments.push(segment);
  const line = segments.map(polylinePath).join(' ');
  const area = segments.filter(item => item.length > 1).map(item => (
    `${polylinePath(item)} L${item[item.length - 1][0].toFixed(1)},${(padT + h).toFixed(1)}`
    + ` L${item[0][0].toFixed(1)},${(padT + h).toFixed(1)} Z`
  )).join(' ');
  const dots = segments.filter(item => item.length === 1).map((item) => {
    const [px, py] = item[0];
    return `<circle class="point" r="2.8" cx="${px.toFixed(1)}" cy="${py.toFixed(1)}" style="fill:${accent2}"/>`;
  }).join('');
  const id = `grad-${++uid}`;

  let grid = '';
  let lastLabel = '';
  for (let i = 1; i <= gridCount; i++) {
    const gy = padT + h - (h * i) / gridCount;
    grid += `<line class="grid-line" x1="${padL}" y1="${gy}" x2="${width - padR}" y2="${gy}"/>`;
    const label = format(maxV * i / gridCount);
    if (label !== lastLabel) {
      grid += `<text class="axis-label" x="${padL}" y="${gy - 3}">${esc(label)}</text>`;
      lastLabel = label;
    }
  }

  grid += `<text class="axis-label" x="${padL}" y="${height - 4}">${esc(fmtTime(validPoints[0].ts, range))}</text>`;
  grid += `<text class="axis-label" x="${width - padR}" y="${height - 4}" text-anchor="end">${esc(fmtTime(validPoints[validPoints.length - 1].ts, range))}</text>`;

  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('viewBox', `0 0 ${width} ${height}`);
  svg.setAttribute('preserveAspectRatio', 'none');
  svg.classList.add('chart-svg');
  svg.style.width = '100%';
  svg.style.height = height + 'px';
  svg.innerHTML = `
    <defs>
      <linearGradient id="${id}" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0" stop-color="${accent2}" stop-opacity=".38"/>
        <stop offset="1" stop-color="${accent2}" stop-opacity="0"/>
      </linearGradient>
    </defs>
    ${grid}
    ${area ? `<path class="area" d="${area}" fill="url(#${id})"/>` : ''}
    <path class="line" d="${line}" style="stroke:${accent2}"/>
    ${dots}
    <line class="hover-line" x1="0" y1="${padT}" x2="0" y2="${padT + h}" style="display:none"/>
    <circle class="hover-dot" r="3.6" cx="0" cy="0" style="fill:${accent2};display:none"/>
    <rect x="${padL}" y="${padT}" width="${w}" height="${h}" fill="transparent" class="hit"/>
  `;
  container.appendChild(svg);

  const hit = svg.querySelector('.hit');
  const hoverLine = svg.querySelector('.hover-line');
  const hoverDot = svg.querySelector('.hover-dot');
  const tip = getTip();

  function showAt(clientX) {
    const rect = svg.getBoundingClientRect();
    const px = ((clientX - rect.left) / rect.width) * width;
    let idx = 0;
    let best = Infinity;
    for (let i = 0; i < pts.length; i++) {
      const d = Math.abs(pts[i][0] - px);
      if (d < best) { best = d; idx = i; }
    }
    const [cx, cy] = pts[idx];
    hoverLine.setAttribute('x1', cx);
    hoverLine.setAttribute('x2', cx);
    hoverLine.style.display = '';
    hoverDot.setAttribute('cx', cx);
    hoverDot.setAttribute('cy', cy);
    hoverDot.style.display = '';
    tip.textContent = `${fmtTime(validPoints[idx].ts, range)} · ${format(values[idx])}`;
    tip.style.display = '';
    const tw = tip.offsetWidth;
    const left = Math.min(window.innerWidth - tw - 8, Math.max(8, clientX + 12));
    tip.style.left = left + 'px';
    tip.style.top = (clientY - 34) + 'px';
  }

  let clientY = 0;
  svg.addEventListener('mousemove', e => { clientY = e.clientY; showAt(e.clientX); });
  svg.addEventListener('mouseleave', () => {
    hoverLine.style.display = 'none';
    hoverDot.style.display = 'none';
    tip.style.display = 'none';
  });
}

export function donut(container, used, total, opts = {}) {
  if (!container) return;
  const pct = total > 0 ? Math.min(100, (used / total) * 100) : 0;
  const accent = cssVar('--accent');
  const accent2 = cssVar('--accent-2');
  const r = 52;
  const c = 2 * Math.PI * r;
  const id = `donut-${++uid}`;
  container.innerHTML = `
    <svg viewBox="0 0 132 132" class="donut" style="width:132px;height:132px">
      <defs>
        <linearGradient id="${id}" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stop-color="${accent}"/>
          <stop offset="1" stop-color="${accent2}"/>
        </linearGradient>
      </defs>
      <circle class="track" cx="66" cy="66" r="${r}" fill="none" stroke-width="13"/>
      <circle cx="66" cy="66" r="${r}" fill="none" stroke="url(#${id})" stroke-width="13"
        stroke-linecap="round" stroke-dasharray="${(c * pct / 100).toFixed(1)} ${c.toFixed(1)}"
        transform="rotate(-90 66 66)"/>
      <text x="66" y="62" text-anchor="middle" style="fill:var(--text);font-size:20px;font-weight:700">${pct.toFixed(0)}%</text>
      <text x="66" y="80" text-anchor="middle" style="fill:var(--muted);font-size:10px">${document.documentElement.lang === 'en' ? 'used' : 'занято'}</text>
    </svg>`;
}
