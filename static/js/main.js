/* ==========================================================================
   Schwerpunkt Application Shell & Command Dispatcher
   Central state, theme manager, view loader, API helpers & wizard bridge
   ========================================================================== */

import * as charts from './charts.js';
import { createTerminal } from './terminal.js';
import { createWizard } from './wizard.js';

const THEME_KEY = 'schwerpunkt_theme';
const COMPARE_TICKERS_KEY = 'schwerpunkt_compare_tickers';
const COMPARE_METRICS_KEY = 'schwerpunkt_compare_metrics';

function loadStorageJson(key, fallback) {
  try {
    const raw = localStorage.getItem(key);
    return raw ? JSON.parse(raw) : fallback;
  } catch {
    return fallback;
  }
}

function saveStorageJson(key, value) {
  try {
    localStorage.setItem(key, JSON.stringify(value));
  } catch {
    // Ignore storage quota errors
  }
}

const state = {
  theme: document.documentElement.getAttribute('data-theme') || 'dark',
  activeView: 'market',
  activeSymbol: null,
  activeIndex: 'sp500',
  activeSubtab: 'overview',
  activePeriod: '1y',
  compareTickers: loadStorageJson(COMPARE_TICKERS_KEY, ['AAPL', 'MSFT', 'NVDA']),
  compareMetrics: loadStorageJson(COMPARE_METRICS_KEY, null),
  lastScreenerData: null,
  lastScreenerFilters: null,
  lastTickerData: null,
  lastDcf: null,
  exportPayload: null,
};

const api = {
  async get(url) {
    const res = await fetch(url, { headers: { Accept: 'application/json' } });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || `Request failed (${res.status})`);
    return data;
  },
  async post(url, body = {}) {
    const res = await fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
      body: JSON.stringify(body),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || `Request failed (${res.status})`);
    return data;
  },
};

function persistCompare() {
  saveStorageJson(COMPARE_TICKERS_KEY, state.compareTickers);
  saveStorageJson(COMPARE_METRICS_KEY, state.compareMetrics);
}

function csvCell(v) {
  const s = v == null ? '' : String(v);
  return /[",\n]/.test(s) ? `"${s.replaceAll('"', '""')}"` : s;
}

function exportCsv(filename, headers, rows) {
  const lines = [headers.map(csvCell).join(',')];
  for (const r of rows) lines.push(r.map(csvCell).join(','));
  const blob = new Blob([lines.join('\n')], { type: 'text/csv;charset=utf-8;' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename.endsWith('.csv') ? filename : `${filename}.csv`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

function exportActiveViewCsv() {
  if (state.exportPayload && state.exportPayload.rows?.length) {
    const { filename, headers, rows } = state.exportPayload;
    exportCsv(filename, headers, rows);
    terminal.log(`Exported ${rows.length} rows to ${filename}`, 'result');
    terminal.showToast(`Exported ${rows.length} rows to ${filename}`);
    return;
  }

  // Fallback: scrape visible data table if view didn't set explicit exportPayload
  const table = workspaceEl.querySelector('.data-table');
  if (table) {
    const headers = Array.from(table.querySelectorAll('thead th')).map((th) => th.textContent.trim());
    const rows = Array.from(table.querySelectorAll('tbody tr')).map((tr) =>
      Array.from(tr.querySelectorAll('td')).map((td) => td.textContent.trim())
    );
    if (rows.length) {
      const name = `schwerpunkt_${state.activeView}.csv`;
      exportCsv(name, headers, rows);
      terminal.log(`Exported ${rows.length} rows to ${name}`, 'result');
      terminal.showToast(`Exported ${rows.length} rows to ${name}`);
      return;
    }
  }

  terminal.log('Nothing to export in the current view.', 'error');
  terminal.showToast('Nothing to export in the current view.', 'error');
}

const workspaceEl = document.getElementById('workspace');
const breadcrumbEl = document.getElementById('status-breadcrumb');
const themeToggleBtn = document.getElementById('theme-toggle-btn');
const themeToggleLabel = document.getElementById('theme-toggle-label');
const brandHomeBtn = document.getElementById('brand-home-btn');
const helpTriggerBtn = document.getElementById('help-trigger-btn');

const viewCache = new Map();
let activeViewModule = null;
let lastCtx = null;

const themeColorMeta = document.querySelector('meta[name="theme-color"]');

function syncThemeColorMeta(theme) {
  if (themeColorMeta) {
    themeColorMeta.setAttribute('content', theme === 'light' ? '#F6F4EF' : '#0B0E14');
  }
}

function escapeHtml(str) {
  return String(str ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;');
}

function setTheme(nextTheme) {
  const theme = nextTheme === 'light' || nextTheme === 'dark'
    ? nextTheme
    : state.theme === 'dark' ? 'light' : 'dark';

  state.theme = theme;
  // Suppress transitions for one frame to avoid color smearing (better-motion)
  document.documentElement.classList.add('theme-switching');
  document.documentElement.setAttribute('data-theme', theme);
  syncThemeColorMeta(theme);
  void document.documentElement.offsetHeight;
  requestAnimationFrame(() => {
    document.documentElement.classList.remove('theme-switching');
  });

  themeToggleLabel.textContent = theme.toUpperCase();
  try {
    localStorage.setItem(THEME_KEY, theme);
  } catch {
    // Ignore storage errors
  }

  charts.refreshTheme();
  window.dispatchEvent(new CustomEvent('schwerpunkt:theme', { detail: { theme } }));
}

function updateChrome() {
  const view = state.activeView;
  let crumb = view.toUpperCase();
  let badge = '';

  if (view === 'ticker' && state.activeSymbol) {
    crumb = `${state.activeSymbol} / ${state.activeSubtab.toUpperCase()}`;
    badge = state.activeSymbol;
  } else if (view === 'indices') {
    crumb = `INDICES / ${(state.activeIndex || 'sp500').toUpperCase()}`;
    badge = (state.activeIndex || 'sp500').toUpperCase();
  } else if (view === 'screener') {
    crumb = 'SCREENER';
    badge = 'SCREEN';
  } else if (view === 'compare') {
    crumb = 'COMPARE';
    badge = state.compareTickers.length ? `${state.compareTickers.length} TICKERS` : 'COMPARE';
  }

  breadcrumbEl.textContent = crumb;
  terminal.setContextBadge(badge);
}

function restoreViewHints() {
  terminal.setPromptMode({ isWizard: false });
  if (activeViewModule && typeof activeViewModule.getHints === 'function' && lastCtx) {
    terminal.setHints(activeViewModule.getHints(lastCtx));
  } else {
    terminal.setHints([
      { cmd: 'AAPL', label: 'Apple' },
      { cmd: 'screen', label: 'Screener wizard' },
      { cmd: 'compare', label: 'Compare' },
      { cmd: 'help', label: 'Commands' },
    ]);
  }
}

async function loadView(viewName, params = {}, data = null) {
  const safeName = ['market', 'ticker', 'indices', 'screener', 'compare', 'help'].includes(viewName)
    ? viewName
    : 'market';

  state.activeView = safeName;
  state.exportPayload = null;

  if (safeName === 'ticker') {
    if (params.symbol) state.activeSymbol = String(params.symbol).toUpperCase();
    state.activeSubtab = params.subtab || 'overview';
    if (params.period) state.activePeriod = params.period;
  } else if (safeName === 'indices' && params.index) {
    state.activeIndex = params.index;
  } else if (safeName === 'compare' && Array.isArray(params.tickers) && params.tickers.length) {
    state.compareTickers = params.tickers.map((t) => String(t).toUpperCase());
    if (params.metrics !== undefined) state.compareMetrics = params.metrics;
    persistCompare();
  } else if (safeName === 'screener') {
    if (params.filters) state.lastScreenerFilters = params.filters;
    if (data) state.lastScreenerData = data;
  }

  updateChrome();
  charts.destroyAllCharts();

  workspaceEl.innerHTML = `
    <div class="view-stack">
      <div class="skeleton skeleton-line" style="width: 240px; height: 24px;"></div>
      <div class="skeleton skeleton-chart"></div>
    </div>
  `;

  try {
    let mod = viewCache.get(safeName);
    if (!mod) {
      mod = await import(`./views/${safeName}.js`);
      viewCache.set(safeName, mod);
    }
    activeViewModule = mod;

    const ctx = {
      params,
      data,
      runCommand,
      prefillCommand: (cmd) => terminal.prefill(cmd),
      state,
      charts,
      api,
      persistCompare,
      exportCsv,
      log: (text, type) => terminal.log(text, type),
    };
    lastCtx = ctx;

    workspaceEl.innerHTML = '';
    await mod.render(workspaceEl, ctx);
    window.scrollTo({ top: 0, behavior: 'instant' });
    updateChrome();
    if (!wizard.isActive()) restoreViewHints();
  } catch (err) {
    workspaceEl.innerHTML = `
      <div class="state-box">
        <div class="state-title">Unable to render ${escapeHtml(safeName)} view</div>
        <div class="state-desc">${escapeHtml(err.message || 'Unexpected error')}</div>
      </div>
    `;
    terminal.log(`View error (${safeName}): ${err.message}`, 'error');
    terminal.showToast(err.message || 'Error loading view', 'error');
  }
}

async function handleWizardComplete(finished) {
  restoreViewHints();
  terminal.hideToast();

  if (finished.id === 'screen') {
    const { country, sector, cap, metrics } = finished.answers;
    const tokens = ['screen'];
    if (country) tokens.push(country.toLowerCase());
    if (sector) tokens.push(sector.toLowerCase());
    if (cap) tokens.push(`cap:${cap.toLowerCase()}`);
    if (metrics) tokens.push(metrics);

    // If user skipped all steps, run default broad screen via /api/screener
    if (tokens.length === 1) {
      terminal.log('Running broad market screen…', 'info');
      try {
        const res = await api.post('/api/screener', {});
        state.lastScreenerFilters = res.filters || {};
        state.lastScreenerData = res;
        await loadView('screener', { filters: state.lastScreenerFilters }, res);
      } catch (err) {
        terminal.log(err.message, 'error');
        terminal.showToast(err.message, 'error');
      }
      return;
    }

    await runCommand(tokens.join(' '));
    return;
  }

  if (finished.id === 'dcf') {
    const symbol = finished.meta.symbol;
    const d = finished.meta.defaults;
    const parseNum = (raw, fallback) => {
      if (!raw) return fallback;
      const n = Number(String(raw).replace(/[$,%\s]/g, ''));
      return Number.isFinite(n) ? n : fallback;
    };

    const payload = {
      fcf_base: parseNum(finished.answers.fcf_base, d.fcf_base),
      growth_rate: parseNum(finished.answers.growth_rate, d.growth_rate),
      discount_rate: parseNum(finished.answers.discount_rate, d.discount_rate),
      terminal_growth_rate: parseNum(finished.answers.terminal_growth_rate, d.terminal_growth_rate),
    };

    terminal.showToast(`Recalculating DCF for ${symbol}…`);
    try {
      const dcfResult = await api.post(`/api/ticker/${encodeURIComponent(symbol)}/dcf`, payload);
      state.lastDcf = dcfResult;
      if (state.lastTickerData && state.lastTickerData.symbol === symbol) {
        state.lastTickerData.dcf = dcfResult;
      }
      terminal.hideToast();
      await loadView('ticker', { symbol, subtab: 'dcf', dcf: dcfResult }, state.lastTickerData);
      terminal.log(`DCF updated for ${symbol}`, 'result');
    } catch (err) {
      terminal.log(err.message, 'error');
      terminal.showToast(err.message, 'error');
    }
    return;
  }

  if (finished.id === 'compare') {
    const rawTickers = finished.answers.tickers;
    const tickers = rawTickers
      ? rawTickers.split(/[\s,]+/).map((t) => t.trim().toUpperCase()).filter(Boolean)
      : state.compareTickers;

    const metricChoice = (finished.answers.metrics || '').toLowerCase();
    const metricPresets = {
      valuation: ['trailingPE', 'forwardPE', 'priceToBook', 'priceToSalesTrailing12Months', 'enterpriseToEbitda'],
      profitability: ['profitMargins', 'operatingMargins', 'returnOnEquity', 'returnOnAssets'],
      growth: ['revenueGrowth', 'earningsGrowth', 'dividendYield', 'payoutRatio'],
    };
    const metrics = metricPresets[metricChoice] || null;

    if (!tickers.length) {
      terminal.showToast('Provide at least one ticker to compare.', 'error');
      return;
    }

    state.compareTickers = tickers;
    state.compareMetrics = metrics;
    persistCompare();
    await loadView('compare', { tickers, metrics });
  }
}

const terminal = createTerminal({
  onCommand: (cmd) => runCommand(cmd),
  onWizardInput: (val) => wizard.submit(val),
  isWizardActive: () => wizard.isActive(),
  onCancelWizard: () => wizard.cancel(),
});

const wizard = createWizard({
  log: (text, type) => terminal.log(text, type),
  onStepChange: ({ step, stepIndex, totalSteps }) => {
    terminal.setPromptMode({
      isWizard: true,
      badge: step.badge,
      placeholder: step.prompt,
    });
    terminal.showToast(`Step ${stepIndex + 1}/${totalSteps} — ${step.prompt} (Esc to cancel)`, 'wizard');
    terminal.setHints(step.chips || [], {
      isWizard: true,
      onChipClick: (chip) => wizard.submit(chip.value),
    });
    terminal.focus();
  },
  onComplete: handleWizardComplete,
  onCancel: () => {
    terminal.hideToast();
    restoreViewHints();
  },
});

export async function runCommand(rawCmd, opts = {}) {
  const cmd = String(rawCmd || '').trim();
  if (!cmd) return;

  if (wizard.isActive()) wizard.cancel(true);
  if (!opts.silent) terminal.log(cmd, 'cmd');

  const lower = cmd.toLowerCase();

  // Instant client-side commands
  if (lower === 'clear' || lower === 'cls') {
    terminal.clearLog();
    return;
  }

  if (lower === 'theme' || lower === 'theme dark' || lower === 'theme light') {
    const target = lower === 'theme dark' ? 'dark' : lower === 'theme light' ? 'light' : null;
    setTheme(target);
    terminal.log(`Theme set to ${state.theme}`, 'info');
    terminal.showToast(`Theme switched to ${state.theme}`);
    return;
  }

  if (lower === 'export' || lower === 'csv' || lower === 'export csv') {
    exportActiveViewCsv();
    return;
  }

  if (lower === 'help' || lower === '?') {
    terminal.hideToast();
    await loadView('help');
    return;
  }

  // Delegate all domain commands to backend parser
  try {
    const res = await api.post('/api/command', {
      command: cmd,
      context: {
        activeView: state.activeView,
        activeSymbol: state.activeSymbol,
        activeIndex: state.activeIndex,
        activeSubtab: state.activeSubtab,
        activePeriod: state.activePeriod,
        compareTickers: state.compareTickers,
      },
    });

    if (!res || res.ok === false) {
      const msg = res?.error || res?.message || `Unrecognized command: ${cmd}`;
      terminal.log(msg, 'error');
      terminal.showToast(msg, 'error');
      return;
    }

    if (res.action === 'clear') {
      terminal.clearLog();
      return;
    }

    if (res.action === 'theme') {
      setTheme(res.theme || res.params?.theme);
      terminal.log(`Theme set to ${state.theme}`, 'info');
      terminal.showToast(`Theme switched to ${state.theme}`);
      return;
    }

    if (res.action === 'export_csv') {
      exportActiveViewCsv();
      return;
    }

    if (res.action === 'wizard') {
      const wizParams = { ...(res.params || {}) };
      if (res.wizard === 'dcf') {
        wizParams.symbol = wizParams.symbol || state.activeSymbol || 'AAPL';
        const dcfSource = state.lastDcf || state.lastTickerData?.dcf;
        const inp = dcfSource?.inputs || dcfSource;
        if (inp) {
          const fcfVal = inp.fcf_base_m ?? inp.fcf_base;
          if (wizParams.fcf_base == null && fcfVal != null) wizParams.fcf_base = fcfVal;
          if (wizParams.growth_rate == null && inp.growth_rate != null) wizParams.growth_rate = inp.growth_rate;
          if (wizParams.discount_rate == null && inp.discount_rate != null) wizParams.discount_rate = inp.discount_rate;
          if (wizParams.terminal_growth_rate == null && inp.terminal_growth_rate != null) wizParams.terminal_growth_rate = inp.terminal_growth_rate;
        }
      } else if (res.wizard === 'compare') {
        wizParams.tickers = state.compareTickers;
      }
      wizard.start(res.wizard, wizParams);
      return;
    }

    if (res.action === 'view') {
      terminal.hideToast();
      if (res.message) terminal.log(res.message, 'info');
      const viewParams = { ...(res.params || {}) };
      let viewData = res.data ?? null;
      // If backend computed a DCF override directly (`dcf growth 12 wacc 9`), keep dossier intact
      if (res.view === 'ticker' && viewParams.subtab === 'dcf' && viewData?.inputs) {
        state.lastDcf = viewData;
        viewParams.dcf = viewData;
        if (state.lastTickerData && state.lastTickerData.symbol === viewParams.symbol) {
          state.lastTickerData.dcf = viewData;
          viewData = state.lastTickerData;
        } else {
          viewData = null;
        }
      }
      await loadView(res.view, viewParams, viewData);
      return;
    }

    // Inline output / quick quote / financial metric lookup
    const output = res.message || res.answer || res.output || JSON.stringify(res.data || res);
    terminal.log(output, 'result');
    terminal.showToast(output);
    if (String(output).includes('\n')) terminal.openDrawer();
  } catch (err) {
    terminal.log(err.message || 'Command failed', 'error');
    terminal.showToast(err.message || 'Command failed', 'error');
  }
}

// Header chrome triggers route through terminal commands
brandHomeBtn.addEventListener('click', () => runCommand('market'));
helpTriggerBtn.addEventListener('click', () => runCommand('help'));
themeToggleBtn.addEventListener('click', () => {
  runCommand(state.theme === 'dark' ? 'theme light' : 'theme dark');
});

// Boot: initialize theme label and load initial route or Market Overview
function boot() {
  themeToggleLabel.textContent = state.theme.toUpperCase();
  syncThemeColorMeta(state.theme);

  const path = window.location.pathname.replace(/^\/+|\/+$/g, '');
  const hash = window.location.hash.replace(/^#\/?/, '');
  const route = hash || path;

  if (!route) {
    loadView('market');
    return;
  }

  const parts = route.split('/').filter(Boolean);
  const head = parts[0].toLowerCase();
  if (head === 'ticker' && parts[1]) {
    loadView('ticker', { symbol: parts[1].toUpperCase(), subtab: parts[2] || 'overview' });
  } else if (head === 'indices') {
    loadView('indices', { index: parts[1] || 'sp500' });
  } else if (['screener', 'compare', 'help', 'market'].includes(head)) {
    loadView(head);
  } else {
    loadView('market');
  }
}

boot();
