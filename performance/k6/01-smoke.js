import { check, group } from 'k6';
import http from 'k6/http';
import { Rate, Trend } from 'k6/metrics';
import { BASE_URL, VNPAY_TMN_CODE, VNPAY_HASH_SECRET, getManifest } from './lib/config.js';
import { loginPool, authHeaders } from './lib/auth.js';
import { checkCatalogPage, checkProductDetail, checkOrderCreateMath, checkVNPayIpnSuccess } from './lib/checks.js';
import { buildSignedIpnQuery } from './lib/vnpay.js';

export const businessFlowSuccess = new Rate('business_flow_success');
export const checkoutLatency = new Trend('checkout_duration', true);

export const options = {
  vus: 2,
  duration: '30s',
  thresholds: {
    http_req_failed: ['rate<0.01'],
    http_req_duration: ['p(95)<500'],
    business_flow_success: ['rate>0.99'],
  },
};

export function setup() {
  const manifest = getManifest();
  const tokens = loginPool(manifest.perf_usernames, 4);
  return { manifest, tokens };
}

export default function (data) {
  const { manifest, tokens } = data;
  const user = tokens[(__VU - 1) % tokens.length];
  const headers = authHeaders(user.accessToken);
  const prodId = manifest.product_ids[__ITER % manifest.product_ids.length];
  const variantId = manifest.load_variant_ids[(__VU + __ITER) % manifest.load_variant_ids.length];

  let ok = true;

  group('Public Storefront Browse', function () {
    const rFacets = http.get(`${BASE_URL}/api/v1/products/facets`);
    const rCat = http.get(`${BASE_URL}/api/v1/products?page=0&size=24`);
    const rDetail = http.get(`${BASE_URL}/api/v1/products/${prodId}`);
    const rSmartFit = http.post(
      `${BASE_URL}/api/v1/smartfit/recommend`,
      JSON.stringify({ budgetMax: 35000000, purpose: 'PROGRAMMING', priority: 'PERFORMANCE', minRamGb: 16, minSsdGb: 512, limit: 3 }),
      { headers: { 'Content-Type': 'application/json' } }
    );
    ok =
      check(rFacets, { 'facets 200': (r) => r.status === 200 }) &&
      checkCatalogPage(rCat, 'smoke_products') &&
      checkProductDetail(rDetail, prodId) &&
      check(rSmartFit, { 'smartfit 200': (r) => r.status === 200 }) &&
      ok;
  });

  group('Authenticated Cart & COD Checkout + Cancel', function () {
    http.del(`${BASE_URL}/api/v1/cart`, null, { headers });
    const rAdd = http.post(
      `${BASE_URL}/api/v1/cart/items`,
      JSON.stringify({ productId: variantId, quantity: 1 }),
      { headers }
    );
    const rCoupon = http.post(
      `${BASE_URL}/api/v1/coupons/apply`,
      JSON.stringify({ code: manifest.coupons.load_5pct }),
      { headers }
    );
    const rOrder = http.post(
      `${BASE_URL}/api/v1/orders`,
      JSON.stringify({
        couponCode: manifest.coupons.load_5pct,
        paymentProvider: 'COD',
        shippingAddress: {
          receiverName: 'Smoke User',
          phone: '0901000001',
          street: '100 Nguyen Hue',
          ward: 'Ben Nghe',
          district: 'Quan 1',
          city: 'TP Ho Chi Minh',
        },
        expectedAmount: 19030000,
      }),
      { headers }
    );
    checkoutLatency.add(rOrder.timings.duration);
    const orderOk = checkOrderCreateMath(rOrder, 30000);
    ok = check(rAdd, { 'cart add 200/201': (r) => r.status === 200 || r.status === 201 }) &&
         check(rCoupon, { 'coupon apply 200': (r) => r.status === 200 }) &&
         orderOk && ok;

    if (rOrder.status === 201) {
      const orderId = rOrder.json().id;
      const rCancel = http.del(`${BASE_URL}/api/v1/orders/${orderId}`, null, { headers });
      ok = check(rCancel, { 'order cancel 200/204': (r) => r.status === 200 || r.status === 204 }) && ok;
    }
  });

  group('VNPay Checkout + Signed IPN Webhook', function () {
    const rAdd = http.post(
      `${BASE_URL}/api/v1/cart/items`,
      JSON.stringify({ productId: variantId, quantity: 1 }),
      { headers }
    );
    const rOrder = http.post(
      `${BASE_URL}/api/v1/orders`,
      JSON.stringify({
        paymentProvider: 'VNPAY',
        shippingAddress: {
          receiverName: 'Smoke VNPay',
          phone: '0901000002',
          street: '200 Le Loi',
          ward: 'Ben Thanh',
          district: 'Quan 1',
          city: 'TP Ho Chi Minh',
        },
        expectedAmount: 20030000,
      }),
      { headers }
    );
    ok = check(rAdd, { 'vnpay cart add': (r) => r.status === 200 || r.status === 201 }) &&
         checkOrderCreateMath(rOrder, 30000) && ok;

    if (rOrder.status === 201) {
      const order = rOrder.json();
      const rPay = http.post(
        `${BASE_URL}/api/v1/payments`,
        JSON.stringify({ orderId: order.id, provider: 'VNPAY' }),
        { headers }
      );
      ok = check(rPay, { 'payment create 201': (r) => r.status === 201 }) && ok;
      if (rPay.status === 201) {
        const pay = rPay.json();
        const txnNo = `${String(Date.now()).slice(-10)}${String(__VU).padStart(2, '0')}${String(__ITER % 1000).padStart(3, '0')}`;
        const query = buildSignedIpnQuery(pay.merchantTxnRef, Number(pay.amount), txnNo, VNPAY_TMN_CODE, VNPAY_HASH_SECRET, '00');
        const rIpn = http.get(`${BASE_URL}/api/v1/payments/vnpay-webhook?${query}`);
        ok = checkVNPayIpnSuccess(rIpn) && ok;

        const rVerifyOrder = http.get(`${BASE_URL}/api/v1/orders/${order.id}`, { headers });
        ok = check(rVerifyOrder, {
          'order became CONFIRMED after IPN': (r) => r.status === 200 && r.json().status === 'CONFIRMED',
        }) && ok;
      }
    }
  });

  businessFlowSuccess.add(ok ? 1 : 0);
}

export function handleSummary(data) {
  return {
    'results/raw/smoke_summary.json': JSON.stringify(data, null, 2),
  };
}
