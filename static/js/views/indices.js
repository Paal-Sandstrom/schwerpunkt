/* ==========================================================================
   Indices & Constituents View (`indices`)
   Global index switcher, daily quote, sector weights, top holdings,
   annual return chart, and searchable/sortable constituents table.
   ========================================================================== */

const INDEX_PILLS = [
  { id: 'sp500', cmd: 'sp500', label: 'S&P 500' },
  { id: 'nasdaq100', cmd: 'nasdaq100', label: 'Nasdaq 100' },
  { id: 'dow30', cmd: 'dow30', label: 'Dow 30' },
  { id: 'nikkei225', cmd: 'nikkei225', label: 'Nikkei 225' },
  { id: 'omxs30', cmd: 'omxs30', label: 'OMX Stockholm 30' },
];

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
  return `${n > 0 ? '+' : ''}${fmtNum(n)}${suffix}`;
}

function toneClass(val) {
  const n = Number(val);
  if (!Number.isFinite(n) || Math.abs(n) < 0.005) return 'tone-muted';
  return n > 0 ? 'tone-pos' : 'tone-neg';
}

export async function render(container, ctx) {
  const indexId = ctx.params.index || ctx.state.activeIndex || 'sp500';
  const data =
    ctx.data && ctx.data.constituents
      ? ctx.data
      : await ctx.api.get(`/api/indices/${encodeURIComponent(indexId)}`);

  if (!data || data.error) {
    container.innerHTML = `
      <div class="panel">
        <div class="state-box">
          <div class="state-title">Index unavailable</div>
          <div class="state-desc">${esc(data?.error || `Could not load ${indexId}.`)}</div>
          <button type="button" class="chip chip--accent" data-cmd="sp500">Load S&amp;P 500</button>
        </div>
      </div>
    `;
    container.querySelector('[data-cmd]')?.addEventListener('click', () => ctx.runCommand('sp500'));
    return;
  }

  ctx.state.activeIndex = data.index_id || indexId;
  const quote = data.index_quote || {};
  const sectors = (data.sector_concentration || []).slice(0, 10);
  const holdings = (data.top_holdings || []).slice(0, 10);
  const growth = data.growth_data || [];
  const allConstituents = data.constituents || [];

  const maxSectorPct = Math.max(1, ...sectors.map((s) => Number(s.percentage) || 0));
  const maxHoldingPct = Math.max(1, ...holdings.map((h) => Number(h.percentage) || 0));
  const topSector = sectors[0];
  const chgTone = toneClass(quote.pct_change);

  let sortCol = 'market_cap';
  let sortAsc = false;
  let searchQuery = '';

  const getFilteredSorted = () => {
    const q = searchQuery.trim().toLowerCase();
    const filtered = q
      ? allConstituents.filter(
          (c) =>
            String(c.symbol).toLowerCase().includes(q) ||
            String(c.name).toLowerCase().includes(q) ||
            String(c.sector).toLowerCase().includes(q)
        )
      : [...allConstituents];

    filtered.sort((a, b) => {
      const va = a[sortCol];
      const vb = b[sortCol];
      if (va == null && vb == null) return 0;
      if (va == null) return 1;
      if (vb == null) return -1;
      if (typeof va === 'number' && typeof vb === 'number') {
        return sortAsc ? va - vb : vb - va;
      }
      return sortAsc
        ? String(va).localeCompare(String(vb))
        : String(vb).localeCompare(String(va));
    });
    return filtered;
  };

  const syncExport = (rows) => {
    ctx.state.exportPayload = {
      filename: `${data.index_id || indexId}_constituents.csv`,
      headers: ['Symbol', 'Name', 'Sector', 'Market Cap (USD)', 'P/E Ratio'],
      rows: rows.map((r) => [
        r.symbol,
        r.name,
        r.sector,
        r.market_cap_formatted || '',
        r.pe_ratio_formatted || '',
      ]),
    };
  };

  container.innerHTML = `
    <div class="view-stack">
      <header class="view-header">
        <div>
          <h1 class="view-title">${esc(data.index_name || indexId)}</h1>
          <p class="view-subtitle">Benchmark performance, market-cap sector weights, and index constituents.</p>
        </div>
        <div class="view-actions">
          <button type="button" class="chip" data-cmd="export">Export CSV</button>
          <button type="button" class="chip" data-cmd="market">Market Overview</button>
        </div>
      </header>

      <nav class="pill-bar" aria-label="Index switcher">
        ${INDEX_PILLS.map(
          (p) => `
            <button
              type="button"
              class="pill ${p.id === data.index_id ? 'is-active' : ''}"
              data-cmd="${p.cmd}"
              aria-pressed="${p.id === data.index_id}"
            >${p.label}</button>
          `
        ).join('')}
      </nav>

      <section class="kpi-grid" aria-label="Daily index performance">
        <div class="kpi-card">
          <span class="kpi-label">Index Level (${esc(quote.symbol || '')})</span>
          <span class="kpi-value">${fmtNum(quote.price)}</span>
        </div>
        <div class="kpi-card">
          <span class="kpi-label">Daily Change</span>
          <span class="kpi-value ${chgTone}">${fmtSigned(quote.pct_change, '%')}</span>
          <span class="kpi-sub ${chgTone}">${fmtSigned(quote.change)} pts</span>
        </div>
        <div class="kpi-card">
          <span class="kpi-label">Constituents</span>
          <span class="kpi-value">${allConstituents.length.toLocaleString('en-US')}</span>
        </div>
        <div class="kpi-card">
          <span class="kpi-label">Largest Sector</span>
          <span class="kpi-value">${topSector ? `${fmtNum(topSector.percentage, 1)}%` : '—'}</span>
          <span class="kpi-sub">${esc(topSector?.sector || 'N/A')}</span>
        </div>
      </section>

      <div class="grid-3">
        <section class="panel" aria-label="Sector weight breakdown">
          <div class="panel-header">
            <h2 class="panel-title">Sector Weights</h2>
            <span class="panel-meta">By market cap</span>
          </div>
          <div class="panel-body">
            ${
              sectors.length
                ? `
                  <div class="weight-list">
                    ${sectors
                      .map((s) => {
                        const pct = Number(s.percentage) || 0;
                        const barW = Math.max(2, (pct / maxSectorPct) * 100);
                        return `
                          <div class="weight-row">
                            <div class="weight-head">
                              <span class="weight-name">${esc(s.sector)}</span>
                              <span class="weight-pct">${fmtNum(pct, 1)}%</span>
                            </div>
                            <div class="weight-bar-track">
                              <div class="weight-bar-fill" style="width:${barW.toFixed(1)}%"></div>
                            </div>
                          </div>
                        `;
                      })
                      .join('')}
                  </div>
                `
                : '<div class="state-desc">No sector weights available.</div>'
            }
          </div>
        </section>

        <section class="panel" aria-label="Top holdings concentration">
          <div class="panel-header">
            <h2 class="panel-title">Top Holdings</h2>
            <span class="panel-meta">Weight %</span>
          </div>
          <div class="panel-body">
            ${
              holdings.length
                ? `
                  <div class="weight-list">
                    ${holdings
                      .map((h) => {
                        const pct = Number(h.percentage) || 0;
                        const barW = Math.max(2, (pct / maxHoldingPct) * 100);
                        const clickable = h.symbol && h.symbol !== 'Others';
                        return `
                          <div class="weight-row">
                            <div class="weight-head">
                              ${
                                clickable
                                  ? `<button type="button" class="cell-symbol" data-cmd="${esc(h.symbol)}">${esc(h.symbol)}</button>`
                                  : `<span class="weight-name tone-muted">${esc(h.symbol)}</span>`
                              }
                              <span class="weight-pct">${fmtNum(pct, 2)}%</span>
                            </div>
                            <div class="weight-bar-track">
                              <div class="weight-bar-fill" style="width:${barW.toFixed(1)}%"></div>
                            </div>
                          </div>
                        `;
                      })
                      .join('')}
                  </div>
                `
                : '<div class="state-desc">No holdings breakdown available.</div>'
            }
          </div>
        </section>

        <section class="panel" aria-label="Annual index return">
          <div class="panel-header">
            <h2 class="panel-title">Annual Growth (% Return)</h2>
            <span class="panel-meta">${growth.length ? `${growth[0].year}–${growth[growth.length - 1].year}` : ''}</span>
          </div>
          <div class="panel-body">
            <div class="metric-chart-canvas" id="index-growth-chart"></div>
          </div>
        </section>
      </div>

      <section class="panel" aria-label="Index constituents table">
        <div class="panel-header">
          <h2 class="panel-title">Constituents</h2>
          <div class="panel-meta">
            <span id="constituents-count">${allConstituents.length} stocks</span>
            <input
              type="search"
              name="constituents_filter"
              autocomplete="off"
              class="inline-filter"
              id="constituents-search"
              placeholder="Search ticker, company, sector…"
              aria-label="Filter constituents"
            />
          </div>
        </div>
        <div class="panel-body panel-body--flush">
          <div class="table-wrap">
            <table class="data-table data-table--compact" id="constituents-table">
              <thead>
                <tr>
                  <th scope="col" class="is-sortable" data-sort="symbol">Symbol</th>
                  <th scope="col" class="is-sortable" data-sort="name">Company</th>
                  <th scope="col" class="is-sortable" data-sort="sector">Sector</th>
                  <th scope="col" class="col-right is-sortable is-sorted" data-sort="market_cap" aria-sort="descending">Market Cap</th>
                  <th scope="col" class="col-right is-sortable" data-sort="pe_ratio">P/E</th>
                </tr>
              </thead>
              <tbody id="constituents-tbody"></tbody>
            </table>
          </div>
        </div>
      </section>
    </div>
  `;

  const growthEl = container.querySelector('#index-growth-chart');
  if (growthEl) {
    const recent = growth.slice(-8);
    ctx.charts.renderMetricBarChart(
      growthEl,
      recent.map((g) => String(g.year)),
      recent.map((g) => Number(g.growth)),
      `${data.index_name} Annual Return`,
      true
    );
  }

  const tbody = container.querySelector('#constituents-tbody');
  const countEl = container.querySelector('#constituents-count');
  const headers = container.querySelectorAll('#constituents-table thead th.is-sortable');

  const drawRows = () => {
    const rows = getFilteredSorted();
    syncExport(rows);
    if (countEl) countEl.textContent = `${rows.length} of ${allConstituents.length} stocks`;

    headers.forEach((th) => {
      const active = th.dataset.sort === sortCol;
      th.classList.toggle('is-sorted', active);
      th.setAttribute('aria-sort', active ? (sortAsc ? 'ascending' : 'descending') : 'none');
    });

    if (!rows.length) {
      tbody.innerHTML = '<tr><td colspan="5" class="col-center tone-muted">No matching constituents.</td></tr>';
      return;
    }

    tbody.innerHTML = rows
      .map(
        (c) => `
          <tr class="is-clickable" tabindex="0" role="button" data-cmd="${esc(c.symbol)}" aria-label="Open ${esc(c.symbol)} ${esc(c.name)}">
            <td class="cell-symbol">${esc(c.symbol)}</td>
            <td class="cell-name" title="${esc(c.name)}">${esc(c.name)}</td>
            <td class="tone-muted">${esc(c.sector || '—')}</td>
            <td class="col-right">${esc(c.market_cap_formatted || '—')}</td>
            <td class="col-right">${esc(c.pe_ratio_formatted || '—')}</td>
          </tr>
        `
      )
      .join('');
  };

  drawRows();

  const root = container.firstElementChild;
  root?.querySelector('#constituents-search')?.addEventListener('input', (e) => {
    searchQuery = e.target.value;
    drawRows();
  });

  headers.forEach((th) => {
    th.addEventListener('click', () => {
      const col = th.dataset.sort;
      if (sortCol === col) sortAsc = !sortAsc;
      else {
        sortCol = col;
        sortAsc = col === 'symbol' || col === 'name' || col === 'sector';
      }
      drawRows();
    });
  });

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

export function getHints(ctx) {
  const cur = ctx.state.activeIndex || 'sp500';
  const others = INDEX_PILLS.filter((p) => p.id !== cur).slice(0, 3);
  return [
    ...others.map((p) => ({ cmd: p.cmd, label: p.label })),
    { cmd: 'screen', label: 'Screen stocks' },
    { cmd: 'export', label: 'Export CSV' },
    { cmd: 'market', label: 'Market' },
  ];
}
