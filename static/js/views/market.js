/* ==========================================================================
   Market Overview View (`market`)
   Global indices, S&P 500 performance chart, 1D sector heatmap,
   daily movers (gainers/losers/active), and live macro economic calendar.
   ========================================================================== */

const INDEX_CMD_MAP = {
  '^GSPC': 'sp500',
  '^IXIC': 'nasdaq',
  '^N225': 'nikkei',
  '^OMX': 'omx',
  sp500: 'sp500',
  nasdaq100: 'nasdaq',
  nikkei225: 'nikkei',
  omxs30: 'omx',
};

function esc(val) {
  return String(val ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;');
}

function fmtNum(val, decimals = 2) {
  const n = Number(val);
  if (!Number.isFinite(n)) return '—';
  return n.toLocaleString('en-US', {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
}

function fmtSigned(val, suffix = '') {
  const n = Number(val);
  if (!Number.isFinite(n)) return '—';
  const sign = n > 0 ? '+' : '';
  return `${sign}${fmtNum(n)}${suffix}`;
}

function toneClass(val) {
  const n = Number(val);
  if (!Number.isFinite(n) || Math.abs(n) < 0.005) return 'tone-muted';
  return n > 0 ? 'tone-pos' : 'tone-neg';
}

function heatClass(pct) {
  const n = Number(pct);
  if (!Number.isFinite(n) || Math.abs(n) < 0.15) return 'heatmap-tile--flat';
  if (n >= 2.0) return 'heatmap-tile--up-3';
  if (n >= 0.8) return 'heatmap-tile--up-2';
  if (n > 0) return 'heatmap-tile--up-1';
  if (n <= -2.0) return 'heatmap-tile--down-3';
  if (n <= -0.8) return 'heatmap-tile--down-2';
  return 'heatmap-tile--down-1';
}

function impactBadge(impact) {
  const lo = String(impact || '').toLowerCase();
  if (lo === 'high') return '<span class="badge badge--neg">High</span>';
  if (lo === 'med' || lo === 'medium') return '<span class="badge badge--warn">Med</span>';
  return '<span class="badge badge--neutral">Low</span>';
}

function renderMoversPanel(title, rows, showVolume = false) {
  const items = (rows || []).slice(0, 8);
  const body = items.length
    ? `
      <div class="table-wrap">
        <table class="data-table data-table--compact">
          <thead>
            <tr>
              <th scope="col">Ticker</th>
              <th scope="col" class="col-right">Price</th>
              <th scope="col" class="col-right">${showVolume ? 'Vol' : 'Chg %'}</th>
            </tr>
          </thead>
          <tbody>
            ${items
              .map((r) => {
                const pct = Number(r.pct_val);
                const pctText = r.pct_change || fmtSigned(pct, '%');
                return `
                  <tr class="is-clickable" tabindex="0" role="button" data-cmd="${esc(r.symbol)}" aria-label="Open ${esc(r.symbol)} ${esc(r.name)}">
                    <td>
                      <div class="cell-symbol">${esc(r.symbol)}</div>
                      <div class="cell-name tone-muted">${esc(r.name)}</div>
                    </td>
                    <td class="col-right">$${fmtNum(r.price)}</td>
                    <td class="col-right ${showVolume ? '' : toneClass(pct)}">
                      ${showVolume ? esc(r.volume_formatted || '—') : esc(pctText)}
                    </td>
                  </tr>
                `;
              })
              .join('')}
          </tbody>
        </table>
      </div>
    `
    : '<div class="state-box"><div class="state-desc">No mover data available.</div></div>';

  return `
    <section class="panel">
      <div class="panel-header">
        <h2 class="panel-title">${esc(title)}</h2>
        <span class="panel-meta">${items.length} tickers</span>
      </div>
      <div class="panel-body panel-body--flush">${body}</div>
    </section>
  `;
}

export async function render(container, ctx) {
  const data = ctx.data && ctx.data.indices ? ctx.data : await ctx.api.get('/api/market');
  const indices = data.indices || [];
  const spChart = data.sp500_chart || [];
  const sectors = data.sector_performance || [];
  const movers = data.movers || {};
  const calendar = data.economic_calendar || [];

  let spReturnBadge = '';
  if (spChart.length >= 2) {
    const first = Number(spChart[0].value);
    const last = Number(spChart[spChart.length - 1].value);
    if (Number.isFinite(first) && Number.isFinite(last) && first > 0) {
      const ret = ((last - first) / first) * 100;
      const cls = ret >= 0 ? 'badge--pos' : 'badge--neg';
      spReturnBadge = `<span class="badge ${cls}">1Y ${fmtSigned(ret, '%')}</span>`;
    }
  }

  container.innerHTML = `
    <div class="view-stack">
      <header class="view-header">
        <div>
          <h1 class="view-title">Market Overview</h1>
          <p class="view-subtitle">Global benchmarks, sector breadth, daily movers, and macro catalysts.</p>
        </div>
        <div class="view-actions">
          <button type="button" class="chip chip--accent" data-cmd="screen">Screen stocks</button>
          <button type="button" class="chip" data-cmd="compare">Compare</button>
          <button type="button" class="chip" data-cmd="sp500">S&amp;P 500</button>
        </div>
      </header>

      <section class="panel" aria-label="Global market indices">
        <div class="panel-header">
          <h2 class="panel-title">Market Indices</h2>
          <span class="panel-meta">Click row for constituents</span>
        </div>
        <div class="panel-body panel-body--flush">
          <div class="table-wrap">
            <table class="data-table">
              <thead>
                <tr>
                  <th scope="col">Index</th>
                  <th scope="col">Symbol</th>
                  <th scope="col" class="col-right">Last</th>
                  <th scope="col" class="col-right">Change</th>
                  <th scope="col" class="col-right">% Change</th>
                </tr>
              </thead>
              <tbody>
                ${indices
                  .map((idx) => {
                    const cmd = INDEX_CMD_MAP[idx.symbol] || INDEX_CMD_MAP[idx.index_id] || 'sp500';
                    const tone = toneClass(idx.pct_change);
                    return `
                      <tr class="is-clickable" tabindex="0" role="button" data-cmd="${esc(cmd)}" aria-label="Inspect ${esc(idx.name)} constituents">
                        <td><strong>${esc(idx.name)}</strong></td>
                        <td class="mono tone-muted">${esc(idx.symbol)}</td>
                        <td class="col-right">${fmtNum(idx.price)}</td>
                        <td class="col-right ${tone}">${fmtSigned(idx.change)}</td>
                        <td class="col-right ${tone}">${fmtSigned(idx.pct_change, '%')}</td>
                      </tr>
                    `;
                  })
                  .join('')}
              </tbody>
            </table>
          </div>
        </div>
      </section>

      <div class="split-60-40">
        <section class="panel" aria-label="S&P 500 1-year chart">
          <div class="panel-header">
            <h2 class="panel-title">S&amp;P 500 (VOO) — 1Y Performance</h2>
            <div class="panel-meta">
              ${spReturnBadge}
              <button type="button" class="chip" data-cmd="VOO">Inspect VOO</button>
            </div>
          </div>
          <div class="panel-body">
            <div class="chart-box" id="market-sp500-chart"></div>
          </div>
        </section>

        <section class="panel" aria-label="1-day sector performance heatmap">
          <div class="panel-header">
            <h2 class="panel-title">1D Sector Heatmap</h2>
            <span class="panel-meta">SPDR ETFs</span>
          </div>
          <div class="panel-body">
            <div class="heatmap-grid">
              ${sectors
                .map((s) => {
                  const pct = Number(s.pct_change);
                  return `
                    <button
                      type="button"
                      class="heatmap-tile ${heatClass(pct)}"
                      data-cmd="${esc(s.ticker)}"
                      aria-label="${esc(s.name)} (${esc(s.ticker)}) ${fmtSigned(pct, '%')} — inspect ETF"
                    >
                      <span class="heatmap-tile-name">${esc(s.name)}</span>
                      <span class="heatmap-tile-val">${fmtSigned(pct, '%')}</span>
                    </button>
                  `;
                })
                .join('')}
            </div>
          </div>
        </section>
      </div>

      <div class="grid-3" aria-label="Daily market movers">
        ${renderMoversPanel('Top Gainers', movers.gainers)}
        ${renderMoversPanel('Top Losers', movers.losers)}
        ${renderMoversPanel('Most Active', movers.active, true)}
      </div>

      <section class="panel" aria-label="Live macro economic calendar">
        <div class="panel-header">
          <h2 class="panel-title">Macro Economic Calendar</h2>
          <span class="panel-meta">US · EU · GB · JP · DE</span>
        </div>
        <div class="panel-body panel-body--flush">
          ${
            calendar.length
              ? `
                <div class="table-wrap">
                  <table class="data-table data-table--compact">
                    <thead>
                      <tr>
                        <th scope="col">Date / Time</th>
                        <th scope="col">Event</th>
                        <th scope="col" class="col-center">Impact</th>
                        <th scope="col" class="col-right">Actual</th>
                        <th scope="col" class="col-right">Forecast</th>
                      </tr>
                    </thead>
                    <tbody>
                      ${calendar
                        .map(
                          (ev) => `
                            <tr>
                              <td class="mono tone-muted">${esc(ev.date)}</td>
                              <td>${esc(ev.event)}</td>
                              <td class="col-center">${impactBadge(ev.impact)}</td>
                              <td class="col-right">${esc(ev.actual || '—')}</td>
                              <td class="col-right tone-muted">${esc(ev.forecast || '—')}</td>
                            </tr>
                          `
                        )
                        .join('')}
                    </tbody>
                  </table>
                </div>
              `
              : '<div class="state-box"><div class="state-desc">No scheduled macro events found.</div></div>'
          }
        </div>
      </section>
    </div>
  `;

  const chartEl = container.querySelector('#market-sp500-chart');
  if (chartEl) {
    ctx.charts.renderAreaChart(chartEl, spChart, { trendColor: true });
  }

  const root = container.firstElementChild;
  root?.addEventListener('click', (e) => {
    const target = e.target.closest('[data-cmd]');
    if (target) ctx.runCommand(target.dataset.cmd);
  });

  root?.addEventListener('keydown', (e) => {
    if (e.key !== 'Enter' && e.key !== ' ') return;
    const row = e.target.closest('tr[data-cmd]');
    if (row) {
      e.preventDefault();
      ctx.runCommand(row.dataset.cmd);
    }
  });
}

export function getHints() {
  return [
    { cmd: 'sp500', label: 'S&P 500' },
    { cmd: 'AAPL', label: 'Apple' },
    { cmd: '7203.T', label: 'Toyota' },
    { cmd: 'screen', label: 'Screen stocks' },
    { cmd: 'compare', label: 'Compare' },
    { cmd: 'help', label: 'Commands' },
  ];
}
