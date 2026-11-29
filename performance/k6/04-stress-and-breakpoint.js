import { getManifest } from './lib/config.js';
import { loginPool } from './lib/auth.js';
import { runMixedIteration } from './lib/mixed-scenario.js';

export const options = {
  setupTimeout: '120s',
  stages: [
    { duration: '30s', target: 50 },
    { duration: '45s', target: 100 },
    { duration: '45s', target: 200 },
    { duration: '45s', target: 350 },
    { duration: '45s', target: 500 },
    { duration: '45s', target: 750 },
    { duration: '45s', target: 1000 },
    { duration: '20s', target: 0 },
  ],
  thresholds: {
    http_req_failed: [
      { threshold: 'rate<0.25', abortOnFail: true, delayAbortEval: '25s' },
    ],
  },
};

export function setup() {
  const manifest = getManifest();
  const tokens = loginPool(manifest.perf_usernames, 200);
  return { manifest, tokens };
}

export default function (data) {
  runMixedIteration(data, 0.15);
}

export function handleSummary(data) {
  return {
    'results/raw/stress_breakpoint_summary.json': JSON.stringify(data, null, 2),
  };
}
