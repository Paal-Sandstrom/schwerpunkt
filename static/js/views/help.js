/* ==========================================================================
   Interactive Command Guide (`help`)
   Grouped by intent; every example command executes immediately on click.
   ========================================================================== */

const COMMAND_GROUPS = [
  {
    title: 'Explore Markets',
    meta: 'Global benchmarks',
    items: [
      { cmd: 'market', desc: 'Market overview, sector heatmap, movers & calendar' },
      { cmd: 'sp500', desc: 'S&P 500 constituents, weights & annual growth' },
      { cmd: 'nasdaq', desc: 'Nasdaq 100 technology benchmark' },
      { cmd: 'dow', desc: 'Dow Jones Industrial Average 30' },
      { cmd: 'nikkei', desc: 'Nikkei 225 Japanese equities' },
      { cmd: 'omx', desc: 'OMX Stockholm 30 Nordic leaders' },
    ],
  },
  {
    title: 'Research Stocks',
    meta: 'Implicit active ticker context',
    items: [
      { cmd: 'AAPL', desc: 'Open Apple Inc. dossier (no nav prefix needed)' },
      { cmd: '7203.T', desc: 'Toyota Motor (Tokyo · auto-converted to USD)' },
      { cmd: 'VOLV-B.ST', desc: 'AB Volvo (Stockholm · auto-converted to USD)' },
      { cmd: 'income', desc: 'Income statement (3Y annual USD)' },
      { cmd: 'balance', desc: 'Balance sheet (Assets, Liabilities, Equity)' },
      { cmd: 'cashflow', desc: 'Cash flow statement (Operating, Investing, Financing)' },
      { cmd: 'metrics', desc: 'Quarterly revenue, income, FCF & margin charts' },
      { cmd: 'dcf', desc: '5-year DCF valuation model' },
      { cmd: '5y', desc: 'Switch active chart timeframe (1mo, 3mo, 6mo, ytd, 1y, 5y, max)' },
    ],
  },
  {
    title: 'Screen & Compare',
    meta: 'Live Yahoo + local fallback',
    items: [
      { cmd: 'screen japan pe<15 yield>2', desc: 'One-line screener with country & metric bounds' },
      { cmd: 'screen us sector:tech roe>20', desc: 'Filter US tech stocks by return on equity' },
      { cmd: 'compare AAPL MSFT NVDA', desc: 'Side-by-side multi-ticker comparison matrix' },
      { cmd: 'compare add GOOGL', desc: 'Add a ticker to the active comparison set' },
      { cmd: 'price AAPL', desc: 'Instant live price & daily change in terminal' },
      { cmd: 'pe MSFT', desc: 'Instant trailing & forward P/E in terminal' },
      { cmd: 'revenue 2024 AAPL', desc: 'Fuzzy financial line-item lookup by year' },
      { cmd: 'export', desc: 'Download active screener, compare, or index table as CSV' },
    ],
  },
  {
    title: 'Guided Wizards',
    meta: 'Step-by-step in bottom dock',
    items: [
      { cmd: 'screen', desc: 'Interactive screener: Country → Sector → Cap → Filters' },
      { cmd: 'dcf edit', desc: 'Interactive 5Y DCF: Base FCF → Growth → WACC → Terminal' },
      { cmd: 'dcf growth 12 wacc 9', desc: 'Inline DCF override without opening wizard' },
      { cmd: 'compare', desc: 'Interactive ticker & metric-preset picker' },
    ],
  },
  {
    title: 'Appearance & Utility',
    meta: 'Workspace controls',
    items: [
      { cmd: 'theme dark', desc: 'Obsidian Dark terminal palette (default)' },
      { cmd: 'theme light', desc: 'Editorial Paper light theme' },
      { cmd: 'clear', desc: 'Clear command log history drawer' },
    ],
  },
];

const SHORTCUTS = [
  { keys: '/', desc: 'Focus command dock from anywhere' },
  { keys: '↑ / ↓', desc: 'Cycle previous commands or autocomplete items' },
  { keys: 'Tab', desc: 'Complete highlighted suggestion' },
  { keys: 'Enter', desc: 'Run command or submit wizard step (Enter skips optional steps)' },
  { keys: 'Ctrl + L', desc: 'Expand or collapse command output log drawer' },
  { keys: 'Esc', desc: 'Close autocomplete popover or cancel active wizard' },
];

function esc(val) {
  return String(val ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;');
}

export async function render(container, ctx) {
  container.innerHTML = `
    <div class="view-stack">
      <header class="view-header">
        <div>
          <h1 class="view-title">Command Guide</h1>
          <p class="view-subtitle">Type any command in the bottom dock, or click an example below to execute it immediately.</p>
        </div>
        <div class="view-actions">
          <button type="button" class="chip chip--primary" data-cmd="market">Market Overview</button>
          <button type="button" class="chip" data-cmd="screen">Screener Wizard</button>
        </div>
      </header>

      <div class="help-grid">
        ${COMMAND_GROUPS.map(
          (group) => `
            <section class="panel">
              <div class="panel-header">
                <h2 class="panel-title">${esc(group.title)}</h2>
                <span class="panel-meta">${esc(group.meta)}</span>
              </div>
              <div class="panel-body panel-body--flush">
                <div class="help-list">
                  ${group.items
                    .map(
                      (item) => `
                        <button
                          type="button"
                          class="help-item"
                          data-cmd="${esc(item.cmd)}"
                          aria-label="Run command ${esc(item.cmd)}: ${esc(item.desc)}"
                        >
                          <span class="help-cmd">${esc(item.cmd)}</span>
                          <span class="help-desc">${esc(item.desc)}</span>
                        </button>
                      `
                    )
                    .join('')}
                </div>
              </div>
            </section>
          `
        ).join('')}

        <section class="panel">
          <div class="panel-header">
            <h2 class="panel-title">Keyboard Shortcuts</h2>
            <span class="panel-meta">Global dock bindings</span>
          </div>
          <div class="panel-body panel-body--flush">
            <div class="help-list">
              ${SHORTCUTS.map(
                (s) => `
                  <div class="help-item">
                    <span class="kbd">${esc(s.keys)}</span>
                    <span class="help-desc">${esc(s.desc)}</span>
                  </div>
                `
              ).join('')}
            </div>
          </div>
        </section>
      </div>
    </div>
  `;

  const root = container.firstElementChild;
  root?.addEventListener('click', (e) => {
    const target = e.target.closest('[data-cmd]');
    if (target) ctx.runCommand(target.dataset.cmd);
  });
}

export function getHints() {
  return [
    { cmd: 'market', label: 'Market' },
    { cmd: 'AAPL', label: 'Apple' },
    { cmd: 'screen', label: 'Screener wizard' },
    { cmd: 'compare AAPL MSFT NVDA', label: 'Compare' },
    { cmd: 'theme light', label: 'Light theme' },
  ];
}
