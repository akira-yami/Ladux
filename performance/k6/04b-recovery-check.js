import { getManifest } from './lib/config.js';
import { loginPool } from './lib/auth.js';
import { runMixedIteration } from './lib/mixed-scenario.js';

export const options = {
  vus: 10,
  duration: '60s',
  thresholds: {
    http_req_failed: ['rate<0.02'],
    http_req_duration: ['p(95)<500'],
    business_flow_success: ['rate>0.98'],
  },
};

export function setup() {
  const manifest = getManifest();
  const tokens = loginPool(manifest.perf_usernames, 10);
  return { manifest, tokens };
}

export default function (data) {
  runMixedIteration(data, 0.2);
}

export function handleSummary(data) {
  return {
    'results/raw/recovery_after_stress.json': JSON.stringify(data, null, 2),
  };
}
