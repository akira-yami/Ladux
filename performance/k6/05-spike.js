import { getManifest } from './lib/config.js';
import { loginPool } from './lib/auth.js';
import { runMixedIteration } from './lib/mixed-scenario.js';

export const options = {
  setupTimeout: '120s',
  stages: [
    { duration: '30s', target: 10 },
    { duration: '10s', target: 250 },
    { duration: '45s', target: 250 },
    { duration: '10s', target: 10 },
    { duration: '60s', target: 10 },
  ],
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
    'results/raw/spike_summary.json': JSON.stringify(data, null, 2),
  };
}
