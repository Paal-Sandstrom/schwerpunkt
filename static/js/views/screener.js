/* ==========================================================================
   Stock Screener View (`screener`)
   Live Yahoo EquityQuery / local index fallback badge, active filter chips,
   wizard refinement trigger, sortable 13-column results table, and CSV export.
   ========================================================================== */

const COLUMNS = [
  { key: 'symbol', label: 'Symbol', type: 'symbol', align: '' },
  { key: 'name', label: 'Name', type: 'name', align: '' },
  { key: 'country', label: 'Country', type: 'text', align: '' },
  { key: 'sector', label: 'Sector', type: 'text', align: '' },
  { key: 'market_cap', label: 'Market Cap', type: 'cap', align: 'col-right' },
  { key: 'price', label: 'Price', type: 'price', align: 'col-right' },
  { key: 'pe', label: 'P/E', type: 'ratio', align: 'col-right' },
  { key: 'forward_pe', label: 'Fwd P/E', type: 'ratio', align: 'col-right' },
  { key: 'pb', label: 'P/B', type: 'ratio', align: 'col-right' },
  { key: 'roe', label: 'ROE', type: 'pct', align: 'col-right' },
  { key: 'profit_margin', label: 'Profit Margin', type: 'pct', align: 'col-right' },
  { key: 'revenue_growth', label: 'Rev Growth', type: 'pct', align: 'col-right' },
  { key: 'dividend_yield', label: 'Div Yield', type: 'pct', align: 'col-right' },
];

const METRIC_LABELS = {
  marketCap: { label: 'Mkt Cap', cmd: 'cap' },
  trailingPE: { label: 'P/E', cmd: 'pe' },
  forwardPE: { label: 'Fwd P/E', cmd: 'fpe' },
  priceToBook: { label: 'P/B', cmd: 'pb' },
  priceToSalesTrailing12Months: { label: 'P/S', cmd: 'ps' },
  enterpriseToEbitda: { label: 'EV/EBITDA', cmd: 'ev_ebitda' },
  profitMargins: { label: 'Margin', cmd: 'margin' },
  operatingMargins: { label: 'Op Margin', cmd: 'opmargin' },
  returnOnEquity: { label: 'ROE', cmd: 'roe' },
  returnOnAssets: { label: 'ROA', cmd: 'roa' },
  debtToEquity: { label: 'D/E', cmd: 'dte' },
  currentRatio: { label: 'Current Ratio', cmd: 'cr' },
  revenueGrowth: { label: 'Rev Growth', cmd: 'revgrowth' },
  earningsGrowth: { label: 'EPS Growth', cmd: 'epsgrowth' },
  dividendYield: { label: 'Div Yield', cmd: 'yield' },
  dividendRate: { label: 'Div Rate', cmd: 'divrate' },
  payoutRatio: { label: 'Payout', cmd: 'payout' },
};

const OP_SYMBOLS = { lt: '<', lte: '<=', gt: '>', gte: '>=', eq: '=' };

function esc(val) {
  return String(val ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;');
}

function fmtCap(val) {
  const n = Number(val);
  if (!Number.isFinite(n) || n <= 0) return '—';
  if (n >= 1e12) return `$${(n / 1e12).toFixed(2)}T`;
  if (n >= 1e9) return `$${(n / 1e9).toFixed(2)}B`;
  if (n >= 1e6) return `$${(n / 1e6).toFixed(1)}M`;
  return `$${n.toLocaleString('en-US', { maximumFractionDigits: 0 })}`;
}

function fmtCell(val, type) {
  if (val == null || val === '') return '—';
  if (type === 'cap') return fmtCap(val);
  const n = Number(val);
  if (type === 'price') return Number.isFinite(n) ? `$${n.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}` : '—';
  if (type === 'ratio') return Number.isFinite(n) ? `${n.toFixed(2)}x` : '—';
  if (type === 'pct') return Number.isFinite(n) ? `${n.toFixed(2)}%` : '—';
  return String(val);
}

function extractFilterChips(filters) {
  const chips = [];
  if (!filters || typeof filters !== 'object') return chips;

  const pushKv = (id, label, token) => chips.push({ id, label, token });
  const fmtKv = (k, v) => {
    const s = String(v).trim();
    return /\s/.test(s) ? `${k}:"${s.replaceAll('"', '')}"` : `${k}:${s}`;
  };

  if (filters.country) {
    const c = String(filters.country).trim();
    pushKv('country', `Country: ${c}`, /\s/.test(c) ? fmtKv('country', c) : c.toLowerCase());
  }
  if (filters.sector) {
    const s = String(filters.sector).trim();
    pushKv('sector', `Sector: ${s}`, fmtKv('sector', s));
  }
  if (filters.industry) pushKv('industry', `Industry: ${filters.industry}`, fmtKv('industry', filters.industry));
  if (filters.exchange) pushKv('exchange', `Exchange: ${filters.exchange}`, fmtKv('exchange', filters.exchange));
  if (filters.cap) pushKv('cap', `Cap: ${filters.cap}`, `cap:${filters.cap}`);

  const metricSource = filters.metrics && typeof filters.metrics === 'object' ? { ...filters, ...filters.metrics } : filters;
  for (const [k, v] of Object.entries(metricSource)) {
    if (!METRIC_LABELS[k] || !v || typeof v !== 'object') continue;
    const meta = METRIC_LABELS[k];
    for (const [op, num] of Object.entries(v)) {
      const sym = OP_SYMBOLS[op];
      if (!sym || num == null) continue;
      pushKv(`${k}:${op}`, `${meta.label} ${sym} ${num}`, `${meta.cmd}${sym}${num}`);
    }
  }
  return chips;
}

export async function render(container, ctx) {
  const activeFilters = ctx.params.filters || ctx.state.lastScreenerFilters || {};
  let data = ctx.data && Array.isArray(ctx.data.results) ? ctx.data : null;

  if (!data) {
    if (ctx.state.lastScreenerData && !ctx.params.filters) {
      data = ctx.state.lastScreenerData;
    } else {
      data = await ctx.api.post('/api/screener', { filters: activeFilters });
    }
  }

  ctx.state.lastScreenerData = data;
  ctx.state.lastScreenerFilters = data.filters || activeFilters;

  const isLive = data.source === 'live';
  const results = Array.isArray(data.results) ? [...data.results] : [];
  const chips = extractFilterChips(data.filters || activeFilters);
  const totalCount = data.total ?? results.length;

  let sortCol = 'market_cap';
  let sortAsc = false;

  const getSorted = () => {
    const copy = [...results];
    copy.sort((a, b) => {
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
    return copy;
  };

  const syncExport = (rows) => {
    ctx.state.exportPayload = {
      filename: 'schwerpunkt_screener.csv',
      headers: COLUMNS.map((c) => c.label),
      rows: rows.map((r) => COLUMNS.map((c) => fmtCell(r[c.key], c.type))),
    };
  };

  const top5Cmd = results.length >= 2 ? `compare ${results.slice(0, 5).map((r) => r.symbol).join(' ')}` : '';
  const allTokens = chips.map((c) => c.token);

  container.innerHTML = `
    <div class="view-stack">
      <header class="view-header">
        <div>
          <h1 class="view-title">Stock Screener</h1>
          <p class="view-subtitle">
            Showing <strong class="num">${results.length}</strong> of <strong class="num">${Number(totalCount).toLocaleString('en-US')}</strong> matching equities.
          </p>
        </div>
        <div class="view-actions">
          <span class="badge ${isLive ? 'badge--pos' : 'badge--warn'}">
            ${isLive ? 'LIVE YAHOO SCREENER' : 'LOCAL INDEX FALLBACK'}
          </span>
          <button type="button" class="chip chip--primary" data-cmd="screen">Refine via wizard</button>
          ${top5Cmd ? `<button type="button" class="chip" data-cmd="${esc(top5Cmd)}">Compare top ${Math.min(5, results.length)}</button>` : ''}
          <button type="button" class="chip" data-cmd="export">Export CSV</button>
        </div>
      </header>

      <div class="pill-bar" aria-label="Active screener filters">
        ${
          chips.length
            ? chips
                .map((c) => {
                  const remaining = chips.filter((x) => x.id !== c.id).map((x) => x.token);
                  const removeCmd = remaining.length ? `screen ${remaining.join(' ')}` : 'screen';
                  return `
                    <span class="chip chip--accent">
                      <button type="button" data-prefill="screen ${esc(allTokens.join(' '))}">${esc(c.label)}</button>
                      <button type="button" class="chip-remove" data-cmd="${esc(removeCmd)}" aria-label="Remove filter ${esc(c.label)}">×</button>
                    </span>
                  `;
                })
                .join('')
            : `
              <span class="tone-muted">Quick presets:</span>
              <button type="button" class="chip" data-cmd="screen japan pe<15 yield>2">Japan Value (P/E &lt; 15)</button>
              <button type="button" class="chip" data-cmd="screen sweden">Sweden Equities</button>
              <button type="button" class="chip" data-cmd="screen us sector:tech roe>20">US Quality Tech</button>
            `
        }
      </div>

      <section class="panel" aria-label="Screener results">
        <div class="panel-header">
          <h2 class="panel-title">Matching Securities</h2>
          <span class="panel-meta">Click column to sort · Click row to open dossier</span>
        </div>
        <div class="panel-body panel-body--flush">
          ${
            results.length
              ? `
                <div class="table-wrap">
                  <table class="data-table data-table--compact" id="screener-table">
                    <thead>
                      <tr>
                        ${COLUMNS.map(
                          (col) => `
                            <th
                              scope="col"
                              class="${col.align} is-sortable ${col.key === sortCol ? 'is-sorted' : ''}"
                              data-sort="${col.key}"
                              aria-sort="${col.key === sortCol ? 'descending' : 'none'}"
                            >${esc(col.label)}</th>
                          `
                        ).join('')}
                      </tr>
                    </thead>
                    <tbody id="screener-tbody"></tbody>
                  </table>
                </div>
              `
              : `
                <div class="state-box">
                  <div class="state-title">No stocks matched these filters</div>
                  <div class="state-desc">Relax a valuation bound or run the interactive screener wizard to adjust criteria.</div>
                  <button type="button" class="chip chip--primary" data-cmd="screen">Launch screener wizard</button>
                </div>
              `
          }
        </div>
      </section>
    </div>
  `;

  const tbody = container.querySelector('#screener-tbody');
  const ths = container.querySelectorAll('#screener-table thead th.is-sortable');

  const drawRows = () => {
    const rows = getSorted();
    syncExport(rows);
    if (!tbody) return;

    ths.forEach((th) => {
      const active = th.dataset.sort === sortCol;
      th.classList.toggle('is-sorted', active);
      th.setAttribute('aria-sort', active ? (sortAsc ? 'ascending' : 'descending') : 'none');
    });

    tbody.innerHTML = rows
      .map(
        (r) => `
          <tr class="is-clickable" tabindex="0" role="button" data-cmd="${esc(r.symbol)}" aria-label="Open ${esc(r.symbol)} ${esc(r.name)}">
            ${COLUMNS.map((col) => {
              if (col.type === 'symbol') return `<td class="cell-symbol">${esc(r.symbol)}</td>`;
              if (col.type === 'name') return `<td class="cell-name" title="${esc(r.name)}">${esc(r.name || '—')}</td>`;
              return `<td class="${col.align}">${esc(fmtCell(r[col.key], col.type))}</td>`;
            }).join('')}
          </tr>
        `
      )
      .join('');
  };

  drawRows();

  ths.forEach((th) => {
    th.addEventListener('click', () => {
      const col = th.dataset.sort;
      if (sortCol === col) sortAsc = !sortAsc;
      else {
        sortCol = col;
        sortAsc = col === 'symbol' || col === 'name' || col === 'country' || col === 'sector';
      }
      drawRows();
    });
  });

  const root = container.firstElementChild;
  root?.addEventListener('click', (e) => {
    const cmdEl = e.target.closest('[data-cmd]');
    if (cmdEl) {
      ctx.runCommand(cmdEl.dataset.cmd);
      return;
    }
    const prefillEl = e.target.closest('[data-prefill]');
    if (prefillEl) {
      ctx.prefillCommand(prefillEl.dataset.prefill);
    }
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
    { cmd: 'screen', label: 'Screener wizard' },
    { cmd: 'screen japan pe<15', label: 'Japan P/E < 15' },
    { cmd: 'screen sweden', label: 'Sweden' },
    { cmd: 'export', label: 'Export CSV' },
    { cmd: 'market', label: 'Market' },
  ];
}
