/* ==========================================================================
   Schwerpunkt Charting Wrapper
   TradingView Lightweight Charts v4 (theme-aware) + SVG Metric Bar Charts
   ========================================================================== */

const activeCharts = new Set();

function readThemePalette() {
  const cs = getComputedStyle(document.documentElement);
  const get = (v, fallback) => cs.getPropertyValue(v).trim() || fallback;
  return {
    bg: get('--bg-surface', '#121721'),
    text: get('--text-secondary', '#9EABBD'),
    grid: get('--chart-grid', 'rgba(50, 63, 86, 0.42)'),
    border: get('--border-subtle', '#232C3D'),
    line: get('--chart-line', '#6BA6FF'),
    areaTop: get('--chart-area-top', 'rgba(107, 166, 255, 0.28)'),
    areaBottom: get('--chart-area-bottom', 'rgba(107, 166, 255, 0.01)'),
    crosshair: get('--chart-crosshair', '#5B6B82'),
    pos: get('--pos', '#2DD49A'),
    neg: get('--neg', '#F87171'),
    bar: get('--chart-bar', '#3B82F6'),
    fontMono: get('--font-mono', 'monospace'),
  };
}

function normalizeTime(raw) {
  if (!raw) return null;
  if (typeof raw === 'number') return raw;
  const str = String(raw).slice(0, 10);
  return /^\d{4}-\d{2}-\d{2}$/.test(str) ? str : null;
}

function dedupeAndSort(points) {
  const byTime = new Map();
  for (const p of points) {
    if (p && p.time != null) byTime.set(p.time, p);
  }
  return Array.from(byTime.values()).sort((a, b) =>
    String(a.time).localeCompare(String(b.time))
  );
}

function baseChartOptions(palette, width, height) {
  return {
    width: Math.max(200, Math.floor(width)),
    height: Math.max(160, Math.floor(height)),
    layout: {
      background: { type: 'solid', color: 'transparent' },
      textColor: palette.text,
      fontFamily: palette.fontMono,
      fontSize: 11,
      attributionLogo: false,
    },
    grid: {
      vertLines: { color: palette.grid },
      horzLines: { color: palette.grid },
    },
    crosshair: {
      vertLine: { color: palette.crosshair, labelBackgroundColor: palette.border },
      horzLine: { color: palette.crosshair, labelBackgroundColor: palette.border },
    },
    rightPriceScale: {
      borderColor: palette.border,
      scaleMargins: { top: 0.1, bottom: 0.12 },
    },
    timeScale: {
      borderColor: palette.border,
      timeVisible: false,
      fixLeftEdge: true,
      fixRightEdge: true,
    },
    handleScroll: { mouseWheel: true, pressedMouseMove: true },
    handleScale: { mouseWheel: true, pinch: true },
  };
}

function createManagedChart(container, buildSeries) {
  if (!container) return null;
  if (!window.LightweightCharts) {
    container.innerHTML = '<div class="state-box"><div class="state-desc">Chart library unavailable.</div></div>';
    return null;
  }

  container.innerHTML = '';
  const palette = readThemePalette();
  const rect = container.getBoundingClientRect();
  const height = rect.height || container.clientHeight || 260;
  const width = rect.width || container.clientWidth || 480;

  const chart = window.LightweightCharts.createChart(
    container,
    baseChartOptions(palette, width, height)
  );
  const seriesRefs = buildSeries(chart, palette);
  chart.timeScale().fitContent();

  const ro = new ResizeObserver((entries) => {
    for (const entry of entries) {
      const w = Math.floor(entry.contentRect.width);
      const h = Math.floor(entry.contentRect.height);
      if (w > 40 && h > 40) {
        chart.applyOptions({ width: w, height: h });
        chart.timeScale().fitContent();
      }
    }
  });
  ro.observe(container);

  const entry = {
    chart,
    ro,
    retheme() {
      const p = readThemePalette();
      chart.applyOptions({
        layout: { textColor: p.text },
        grid: {
          vertLines: { color: p.grid },
          horzLines: { color: p.grid },
        },
        crosshair: {
          vertLine: { color: p.crosshair, labelBackgroundColor: p.border },
          horzLine: { color: p.crosshair, labelBackgroundColor: p.border },
        },
        rightPriceScale: { borderColor: p.border },
        timeScale: { borderColor: p.border },
      });
      if (seriesRefs.area) {
        seriesRefs.area.applyOptions({
          lineColor: seriesRefs.useTrendColor ? seriesRefs.trendColor(p) : p.line,
          topColor: p.areaTop,
          bottomColor: p.areaBottom,
        });
      }
      if (seriesRefs.candles) {
        seriesRefs.candles.applyOptions({
          upColor: p.pos,
          downColor: p.neg,
          borderUpColor: p.pos,
          borderDownColor: p.neg,
          wickUpColor: p.pos,
          wickDownColor: p.neg,
        });
      }
    },
    destroy() {
      ro.disconnect();
      chart.remove();
    },
  };

  activeCharts.add(entry);
  return entry;
}

export function renderAreaChart(container, data, options = {}) {
  const points = dedupeAndSort(
    (data || [])
      .map((d) => ({
        time: normalizeTime(d.time ?? d.date),
        value: Number(d.value ?? d.close),
      }))
      .filter((d) => d.time && Number.isFinite(d.value))
  );

  if (!points.length) {
    if (container) {
      container.innerHTML = '<div class="state-box"><div class="state-desc">No chart data available.</div></div>';
    }
    return null;
  }

  const isUp = points[points.length - 1].value >= points[0].value;
  return createManagedChart(container, (chart, palette) => {
    const trendColor = (p) => (isUp ? p.pos : p.neg);
    const useTrendColor = Boolean(options.trendColor);
    const area = chart.addAreaSeries({
      lineColor: useTrendColor ? trendColor(palette) : palette.line,
      topColor: palette.areaTop,
      bottomColor: palette.areaBottom,
      lineWidth: 2,
      priceLineVisible: false,
      lastValueVisible: true,
    });
    area.setData(points);
    return { area, useTrendColor, trendColor };
  });
}

export function renderPriceChart(container, data, options = {}) {
  const rows = dedupeAndSort(
    (data || [])
      .map((d) => {
        const time = normalizeTime(d.time ?? d.date);
        const close = Number(d.close ?? d.value);
        const open = Number(d.open ?? close);
        const high = Number(d.high ?? Math.max(open, close));
        const low = Number(d.low ?? Math.min(open, close));
        const volume = Number(d.volume ?? 0);
        return { time, open, high, low, close, volume };
      })
      .filter((d) => d.time && Number.isFinite(d.close))
  );

  if (!rows.length) {
    if (container) {
      container.innerHTML = '<div class="state-box"><div class="state-desc">No price history available.</div></div>';
    }
    return null;
  }

  const hasVolume = rows.some((r) => r.volume > 0);
  const useCandles = options.style === 'candles';

  return createManagedChart(container, (chart, palette) => {
    const refs = {};

    if (useCandles) {
      const candles = chart.addCandlestickSeries({
        upColor: palette.pos,
        downColor: palette.neg,
        borderUpColor: palette.pos,
        borderDownColor: palette.neg,
        wickUpColor: palette.pos,
        wickDownColor: palette.neg,
      });
      candles.setData(rows);
      refs.candles = candles;
    } else {
      const area = chart.addAreaSeries({
        lineColor: palette.line,
        topColor: palette.areaTop,
        bottomColor: palette.areaBottom,
        lineWidth: 2,
        priceLineVisible: true,
        lastValueVisible: true,
      });
      area.setData(rows.map((r) => ({ time: r.time, value: r.close })));
      refs.area = area;
    }

    if (hasVolume) {
      const vol = chart.addHistogramSeries({
        priceFormat: { type: 'volume' },
        priceScaleId: '',
        color: 'rgba(107, 166, 255, 0.22)',
      });
      vol.priceScale().applyOptions({
        scaleMargins: { top: 0.82, bottom: 0 },
      });
      vol.setData(
        rows.map((r) => ({
          time: r.time,
          value: r.volume,
          color: r.close >= r.open ? 'rgba(45, 212, 154, 0.24)' : 'rgba(248, 113, 113, 0.24)',
        }))
      );
      refs.volume = vol;
    }

    return refs;
  });
}

function formatBarVal(val, isPct) {
  if (!Number.isFinite(val)) return '—';
  if (isPct) return `${val.toFixed(1)}%`;
  const abs = Math.abs(val);
  const sign = val < 0 ? '-' : '';
  if (abs >= 1e12) return `${sign}$${(abs / 1e12).toFixed(2)}T`;
  if (abs >= 1e9) return `${sign}$${(abs / 1e9).toFixed(1)}B`;
  if (abs >= 1e6) return `${sign}$${(abs / 1e6).toFixed(1)}M`;
  if (abs >= 1e3) return `${sign}$${(abs / 1e3).toFixed(1)}K`;
  return `${sign}${abs.toFixed(2)}`;
}

export function renderMetricBarChart(container, labels, values, label = '', isPct = false) {
  if (!container) return;
  const pairs = (labels || [])
    .map((lbl, i) => ({ lbl: String(lbl), val: Number((values || [])[i]) }))
    .filter((p) => Number.isFinite(p.val));

  if (!pairs.length) {
    container.innerHTML = '<div class="state-box"><div class="state-desc">No historical data</div></div>';
    return;
  }

  const width = 420;
  const height = 190;
  const padTop = 26;
  const padBottom = 28;
  const padX = 14;
  const plotW = width - padX * 2;
  const plotH = height - padTop - padBottom;

  const pctScale = isPct && pairs.every((p) => Math.abs(p.val) <= 2) ? 100 : 1;
  const scaled = pairs.map((p) => ({ lbl: p.lbl, val: p.val * pctScale }));

  const maxVal = Math.max(0, ...scaled.map((p) => p.val));
  const minVal = Math.min(0, ...scaled.map((p) => p.val));
  const span = maxVal - minVal || 1;
  const zeroY = padTop + (maxVal / span) * plotH;

  const slotW = plotW / scaled.length;
  const barW = Math.min(54, Math.max(18, slotW * 0.56));

  const barsSvg = scaled
    .map((p, idx) => {
      const cx = padX + slotW * idx + slotW / 2;
      const x = cx - barW / 2;
      const barH = Math.max(2, (Math.abs(p.val) / span) * plotH);
      const y = p.val >= 0 ? zeroY - barH : zeroY;
      const valY = p.val >= 0 ? y - 6 : y + barH + 12;
      const fill = p.val >= 0 ? 'var(--chart-bar)' : 'var(--neg)';
      const formatted = formatBarVal(p.val, isPct);

      return `
        <g>
          <title>${p.lbl}${label ? ' · ' + label : ''}: ${formatted}</title>
          <rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${barW.toFixed(1)}" height="${barH.toFixed(1)}" rx="3" fill="${fill}" />
          <text x="${cx.toFixed(1)}" y="${valY.toFixed(1)}" text-anchor="middle" fill="var(--text-primary)" font-family="var(--font-mono)" font-size="10.5" font-weight="600">${formatted}</text>
          <text x="${cx.toFixed(1)}" y="${(height - 8).toFixed(1)}" text-anchor="middle" fill="var(--text-muted)" font-family="var(--font-mono)" font-size="10.5">${p.lbl}</text>
        </g>
      `;
    })
    .join('');

  container.innerHTML = `
    <svg viewBox="0 0 ${width} ${height}" width="100%" height="100%" role="img" aria-label="${label || 'Historical metric chart'}" preserveAspectRatio="xMidYMid meet">
      <line x1="${padX}" y1="${zeroY.toFixed(1)}" x2="${width - padX}" y2="${zeroY.toFixed(1)}" stroke="var(--border-strong)" stroke-width="1" />
      ${barsSvg}
    </svg>
  `;
}

export function refreshTheme() {
  for (const entry of activeCharts) {
    entry.retheme();
  }
}

export function destroyAllCharts() {
  for (const entry of activeCharts) {
    entry.destroy();
  }
  activeCharts.clear();
}
