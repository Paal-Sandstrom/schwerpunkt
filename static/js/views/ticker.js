/* ==========================================================================
   Ticker Dossier View (`ticker`)
   Header + 4-card KPI strip + subviews: overview, financials, metrics, dcf.
   ========================================================================== */

const PERIODS = [
  { id: '1mo', label: '1M' },
  { id: '3mo', label: '3M' },
  { id: '6mo', label: '6M' },
  { id: 'ytd', label: 'YTD' },
  { id: '1y', label: '1Y' },
  { id: '5y', label: '5Y' },
  { id: 'max', label: 'MAX' },
];

const SUBTABS = [
  { id: 'overview', cmd: 'overview', label: 'Overview' },
  { id: 'financials', cmd: 'financials', label: 'Financials' },
  { id: 'metrics', cmd: 'metrics', label: 'Historical Metrics' },
  { id: 'dcf', cmd: 'dcf', label: 'DCF Valuation' },
];

const STATEMENTS = [
  { id: 'income', cmd: 'income', label: 'Income Statement' },
  { id: 'balance', cmd: 'balance', label: 'Balance Sheet' },
  { id: 'cashflow', cmd: 'cashflow', label: 'Cash Flow' },
];

function esc(val) {
  return String(val ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;');
}

function toneClass(val) {
  const n = Number(val);
  if (!Number.isFinite(n) || Math.abs(n) < 0.005) return 'tone-muted';
  return n > 0 ? 'tone-pos' : 'tone-neg';
}

function formatMetricVal(val, isPct) {
  const n = Number(val);
  if (!Number.isFinite(n)) return '—';
  if (isPct) return `${n.toFixed(1)}%`;
  const sign = n < 0 ? '-' : '';
  const abs = Math.abs(n);
  if (abs >= 1e12) return `${sign}$${(abs / 1e12).toFixed(2)}T`;
  if (abs >= 1e9) return `${sign}$${(abs / 1e9).toFixed(2)}B`;
  if (abs >= 1e6) return `${sign}$${(abs / 1e6).toFixed(1)}M`;
  return `${sign}$${abs.toLocaleString('en-US', { maximumFractionDigits: 2 })}`;
}

function cacheDcfDefaults(ctx, dcf) {
  if (!dcf) return;
  ctx.state.lastDcf = {
    ...dcf,
    fcf_base: dcf.inputs?.fcf_base_m,
    growth_rate: dcf.inputs?.growth_rate,
    discount_rate: dcf.inputs?.discount_rate,
    terminal_growth_rate: dcf.inputs?.terminal_growth_rate,
  };
}

function flattenStatement(statementKey, statements) {
  const st = statements || {};
  if (statementKey === 'income') {
    const inc = st.income_stmt;
    if (!inc || !inc.columns?.length) return null;
    return { columns: inc.columns, rows: inc.rows || [] };
  }
  if (statementKey === 'balance') {
    const bs = st.balance_sheet;
    if (!bs || !bs.columns?.length) return null;
    const mkHdr = (label) => ({ label, values: bs.columns.map(() => ''), is_category_header: true });
    return {
      columns: bs.columns,
      rows: [
        mkHdr('Assets'),
        ...(bs.assets || []),
        mkHdr('Liabilities'),
        ...(bs.liabilities || []),
        mkHdr("Stockholders' Equity"),
        ...(bs.equity || []),
      ],
    };
  }
  const cf = st.cashflow;
  if (!cf || !cf.columns?.length) return null;
  const mkHdr = (label) => ({ label, values: cf.columns.map(() => ''), is_category_header: true });
  return {
    columns: cf.columns,
    rows: [
      mkHdr('Operating Activities'),
      ...(cf.operating || []),
      mkHdr('Investing Activities'),
      ...(cf.investing || []),
      mkHdr('Financing Activities'),
      ...(cf.financing || []),
      ...(cf.reconciliation?.length ? [mkHdr('Cash Reconciliation'), ...cf.reconciliation] : []),
    ],
  };
}

function renderOverview(dossier, period) {
  const snap = dossier.snapshot || {};
  const ratios = dossier.ratios || {};
  const ratioEntries = Object.entries(ratios);

  return `
    <section class="panel" aria-label="Interactive price chart">
      <div class="panel-header">
        <h2 class="panel-title">Price History (USD)</h2>
        <div class="pill-bar" role="group" aria-label="Chart timeframe">
          ${PERIODS.map(
            (p) => `
              <button
                type="button"
                class="pill ${p.id === period ? 'is-active' : ''}"
                data-cmd="${p.id}"
                aria-pressed="${p.id === period}"
              >${p.label}</button>
            `
          ).join('')}
        </div>
      </div>
      <div class="panel-body">
        <div class="chart-box chart-box--lg" id="ticker-price-chart"></div>
      </div>
    </section>

    <div class="split-60-40">
      <section class="panel" aria-label="Business summary">
        <div class="panel-header">
          <h2 class="panel-title">Business Overview</h2>
          <span class="panel-meta">${esc(snap.sector || 'N/A')}</span>
        </div>
        <div class="panel-body">
          <p class="business-summary">${esc(snap.summary || 'No business description available.')}</p>
        </div>
      </section>

      <section class="panel" id="ticker-ratios-panel" aria-label="Valuation and financial ratios">
        <div class="panel-header">
          <h2 class="panel-title">Financial Ratios &amp; Stats</h2>
          <span class="panel-meta">USD</span>
        </div>
        <div class="panel-body">
          <div class="ratio-list">
            ${ratioEntries
              .map(
                ([k, v]) => `
                  <div class="ratio-row">
                    <span class="ratio-key">${esc(k)}</span>
                    <span class="ratio-val">${esc(v)}</span>
                  </div>
                `
              )
              .join('')}
          </div>
        </div>
      </section>
    </div>
  `;
}

function renderFinancials(dossier, stmtKey) {
  const flat = flattenStatement(stmtKey, dossier.statements);
  const pillsHtml = STATEMENTS.map(
    (s) => `
      <button
        type="button"
        class="pill ${s.id === stmtKey ? 'is-active' : ''}"
        data-cmd="${s.cmd}"
        aria-pressed="${s.id === stmtKey}"
      >${s.label}</button>
    `
  ).join('');

  if (!flat) {
    return `
      <div class="pill-bar">${pillsHtml}</div>
      <div class="panel">
        <div class="state-box">
          <div class="state-title">Statement unavailable</div>
          <div class="state-desc">No annual filing data returned for this statement.</div>
        </div>
      </div>
    `;
  }

  const rowsHtml = flat.rows
    .map((r) => {
      if (r.is_category_header) {
        return `
          <tr class="row-total" data-stmt-header="1">
            <td colspan="${flat.columns.length + 1}">${esc(r.label)}</td>
          </tr>
        `;
      }
      if (r.is_sub_header) {
        return `
          <tr class="row-subtotal" data-stmt-header="1">
            <td colspan="${flat.columns.length + 1}" class="tone-accent">${esc(r.label)}</td>
          </tr>
        `;
      }
      const cls = r.is_major_total ? 'row-total' : r.is_summary ? 'row-subtotal' : '';
      return `
        <tr class="${cls}" data-row-label="${esc(String(r.label).toLowerCase())}">
          <td>${esc(r.label)}</td>
          ${(r.values || []).map((v) => `<td class="col-right">${esc(v)}</td>`).join('')}
        </tr>
      `;
    })
    .join('');

  return `
    <div class="view-actions">
      <div class="pill-bar" role="group" aria-label="Financial statement selector">${pillsHtml}</div>
      <input
        type="search"
        name="statement_filter"
        autocomplete="off"
        class="inline-filter"
        id="stmt-row-filter"
        placeholder="Filter line items…"
        aria-label="Filter financial statement line items"
      />
    </div>
    <section class="panel" aria-label="Annual financial statement in USD">
      <div class="panel-header">
        <h2 class="panel-title">${esc(STATEMENTS.find((s) => s.id === stmtKey)?.label || 'Financial Statement')}</h2>
        <span class="panel-meta">3Y Annual · USD</span>
      </div>
      <div class="panel-body panel-body--flush">
        <div class="table-wrap">
          <table class="data-table data-table--compact" id="stmt-table">
            <thead>
              <tr>
                <th scope="col">Line Item</th>
                ${flat.columns.map((c) => `<th scope="col" class="col-right">${esc(c)}</th>`).join('')}
              </tr>
            </thead>
            <tbody>${rowsHtml}</tbody>
          </table>
        </div>
      </div>
    </section>
  `;
}

function renderMetrics(dossier) {
  const hist = dossier.historical_metrics || {};
  const entries = Object.entries(hist);
  if (!entries.length) {
    return `
      <div class="panel">
        <div class="state-box">
          <div class="state-title">No historical quarterly metrics</div>
          <div class="state-desc">Quarterly financial history is unavailable for this ticker.</div>
        </div>
      </div>
    `;
  }

  return `
    <div class="metric-charts-grid">
      ${entries
        .map(([name, m], idx) => {
          const pts = m.data || [];
          const latestRaw = pts.length ? Number(pts[pts.length - 1].value) : NaN;
          const latestVal = m.is_pct ? latestRaw * 100 : latestRaw;
          const yoy = m.stats?.avg_change;
          const yoyBadge =
            yoy != null && Number.isFinite(Number(yoy))
              ? `<span class="badge ${yoy >= 0 ? 'badge--pos' : 'badge--neg'}">YoY ${yoy >= 0 ? '+' : ''}${(Number(yoy) * 100).toFixed(1)}%</span>`
              : '';
          return `
            <article class="metric-chart-card">
              <div class="metric-chart-head">
                <h2 class="metric-chart-title">${esc(name)}</h2>
                <div class="panel-meta">
                  ${yoyBadge}
                  <span class="metric-chart-latest">${formatMetricVal(latestVal, m.is_pct)}</span>
                </div>
              </div>
              <div class="metric-chart-canvas" data-metric-idx="${idx}"></div>
            </article>
          `;
        })
        .join('')}
    </div>
  `;
}

function renderDcf(dossier) {
  const dcf = dossier.dcf;
  if (!dcf || !dcf.available) {
    return `
      <section class="panel">
        <div class="state-box">
          <div class="state-title">DCF Model Unavailable</div>
          <div class="state-desc">${esc(dcf?.error || 'Free Cash Flow or share count is unavailable for this security.')}</div>
          <button type="button" class="chip chip--primary" data-cmd="dcf edit">Enter custom FCF via wizard</button>
        </div>
      </section>
    `;
  }

  const inp = dcf.inputs || {};
  const upside = Number(dcf.upside_pct);
  const upsideValid = Number.isFinite(upside);
  const verdictBadge = upsideValid
    ? `<span class="badge ${upside >= 0 ? 'badge--pos' : 'badge--neg'}">${esc(dcf.upside_formatted)} ${upside >= 0 ? 'Upside' : 'Downside'}</span>`
    : '<span class="badge badge--neutral">N/A</span>';

  return `
    <section class="panel" aria-label="DCF assumptions">
      <div class="panel-header">
        <h2 class="panel-title">5-Year DCF Assumptions</h2>
        <span class="panel-meta">Click any chip to override in terminal</span>
      </div>
      <div class="panel-body">
        <div class="dcf-assumptions">
          <button type="button" class="chip" data-prefill="dcf fcf ${esc(inp.fcf_base_m)}">
            Base FCF: <strong>${esc(inp.fcf_base_formatted)}</strong>
          </button>
          <button type="button" class="chip" data-prefill="dcf growth ${esc(inp.growth_rate)}">
            5Y Growth: <strong>${esc(inp.growth_rate)}%</strong>
          </button>
          <button type="button" class="chip" data-prefill="dcf wacc ${esc(inp.discount_rate)}">
            WACC: <strong>${esc(inp.discount_rate)}%</strong>
          </button>
          <button type="button" class="chip" data-prefill="dcf terminal ${esc(inp.terminal_growth_rate)}">
            Terminal Growth: <strong>${esc(inp.terminal_growth_rate)}%</strong>
          </button>
          <button type="button" class="chip chip--primary" data-cmd="dcf edit">Edit via wizard</button>
        </div>
      </div>
    </section>

    <div class="split-60-40">
      <section class="panel" aria-label="5-year free cash flow projections">
        <div class="panel-header">
          <h2 class="panel-title">5-Year Free Cash Flow Projection</h2>
          <span class="panel-meta">Discounted at ${esc(inp.discount_rate)}% WACC</span>
        </div>
        <div class="panel-body panel-body--flush">
          <div class="table-wrap">
            <table class="data-table">
              <thead>
                <tr>
                  <th scope="col">Year</th>
                  <th scope="col" class="col-right">Projected FCF</th>
                  <th scope="col" class="col-right">Present Value</th>
                </tr>
              </thead>
              <tbody>
                ${(dcf.projections || [])
                  .map(
                    (p) => `
                      <tr>
                        <td class="mono">Year ${esc(p.year)}</td>
                        <td class="col-right">${esc(p.fcf_formatted)}</td>
                        <td class="col-right">${esc(p.pv_formatted)}</td>
                      </tr>
                    `
                  )
                  .join('')}
                <tr class="row-subtotal">
                  <td>Sum of PV (Years 1–5)</td>
                  <td class="col-right tone-muted">—</td>
                  <td class="col-right">${esc(dcf.sum_pv_fcf_formatted)}</td>
                </tr>
                <tr class="row-total">
                  <td>Terminal Value (PV)</td>
                  <td class="col-right">${esc(dcf.terminal_value_formatted)}</td>
                  <td class="col-right">${esc(dcf.pv_terminal_value_formatted)}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </section>

      <section class="panel" aria-label="DCF valuation arithmetic">
        <div class="panel-header">
          <h2 class="panel-title">Valuation Arithmetic</h2>
          ${verdictBadge}
        </div>
        <div class="panel-body">
          <div class="dcf-verdict">
            <div>
              <div class="kpi-label">Implied Fair Value / Share</div>
              <div class="dcf-big-price ${upsideValid ? (upside >= 0 ? 'tone-pos' : 'tone-neg') : ''}">
                ${esc(dcf.fair_value_formatted)}
              </div>
              <div class="kpi-sub">Current price: ${esc(dcf.current_price_formatted)}</div>
            </div>
            <div class="ratio-list">
              <div class="ratio-row">
                <span class="ratio-key">PV of 5Y Cash Flows</span>
                <span class="ratio-val">${esc(dcf.sum_pv_fcf_formatted)}</span>
              </div>
              <div class="ratio-row">
                <span class="ratio-key">PV of Terminal Value</span>
                <span class="ratio-val">${esc(dcf.pv_terminal_value_formatted)}</span>
              </div>
              <div class="ratio-row">
                <span class="ratio-key">Enterprise Value</span>
                <span class="ratio-val">${esc(dcf.enterprise_value_formatted)}</span>
              </div>
              <div class="ratio-row">
                <span class="ratio-key">Less: Net Debt (Debt − Cash)</span>
                <span class="ratio-val">${esc(dcf.net_debt_formatted)}</span>
              </div>
              <div class="ratio-row">
                <span class="ratio-key">Implied Equity Value</span>
                <span class="ratio-val">${esc(dcf.equity_value_formatted)}</span>
              </div>
              <div class="ratio-row">
                <span class="ratio-key">Shares Outstanding</span>
                <span class="ratio-val">${esc(dcf.shares_formatted)}</span>
              </div>
            </div>
          </div>
        </div>
      </section>
    </div>
  `;
}

export async function render(container, ctx) {
  const symbol = String(ctx.params.symbol || ctx.state.activeSymbol || 'AAPL').toUpperCase();
  const subtab = ctx.params.subtab || ctx.state.activeSubtab || 'overview';
  const period = ctx.params.period || ctx.state.activePeriod || '1y';
  const stmtKey = ctx.params.statement || 'income';

  // Detect standalone DCF result returned by `dcf growth 12 wacc 9` or wizard
  const dataIsDcf = ctx.data && !ctx.data.snapshot && ('available' in ctx.data || 'projections' in ctx.data);
  const dcfOverride = ctx.params.dcf || (dataIsDcf ? ctx.data : null);

  let dossier = null;
  if (ctx.data && ctx.data.snapshot && ctx.data.symbol === symbol) {
    dossier = ctx.data;
  } else if (ctx.state.lastTickerData && ctx.state.lastTickerData.symbol === symbol) {
    dossier = ctx.state.lastTickerData;
    if (dossier.period !== period && subtab === 'overview') {
      const chartRes = await ctx.api.get(
        `/api/ticker/${encodeURIComponent(symbol)}/chart?period=${encodeURIComponent(period)}`
      );
      dossier = { ...dossier, period, chart_data: chartRes.chart_data || [] };
    }
  } else {
    dossier = await ctx.api.get(
      `/api/ticker/${encodeURIComponent(symbol)}?period=${encodeURIComponent(period)}`
    );
  }

  if (!dossier || dossier.error) {
    container.innerHTML = `
      <div class="panel">
        <div class="state-box">
          <div class="state-title">Ticker not found</div>
          <div class="state-desc">${esc(dossier?.error || `No data found for ${symbol}.`)}</div>
          <button type="button" class="chip chip--accent" data-cmd="market">Return to Market Overview</button>
        </div>
      </div>
    `;
    container.querySelector('[data-cmd]')?.addEventListener('click', () => ctx.runCommand('market'));
    return;
  }

  if (dcfOverride) {
    dossier = { ...dossier, dcf: dcfOverride };
  }

  ctx.state.activeSymbol = dossier.symbol || symbol;
  ctx.state.activeSubtab = subtab;
  ctx.state.activePeriod = period;
  ctx.state.lastTickerData = dossier;
  cacheDcfDefaults(ctx, dossier.dcf);

  const snap = dossier.snapshot || {};
  const m = dossier.metrics || {};
  const chgTone = toneClass(snap.change_pct);
  const fxBadge =
    snap.native_currency && snap.native_currency !== 'USD'
      ? `<span class="badge badge--info">USD (from ${esc(snap.native_currency)})</span>`
      : '';

  let subviewHtml = '';
  if (subtab === 'financials') subviewHtml = renderFinancials(dossier, stmtKey);
  else if (subtab === 'metrics') subviewHtml = renderMetrics(dossier);
  else if (subtab === 'dcf') subviewHtml = renderDcf(dossier);
  else subviewHtml = renderOverview(dossier, period);

  container.innerHTML = `
    <div class="view-stack">
      <header class="ticker-hero">
        <div class="ticker-identity">
          <div class="ticker-name-row">
            <h1 class="view-title">${esc(snap.name || symbol)}</h1>
            <span class="ticker-symbol-badge">${esc(dossier.symbol)}</span>
            ${fxBadge}
          </div>
          <div class="ticker-meta-row">
            <span>${esc(snap.exchange || 'N/A')}</span>
            <span>·</span>
            <span>${esc(snap.sector || 'N/A')}</span>
            ${snap.industry && snap.industry !== 'N/A' ? `<span>·</span><span>${esc(snap.industry)}</span>` : ''}
          </div>
        </div>
        <div class="ticker-price-block">
          <div class="ticker-price">${esc(snap.price_formatted || m.current_price || '—')}</div>
          <div class="ticker-change ${chgTone}">
            <span>${esc(snap.change_formatted || '0.00')}</span>
            <span>(${esc(snap.change_pct_formatted || '0.00%')})</span>
          </div>
          <div class="view-actions">
            <button type="button" class="chip" data-cmd="compare add ${esc(dossier.symbol)}">+ Compare</button>
            <button type="button" class="chip chip--accent" data-cmd="dcf edit">DCF Wizard</button>
          </div>
        </div>
      </header>

      <section class="kpi-grid" aria-label="Key financial metrics">
        <div class="kpi-card">
          <span class="kpi-label">Market Cap</span>
          <span class="kpi-value">${esc(m.market_cap || 'N/A')}</span>
        </div>
        <div class="kpi-card">
          <span class="kpi-label">FCF Yield</span>
          <span class="kpi-value">${esc(m.fcf_yield || 'N/A')}</span>
        </div>
        <div class="kpi-card">
          <span class="kpi-label">Current Price (USD)</span>
          <span class="kpi-value">${esc(m.current_price || snap.price_formatted || 'N/A')}</span>
        </div>
        <div class="kpi-card">
          <span class="kpi-label">Trailing P/E</span>
          <span class="kpi-value">${esc(m.pe_ratio || 'N/A')}</span>
        </div>
      </section>

      <nav class="pill-bar" aria-label="Ticker research sections">
        ${SUBTABS.map(
          (t) => `
            <button
              type="button"
              class="pill ${t.id === subtab ? 'is-active' : ''}"
              data-cmd="${t.cmd}"
              aria-pressed="${t.id === subtab}"
            >${t.label}</button>
          `
        ).join('')}
      </nav>

      ${subviewHtml}
    </div>
  `;

  // Post-mount charts and filters
  if (subtab === 'overview') {
    const chartEl = container.querySelector('#ticker-price-chart');
    if (chartEl) {
      ctx.charts.renderPriceChart(chartEl, dossier.chart_data || []);
    }
    if (ctx.params.section === 'ratios') {
      container.querySelector('#ticker-ratios-panel')?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    }
  } else if (subtab === 'metrics') {
    const entries = Object.entries(dossier.historical_metrics || {});
    entries.forEach(([name, metric], idx) => {
      const el = container.querySelector(`[data-metric-idx="${idx}"]`);
      if (!el) return;
      const pts = metric.data || [];
      const labels = pts.map((p) => p.date);
      const values = pts.map((p) => (metric.is_pct ? Number(p.value) * 100 : Number(p.value)));
      ctx.charts.renderMetricBarChart(el, labels, values, name, Boolean(metric.is_pct));
    });
  } else if (subtab === 'financials') {
    const filterInput = container.querySelector('#stmt-row-filter');
    const tbody = container.querySelector('#stmt-table tbody');
    if (filterInput && tbody) {
      filterInput.addEventListener('input', () => {
        const q = filterInput.value.trim().toLowerCase();
        for (const tr of tbody.querySelectorAll('tr')) {
          if (tr.dataset.stmtHeader) {
            tr.hidden = Boolean(q);
            continue;
          }
          const lbl = tr.dataset.rowLabel || '';
          tr.hidden = Boolean(q) && !lbl.includes(q);
        }
      });
    }
  }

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
}

export function getHints(ctx) {
  const sym = ctx.state.activeSymbol || 'AAPL';
  const sub = ctx.state.activeSubtab || 'overview';
  if (sub === 'financials') {
    return [
      { cmd: 'income', label: 'Income' },
      { cmd: 'balance', label: 'Balance' },
      { cmd: 'cashflow', label: 'Cash Flow' },
      { cmd: 'metrics', label: 'Metrics' },
      { cmd: 'dcf', label: 'DCF' },
    ];
  }
  if (sub === 'dcf') {
    return [
      { cmd: 'dcf edit', label: 'DCF wizard' },
      { cmd: 'dcf growth 12 wacc 9', label: '12% / 9% WACC' },
      { cmd: 'overview', label: 'Overview' },
      { cmd: 'financials', label: 'Financials' },
    ];
  }
  return [
    { cmd: 'income', label: 'Income' },
    { cmd: 'metrics', label: 'Metrics' },
    { cmd: 'dcf', label: 'DCF' },
    { cmd: '5y', label: '5Y Chart' },
    { cmd: `compare add ${sym}`, label: `+ Compare ${sym}` },
  ];
}
