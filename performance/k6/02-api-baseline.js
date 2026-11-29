import { check } from 'k6';
import http from 'k6/http';
import { Trend, Rate } from 'k6/metrics';
import { BASE_URL, getManifest } from './lib/config.js';
import { loginPool, authHeaders } from './lib/auth.js';

const VUS = Number(__ENV.TARGET_VUS || 10);
const DURATION = __ENV.DURATION || '20s';

export const mFacets = new Trend('ep_facets', true);
export const mBrands = new Trend('ep_brands', true);
export const mCatalog = new Trend('ep_catalog_list', true);
export const mSearch = new Trend('ep_catalog_search', true);
export const mDetail = new Trend('ep_product_detail', true);
export const mDiscovery = new Trend('ep_discovery', true);
export const mSmartFit = new Trend('ep_smartfit', true);
export const mUsersMe = new Trend('ep_users_me', true);
export const mCartGet = new Trend('ep_cart_get', true);
export const mOrdersUser = new Trend('ep_orders_user', true);
export const epErrRate = new Rate('ep_error_rate');

export const options = {
  scenarios: {
    warmup: {
      executor: 'constant-vus',
      vus: Math.min(VUS, 10),
      duration: '10s',
      exec: 'runWarmup',
      startTime: '0s',
    },
    measure: {
      executor: 'constant-vus',
      vus: VUS,
      duration: DURATION,
      exec: 'runMeasure',
      startTime: '12s',
    },
  },
};

export function setup() {
  const manifest = getManifest();
  const tokens = loginPool(manifest.perf_usernames, Math.min(50, Math.max(VUS, 10)));
  return { manifest, tokens };
}

function hitEndpoints(data, record) {
  const { manifest, tokens } = data;
  const user = tokens[(__VU - 1) % tokens.length];
  const headers = authHeaders(user.accessToken);
  const pid = manifest.product_ids[(__VU + __ITER) % manifest.product_ids.length];

  const reqs = [
    ['facets', http.get(`${BASE_URL}/api/v1/products/facets`, { tags: { endpoint: 'facets' } }), mFacets],
    ['brands', http.get(`${BASE_URL}/api/v1/brands`, { tags: { endpoint: 'brands' } }), mBrands],
    ['catalog', http.get(`${BASE_URL}/api/v1/products?page=0&size=24`, { tags: { endpoint: 'catalog' } }), mCatalog],
    ['search', http.get(`${BASE_URL}/api/v1/products?search=rtx&page=0&size=24`, { tags: { endpoint: 'search' } }), mSearch],
    ['detail', http.get(`${BASE_URL}/api/v1/products/${pid}`, { tags: { endpoint: 'detail' } }), mDetail],
    ['discovery', http.get(`${BASE_URL}/api/v1/discovery/suggestions?q=think`, { tags: { endpoint: 'discovery' } }), mDiscovery],
    [
      'smartfit',
      http.post(
        `${BASE_URL}/api/v1/smartfit/recommend`,
        JSON.stringify({ budgetMax: 35000000, purpose: 'GAMING', priority: 'PERFORMANCE', limit: 3 }),
        { headers: { 'Content-Type': 'application/json' }, tags: { endpoint: 'smartfit' } }
      ),
      mSmartFit,
    ],
    ['users_me', http.get(`${BASE_URL}/api/v1/users/me`, { headers, tags: { endpoint: 'users_me' } }), mUsersMe],
    ['cart_get', http.get(`${BASE_URL}/api/v1/cart`, { headers, tags: { endpoint: 'cart_get' } }), mCartGet],
    ['orders_user', http.get(`${BASE_URL}/api/v1/orders/user?page=0&size=10`, { headers, tags: { endpoint: 'orders_user' } }), mOrdersUser],
  ];

  for (const [name, res, metric] of reqs) {
    const ok = check(res, { [`${name}_200`]: (r) => r.status === 200 });
    if (record) {
      metric.add(res.timings.duration);
      epErrRate.add(ok ? 0 : 1);
    }
  }
}

export function runWarmup(data) {
  hitEndpoints(data, false);
}

export function runMeasure(data) {
  hitEndpoints(data, true);
}

export function handleSummary(data) {
  const outName = __ENV.OUT_FILE || `results/raw/baseline_${VUS}vu.json`;
  return {
    [outName]: JSON.stringify(data, null, 2),
  };
}
