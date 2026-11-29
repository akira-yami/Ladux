import { getManifest } from './lib/config.js';
import { loginPool } from './lib/auth.js';
import { runMixedIteration } from './lib/mixed-scenario.js';

const DURATION = __ENV.SOAK_DURATION || '10m';
const VUS = Number(__ENV.SOAK_VUS || 50);

export const options = {
  setupTimeout: '120s',
  stages: [
    { duration: '15s', target: VUS },
    { duration: DURATION, target: VUS },
    { duration: '15s', target: 0 },
  ],
  thresholds: {
    http_req_failed: ['rate<0.02'],
    http_req_duration: ['p(95)<500'],
    business_flow_success: ['rate>0.98'],
  },
};

export function setup() {
  const manifest = getManifest();
  const tokens = loginPool(manifest.perf_usernames, VUS);
  return { manifest, tokens };
}

export default function (data) {
  runMixedIteration(data, 0.25);
}

export function handleSummary(data) {
  return {
    'results/raw/soak_summary.json': JSON.stringify(data, null, 2),
  };
}
