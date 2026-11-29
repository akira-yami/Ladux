import { SharedArray } from 'k6/data';

export const BASE_URL = __ENV.BASE_URL || 'http://localhost:18080';
export const VNPAY_TMN_CODE = __ENV.VNPAY_TMN_CODE || 'PERF_TMN';
export const VNPAY_HASH_SECRET = __ENV.VNPAY_HASH_SECRET || 'PERF_VNPAY_SECRET_KEY_LOCAL_TEST_32B';
export const PERF_USER_PASSWORD = __ENV.PERF_USER_PASSWORD || 'PerfTest@123';
export const ADMIN_USERNAME = __ENV.ADMIN_USERNAME || 'admin';
export const ADMIN_PASSWORD = __ENV.ADMIN_PASSWORD || 'Admin@123';

export const manifestData = new SharedArray('seedManifest', function () {
  return [JSON.parse(open('../../results/raw/seed-manifest.json'))];
});

export function getManifest() {
  return manifestData[0];
}

export const SLO_THRESHOLDS = {
  cached_read_p95_ms: 100,
  uncached_read_p95_ms: 300,
  write_checkout_p95_ms: 500,
  error_rate_max: 0.01,
};
