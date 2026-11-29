import { getManifest } from './lib/config.js';
import { loginPool } from './lib/auth.js';
import { runMixedIteration } from './lib/mixed-scenario.js';

const TARGET_VUS = Number(__ENV.TARGET_VUS || 10);
const DURATION = __ENV.DURATION || '60s';
const THINK_SEC = Number(__ENV.THINK_SEC || 0.2);

export const options = {
  scenarios: {
    warmup: {
      executor: 'constant-vus',
      vus: Math.min(TARGET_VUS, 10),
      duration: '10s',
      exec: 'runWarmup',
      startTime: '0s',
    },
    steady: {
      executor: 'constant-vus',
      vus: TARGET_VUS,
      duration: DURATION,
      exec: 'runSteady',
      startTime: '12s',
    },
  },
  thresholds: {
    http_req_failed: ['rate<0.02'],
    http_req_duration: ['p(95)<500'],
    business_flow_success: ['rate>0.98'],
  },
};

export function setup() {
  const manifest = getManifest();
  const tokens = loginPool(manifest.perf_usernames, Math.min(200, Math.max(TARGET_VUS, 10)));
  return { manifest, tokens };
}

export function runWarmup(data) {
  runMixedIteration(data, THINK_SEC);
}

export function runSteady(data) {
  runMixedIteration(data, THINK_SEC);
}

export function handleSummary(data) {
  const out = __ENV.OUT_FILE || `results/raw/load_${TARGET_VUS}vu.json`;
  return {
    [out]: JSON.stringify(data, null, 2),
  };
}
