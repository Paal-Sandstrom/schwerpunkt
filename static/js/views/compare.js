/* ==========================================================================
   Multi-Ticker Comparison View (`compare`)
   Side-by-side comparison matrix persisted in localStorage, quick-action
   chips, clickable ticker headers, metric presets, and CSV export.
   ========================================================================== */

const METRIC_ROWS = [
  { key: 'name', label: 'Company', group: 'overview', aliases: [] },
  { key: 'sector', label: 'Sector', group: 'overview', aliases: [] },
  { key: 'price', label: 'Current Price (USD)', group: 'valuation', aliases: [] },
  { key: 'change_pct', label: 'Daily Change', group: 'valuation', isChange: true, aliases: [] },
  { key: 'market_cap', label: 'Market Cap', group: 'valuation', aliases: ['marketCap'] },
  { key: 'pe', label: 'Trailing P/E', group: 'valuation', aliases: ['trailingPE'] },
  { key: 'fwd_pe', label: 'Forward P/E', group: 'valuation', aliases: ['forwardPE'] },
  { key: 'pb', label: 'Price / Book (P/B)', group: 'valuation', aliases: ['priceToBook'] },
  { key: 'ps', label: 'Price / Sales (P/S)', group: 'valuation', aliases: ['priceToSalesTrailing12Months'] },
  { key: 'revenue', label: 'Revenue (TTM)', group: 'profitability', aliases: ['revenueGrowth'] },
  { key: 'net_income', label: 'Net Income', group: 'profitability', aliases: ['earningsGrowth'] },
  { key: 'profit_margin', label: 'Profit Margin', group: 'profitability', aliases: ['profitMargins'] },
  { key: 'operating_margin', label: 'Operating Margin', group: 'profitability', aliases: ['operatingMargins'] },
  { key: 'roe', label: 'Return on Equity (ROE)', group: 'profitability', aliases: ['returnOnEquity'] },
  { key: 'roa', label: 'Return on Assets (ROA)', group: 'profitability', aliases: ['returnOnAssets'] },
  { key: 'debt_to_equity', label: 'Debt / Equity', group: 'profitability', aliases: ['debtToEquity'] },
  { key: 'fcf_yield', label: 'FCF Yield', group: 'yield', aliases: [] },
  { key: 'dividend_yield', label: 'Dividend Yield', group: 'yield', aliases: ['dividendYield'] },
  { key: 'dividend_rate', label: 'Dividend Rate', group: 'yield', aliases: ['dividendRate', 'payoutRatio'] },
];

function esc(val) {
  return String(val ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;');
}

function selectVisibleMetrics(compareMetrics) {
  if (!Array.isArray(compareMetrics) || !compareMetrics.length) return METRIC_ROWS;
  const wanted = new Set(compareMetrics);
  const filtered = METRIC_ROWS.filter(
    (m) => m.key === 'price' || m.key === 'market_cap' || wanted.has(m.key) || m.aliases.some((a) => wanted.has(a))
  );
  return filtered.length ? filtered : METRIC_ROWS;
}

function formatCell(row, metric) {
  if (!row || row.error) return { text: row?.error ? 'N/A' : '—', cls: 'tone-muted' };
  const raw = row[metric.key];
  if (metric.isChange) {
    const n = Number(raw);
    if (!Number.isFinite(n)) return { text: '—', cls: 'tone-muted' };
    const cls = Math.abs(n) < 0.005 ? 'tone-muted' : n > 0 ? 'tone-pos' : 'tone-neg';
    return { text: `${n > 0 ? '+' : ''}${n.toFixed(2)}%`, cls };
  }
  return { text: raw == null || raw === '' ? '—' : String(raw), cls: '' };
}

export async function render(container, ctx) {
  const tickers = Array.isArray(ctx.params.tickers)
    ? ctx.params.tickers.map((t) => String(t).toUpperCase())
    : Array.isArray(ctx.state.compareTickers)
      ? ctx.state.compareTickers
      : [];

  ctx.state.compareTickers = tickers;
  ctx.persistCompare();

  if (!tickers.length) {
    container.innerHTML = `
      <div class="view-stack">
        <header class="view-header">
          <div>
            <h1 class="view-title">Side-by-Side Comparison</h1>
            <p class="view-subtitle">Compare valuation, profitability, and cash flow yields across equities in USD.</p>
          </div>
          <div class="view-actions">
            <button type="button" class="chip chip--primary" data-cmd="compare">+ Add tickers</button>
          </div>
        </header>
        <section class="panel">
          <div class="state-box">
            <div class="state-title">No tickers selected</div>
            <div class="state-desc">Launch the comparison wizard or run a one-liner like compare AAPL MSFT NVDA.</div>
            <div class="view-actions">
              <button type="button" class="chip chip--primary" data-cmd="compare AAPL MSFT NVDA">Compare AAPL · MSFT · NVDA</button>
              <button type="button" class="chip" data-cmd="compare">Start compare wizard</button>
            </div>
          </div>
        </section>
      </div>
    `;
    const emptyRoot = container.firstElementChild;
    emptyRoot?.addEventListener('click', (e) => {
      const target = e.target.closest('[data-cmd]');
      if (target) ctx.runCommand(target.dataset.cmd);
    });
    return;
  }

  const payload =
    ctx.data && ctx.data.data
      ? ctx.data
      : await ctx.api.post('/api/compare', { tickers });

  const bySymbol = payload.data || {};
  const orderedSymbols = payload.tickers?.length ? payload.tickers : tickers;
  const visibleMetrics = selectVisibleMetrics(ctx.state.compareMetrics);

  ctx.state.exportPayload = {
    filename: `compare_${orderedSymbols.join('_')}.csv`,
    headers: ['Metric', ...orderedSymbols],
    rows: visibleMetrics.map((m) => [
      m.label,
      ...orderedSymbols.map((sym) => formatCell(bySymbol[sym], m).text),
    ]),
  };

  container.innerHTML = `
    <div class="view-stack">
      <header class="view-header">
        <div>
          <h1 class="view-title">Ticker Comparison</h1>
          <p class="view-subtitle">Normalized to USD · ${orderedSymbols.length} equities side-by-side.</p>
        </div>
        <div class="view-actions">
          <button type="button" class="chip chip--primary" data-cmd="compare">+ Add tickers</button>
          <button type="button" class="chip" data-prefill="compare add ">Quick add…</button>
          <button type="button" class="chip" data-cmd="export">Export CSV</button>
        </div>
      </header>

      <div class="pill-bar" aria-label="Active comparison tickers">
        ${orderedSymbols
          .map(
            (sym) => `
              <span class="chip chip--accent">
                <button type="button" data-cmd="${esc(sym)}" aria-label="Open ${esc(sym)} dossier">${esc(sym)}</button>
                <button type="button" class="chip-remove" data-cmd="compare remove ${esc(sym)}" aria-label="Remove ${esc(sym)} from comparison">×</button>
              </span>
            `
          )
          .join('')}
        ${
          ctx.state.compareMetrics
            ? `<button type="button" class="chip" data-cmd="compare ${esc(orderedSymbols.join(' '))}" data-reset-metrics="1">Show all metrics</button>`
            : ''
        }
      </div>

      <section class="panel" aria-label="Comparison matrix">
        <div class="panel-header">
          <h2 class="panel-title">Financial Matrix (USD)</h2>
          <span class="panel-meta">Click any ticker header to open dossier</span>
        </div>
        <div class="panel-body panel-body--flush">
          <div class="table-wrap">
            <table class="data-table">
              <thead>
                <tr>
                  <th scope="col">Metric</th>
                  ${orderedSymbols
                    .map(
                      (sym) => `
                        <th scope="col" class="col-right">
                          <button type="button" class="cell-symbol" data-cmd="${esc(sym)}" aria-label="Open ${esc(sym)}">${esc(sym)}</button>
                          <button type="button" class="chip-remove" data-cmd="compare remove ${esc(sym)}" aria-label="Remove ${esc(sym)}">×</button>
                        </th>
                      `
                    )
                    .join('')}
                </tr>
              </thead>
              <tbody>
                ${visibleMetrics
                  .map(
                    (metric) => `
                      <tr>
                        <td><strong>${esc(metric.label)}</strong></td>
                        ${orderedSymbols
                          .map((sym) => {
                            const { text, cls } = formatCell(bySymbol[sym], metric);
                            return `<td class="col-right ${cls}" title="${esc(text)}">${esc(text)}</td>`;
                          })
                          .join('')}
                      </tr>
                    `
                  )
                  .join('')}
              </tbody>
            </table>
          </div>
        </div>
      </section>
    </div>
  `;

  const root = container.firstElementChild;
  root?.addEventListener('click', (e) => {
    const resetEl = e.target.closest('[data-reset-metrics]');
    if (resetEl) {
      ctx.state.compareMetrics = null;
      ctx.persistCompare();
    }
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
}

export function getHints(ctx) {
  const first = ctx.state.compareTickers?.[0] || 'AAPL';
  return [
    { cmd: 'compare', label: 'Compare wizard' },
    { cmd: 'compare add GOOGL', label: '+ Add GOOGL' },
    { cmd: 'export', label: 'Export CSV' },
    { cmd: first, label: `Open ${first}` },
    { cmd: 'market', label: 'Market' },
  ];
}
