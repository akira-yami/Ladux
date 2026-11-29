import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(__dirname, '..');
const LH_DIR = path.join(ROOT, 'results', 'lighthouse');
const RAW_DIR = path.join(ROOT, 'results', 'raw');
const CHROME_PATH = process.env.CHROME_PATH || 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe';
const BASE_WEB_URL = process.env.BASE_WEB_URL || 'http://localhost:5173';

fs.mkdirSync(LH_DIR, { recursive: true });
fs.mkdirSync(RAW_DIR, { recursive: true });

const ROUTES = [
  { name: 'home', path: '/' },
  { name: 'products', path: '/products' },
  { name: 'product_detail', path: '/products/1' },
  { name: 'smartfit', path: '/smartfit' },
];
const PRESETS = ['desktop', 'mobile'];
const RUNS = Number(process.env.LH_RUNS || 3);

function median(arr) {
  const s = [...arr].sort((a, b) => a - b);
  const mid = Math.floor(s.length / 2);
  return s.length % 2 !== 0 ? s[mid] : (s[mid - 1] + s[mid]) / 2;
}

function runSingle(route, preset, runIdx) {
  const outBase = path.join(LH_DIR, `${route.name}_${preset}_run${runIdx}`);
  const quote = (s) => (process.platform === 'win32' ? `"${s}"` : s);
  const args = [
    '--yes',
    'lighthouse',
    `${BASE_WEB_URL}${route.path}`,
    '--output=json',
    '--output=html',
    quote(`--output-path=${outBase}`),
    quote('--chrome-flags=--headless=new --no-sandbox --disable-gpu'),
    '--only-categories=performance,accessibility,best-practices,seo',
    '--quiet',
  ];
  if (preset === 'desktop') {
    args.push('--preset=desktop');
  }

  const res = spawnSync(process.platform === 'win32' ? 'npx.cmd' : 'npx', args, {
    stdio: 'pipe',
    encoding: 'utf-8',
    shell: process.platform === 'win32',
    env: { ...process.env, CHROME_PATH },
    timeout: 120_000,
  });

  const jsonPath = `${outBase}.report.json`;
  if (!fs.existsSync(jsonPath)) {
    throw new Error(`Lighthouse failed for ${route.name} (${preset}) run ${runIdx}: ${res.stderr || res.stdout}`);
  }
  const report = JSON.parse(fs.readFileSync(jsonPath, 'utf-8'));
  const audits = report.audits;
  const cats = report.categories;
  const networkItems = audits['network-requests']?.details?.items || [];
  const totalBytes = networkItems.reduce((acc, it) => acc + (it.transferSize || 0), 0);
  const failedReqs = networkItems.filter((it) => it.statusCode >= 400).map((it) => ({
    url: it.url,
    statusCode: it.statusCode,
  }));

  return {
    performance_score: Math.round((cats.performance?.score || 0) * 100),
    accessibility_score: Math.round((cats.accessibility?.score || 0) * 100),
    best_practices_score: Math.round((cats['best-practices']?.score || 0) * 100),
    seo_score: Math.round((cats.seo?.score || 0) * 100),
    fcp_ms: Math.round(audits['first-contentful-paint']?.numericValue || 0),
    lcp_ms: Math.round(audits['largest-contentful-paint']?.numericValue || 0),
    tbt_ms: Math.round(audits['total-blocking-time']?.numericValue || 0),
    cls: Number((audits['cumulative-layout-shift']?.numericValue || 0).toFixed(4)),
    ttfb_ms: Math.round(audits['server-response-time']?.numericValue || 0),
    speed_index_ms: Math.round(audits['speed-index']?.numericValue || 0),
    network_request_count: networkItems.length,
    total_transfer_kb: Number((totalBytes / 1024).toFixed(1)),
    failed_requests: failedReqs,
  };
}

const summary = [];
for (const route of ROUTES) {
  for (const preset of PRESETS) {
    const runs = [];
    for (let i = 1; i <= RUNS; i++) {
      console.log(`Running Lighthouse: ${route.name} (${preset}) run ${i}/${RUNS}...`);
      runs.push(runSingle(route, preset, i));
    }
    summary.push({
      route: route.name,
      path: route.path,
      preset,
      runs,
      median: {
        performance_score: median(runs.map((r) => r.performance_score)),
        accessibility_score: median(runs.map((r) => r.accessibility_score)),
        best_practices_score: median(runs.map((r) => r.best_practices_score)),
        seo_score: median(runs.map((r) => r.seo_score)),
        fcp_ms: median(runs.map((r) => r.fcp_ms)),
        lcp_ms: median(runs.map((r) => r.lcp_ms)),
        tbt_ms: median(runs.map((r) => r.tbt_ms)),
        cls: median(runs.map((r) => r.cls)),
        ttfb_ms: median(runs.map((r) => r.ttfb_ms)),
        speed_index_ms: median(runs.map((r) => r.speed_index_ms)),
        network_request_count: median(runs.map((r) => r.network_request_count)),
        total_transfer_kb: median(runs.map((r) => r.total_transfer_kb)),
        failed_requests: runs[0].failed_requests,
      },
    });
  }
}

const outSummary = path.join(RAW_DIR, 'lighthouse_summary.json');
fs.writeFileSync(outSummary, JSON.stringify({ generated_at: new Date().toISOString(), base_url: BASE_WEB_URL, chrome_path: CHROME_PATH, results: summary }, null, 2));
console.log(`Saved Lighthouse summary -> ${outSummary}`);
