/* ==========================================================================
   Schwerpunkt Conversational Multi-Step Wizard Runner
   Supports: screen, dcf, compare inside the Bottom Command Dock
   ========================================================================== */

function buildScreenWizard() {
  return {
    id: 'screen',
    answers: {},
    steps: [
      {
        key: 'country',
        badge: 'screen · country ›',
        prompt: 'Country? (Enter for all markets)',
        chips: [
          { label: 'All', value: '' },
          { label: 'US', value: 'US' },
          { label: 'Japan', value: 'Japan' },
          { label: 'Sweden', value: 'Sweden' },
          { label: 'UK', value: 'UK' },
          { label: 'Germany', value: 'Germany' },
        ],
      },
      {
        key: 'sector',
        badge: 'screen · sector ›',
        prompt: 'Sector? (Enter for all sectors)',
        chips: [
          { label: 'All', value: '' },
          { label: 'Technology', value: 'Technology' },
          { label: 'Healthcare', value: 'Healthcare' },
          { label: 'Financial Services', value: 'Financial Services' },
          { label: 'Industrials', value: 'Industrials' },
          { label: 'Consumer Cyclical', value: 'Consumer Cyclical' },
          { label: 'Energy', value: 'Energy' },
        ],
      },
      {
        key: 'cap',
        badge: 'screen · cap ›',
        prompt: 'Market cap tier? (Enter for all)',
        chips: [
          { label: 'All', value: '' },
          { label: 'Mega (>$200B)', value: 'mega' },
          { label: 'Large ($10B–$200B)', value: 'large' },
          { label: 'Mid ($2B–$10B)', value: 'mid' },
          { label: 'Small (<$2B)', value: 'small' },
        ],
      },
      {
        key: 'metrics',
        badge: 'screen · filters ›',
        prompt: 'Metric filters? e.g. pe<20 roe>15 yield>2 (Enter to run)',
        chips: [
          { label: 'Run now', value: '' },
          { label: 'pe<20', value: 'pe<20' },
          { label: 'roe>15', value: 'roe>15' },
          { label: 'yield>3', value: 'yield>3' },
          { label: 'pe<15 yield>2', value: 'pe<15 yield>2' },
        ],
      },
    ],
  };
}

function buildDcfWizard(params = {}) {
  const symbol = (params.symbol || 'AAPL').toUpperCase();
  const baseFcf = params.fcf_base != null ? Number(params.fcf_base) : null;
  const growth = params.growth_rate != null ? Number(params.growth_rate) : 10;
  const wacc = params.discount_rate != null ? Number(params.discount_rate) : 9;
  const term = params.terminal_growth_rate != null ? Number(params.terminal_growth_rate) : 2.5;

  const fcfLabel = baseFcf != null ? `$${Math.round(baseFcf).toLocaleString()}M` : 'auto';

  return {
    id: 'dcf',
    meta: { symbol, defaults: { fcf_base: baseFcf, growth_rate: growth, discount_rate: wacc, terminal_growth_rate: term } },
    answers: {},
    steps: [
      {
        key: 'fcf_base',
        badge: `dcf ${symbol} · fcf ›`,
        prompt: `Base FCF in $M? [Enter keeps ${fcfLabel}]`,
        chips: [{ label: `Keep (${fcfLabel})`, value: '' }],
      },
      {
        key: 'growth_rate',
        badge: `dcf ${symbol} · growth ›`,
        prompt: `5Y FCF Growth (%)? [Enter keeps ${growth}%]`,
        chips: [
          { label: `Keep (${growth}%)`, value: '' },
          { label: '5%', value: '5' },
          { label: '10%', value: '10' },
          { label: '15%', value: '15' },
          { label: '20%', value: '20' },
        ],
      },
      {
        key: 'discount_rate',
        badge: `dcf ${symbol} · wacc ›`,
        prompt: `Discount Rate / WACC (%)? [Enter keeps ${wacc}%]`,
        chips: [
          { label: `Keep (${wacc}%)`, value: '' },
          { label: '8%', value: '8' },
          { label: '9%', value: '9' },
          { label: '10%', value: '10' },
          { label: '12%', value: '12' },
        ],
      },
      {
        key: 'terminal_growth_rate',
        badge: `dcf ${symbol} · terminal ›`,
        prompt: `Terminal Growth (%)? [Enter keeps ${term}%]`,
        chips: [
          { label: `Keep (${term}%)`, value: '' },
          { label: '2.0%', value: '2' },
          { label: '2.5%', value: '2.5' },
          { label: '3.0%', value: '3' },
        ],
      },
    ],
  };
}

function buildCompareWizard(params = {}) {
  const existing = Array.isArray(params.tickers) && params.tickers.length
    ? params.tickers.join(' ')
    : '';
  return {
    id: 'compare',
    answers: {},
    steps: [
      {
        key: 'tickers',
        badge: 'compare · tickers ›',
        prompt: existing
          ? `Tickers to compare (e.g. AAPL MSFT NVDA)? [Enter keeps ${existing}]`
          : 'Tickers to compare (e.g. AAPL MSFT NVDA)?',
        chips: [
          { label: 'AAPL MSFT NVDA', value: 'AAPL MSFT NVDA' },
          { label: 'AAPL MSFT GOOGL AMZN', value: 'AAPL MSFT GOOGL AMZN' },
          { label: '7203.T 6758.T', value: '7203.T 6758.T' },
          { label: 'VOLV-B.ST ATCO-A.ST', value: 'VOLV-B.ST ATCO-A.ST' },
        ],
      },
      {
        key: 'metrics',
        badge: 'compare · metrics ›',
        prompt: 'Metric set? (Enter for all default metrics)',
        chips: [
          { label: 'Defaults (All)', value: '' },
          { label: 'Valuation', value: 'valuation' },
          { label: 'Profitability', value: 'profitability' },
          { label: 'Growth & Dividends', value: 'growth' },
        ],
      },
    ],
  };
}

export function createWizard({ onStepChange, onComplete, onCancel, log }) {
  let active = null;
  let stepIndex = 0;

  function currentStep() {
    return active ? active.steps[stepIndex] : null;
  }

  function emitStep() {
    const step = currentStep();
    if (!step) return;
    log(`${step.badge} ${step.prompt}`, 'wizard');
    onStepChange({
      active: true,
      wizardId: active.id,
      stepIndex,
      totalSteps: active.steps.length,
      step,
    });
  }

  function start(type, params = {}) {
    if (type === 'screen') active = buildScreenWizard();
    else if (type === 'dcf') active = buildDcfWizard(params);
    else if (type === 'compare') active = buildCompareWizard(params);
    else return false;

    stepIndex = 0;
    emitStep();
    return true;
  }

  function cancel(silent = false) {
    if (!active) return;
    const id = active.id;
    active = null;
    stepIndex = 0;
    if (!silent) log(`Cancelled ${id} wizard.`, 'info');
    onCancel();
  }

  function submit(rawValue) {
    if (!active) return false;
    const step = currentStep();
    const cleaned = String(rawValue ?? '').trim();

    if (cleaned.toLowerCase() === 'cancel' || cleaned.toLowerCase() === 'q') {
      cancel();
      return true;
    }

    active.answers[step.key] = cleaned;
    log(`${step.badge} ${cleaned || '(default / skip)'}`, 'cmd');

    stepIndex += 1;
    if (stepIndex < active.steps.length) {
      emitStep();
      return true;
    }

    const finished = active;
    active = null;
    stepIndex = 0;
    onComplete(finished);
    return true;
  }

  return {
    isActive: () => active !== null,
    getActiveId: () => (active ? active.id : null),
    start,
    submit,
    cancel,
  };
}
