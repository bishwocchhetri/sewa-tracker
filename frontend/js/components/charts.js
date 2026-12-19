// Chart.js loader and themed chart helpers. Chart.js is bundled locally (no CDN).
import { getTheme, getLang, formatDigits } from '../i18n.js';

let loadingPromise = null;

export function loadChartJs() {
  if (window.Chart) return Promise.resolve(window.Chart);
  if (loadingPromise) return loadingPromise;
  loadingPromise = new Promise((resolve, reject) => {
    const existing = document.querySelector('script[data-chartjs]');
    if (existing) {
      existing.addEventListener('load', () => resolve(window.Chart));
      existing.addEventListener('error', () => reject(new Error('Chart.js failed to load')));
      return;
    }
    const script = document.createElement('script');
    script.src = '/assets/chart.umd.min.js';
    script.defer = true;
    script.dataset.chartjs = 'true';
    script.onload = () => resolve(window.Chart);
    script.onerror = () => { loadingPromise = null; reject(new Error('Chart.js failed to load')); };
    document.head.appendChild(script);
  });
  return loadingPromise;
}

export function chartPalette() {
  const styles = getComputedStyle(document.documentElement);
  const v = (name) => styles.getPropertyValue(name).trim();
  const dark = getTheme() === 'dark';
  return {
    text: v('--text-muted') || '#475569',
    grid: dark ? 'rgba(148,163,184,0.16)' : 'rgba(15,23,42,0.08)',
    primary: v('--primary') || '#1d4ed8',
    colors: dark
      ? ['#7aa2ff', '#c4b5fd', '#5eead4', '#fcd34d', '#86efac', '#fca5a5', '#93c5fd', '#f0abfc', '#fdba74', '#94a3b8']
      : ['#1d4ed8', '#7c3aed', '#0d9488', '#d97706', '#16a34a', '#dc2626', '#2563eb', '#c026d3', '#ea580c', '#64748b'],
  };
}

export function baseOptions(palette) {
  return {
    responsive: true,
    maintainAspectRatio: false,
    animation: window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches ? false : { duration: 350 },
    plugins: {
      legend: { position: 'bottom', labels: { color: palette.text, boxWidth: 12, boxHeight: 12, usePointStyle: true, font: { size: 11 } } },
      tooltip: {
        backgroundColor: getTheme() === 'dark' ? '#1e293b' : '#0f172a',
        titleColor: '#fff', bodyColor: '#e2e8f0', padding: 10, cornerRadius: 8, displayColors: true,
        callbacks: { label: (ctx) => ` ${ctx.label || ctx.dataset.label || ''}: ${formatDigits(ctx.parsed.y ?? ctx.parsed ?? ctx.raw ?? '')}` },
      },
    },
    scales: {
      x: { ticks: { color: palette.text, font: { size: 11 }, maxRotation: 35 }, grid: { display: false }, border: { color: palette.grid } },
      y: { beginAtZero: true, ticks: { color: palette.text, precision: 0, font: { size: 11 }, callback: (value) => formatDigits(value) }, grid: { color: palette.grid }, border: { display: false } },
    },
  };
}

/**
 * Render a chart into an existing canvas. Destroys any previous instance attached to that canvas.
 * kind: 'bar' | 'doughnut' | 'line'
 */
export async function renderChart(canvas, { kind, labels, datasets, horizontal = false, showLegend = true }) {
  if (!canvas) return null;
  const Chart = await loadChartJs();
  const previous = Chart.getChart ? Chart.getChart(canvas) : null;
  if (previous) previous.destroy();
  const palette = chartPalette();
  const options = baseOptions(palette);
  let type = kind;
  let data;
  if (kind === 'doughnut') {
    type = 'doughnut';
    data = { labels, datasets: [{ data: datasets[0].data, backgroundColor: palette.colors, borderColor: getTheme() === 'dark' ? '#121c31' : '#ffffff', borderWidth: 2 }] };
    options.scales = {};
    options.cutout = '62%';
    options.plugins.legend.position = 'bottom';
  } else {
    data = {
      labels,
      datasets: datasets.map((ds, index) => ({
        label: ds.label || '',
        data: ds.data,
        backgroundColor: kind === 'line' ? 'transparent' : (index === 0 ? palette.primary : palette.colors[(index + 1) % palette.colors.length]),
        borderColor: kind === 'line' ? palette.primary : (index === 0 ? palette.primary : palette.colors[(index + 1) % palette.colors.length]),
        borderWidth: kind === 'line' ? 2.5 : 0,
        borderRadius: kind === 'bar' ? 6 : 0,
        maxBarThickness: 34,
        tension: 0.35,
        fill: false,
        pointRadius: 3,
        pointBackgroundColor: palette.primary,
      })),
    };
    if (kind === 'line') {
      options.scales.y.ticks.precision = 0;
    }
    if (horizontal) {
      options.indexAxis = 'y';
      options.scales.x.beginAtZero = true;
      options.scales.y.grid.display = false;
      options.plugins.legend.display = false;
    }
    if (!showLegend) options.plugins.legend.display = false;
  }
  return new Chart(canvas, { type, data, options });
}
