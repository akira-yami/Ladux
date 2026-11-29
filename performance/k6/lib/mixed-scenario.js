import { check, sleep } from 'k6';
import http from 'k6/http';
import { Counter, Rate, Trend } from 'k6/metrics';
import { BASE_URL, VNPAY_TMN_CODE, VNPAY_HASH_SECRET } from './config.js';
import { authHeaders } from './auth.js';
import { buildSignedIpnQuery } from './vnpay.js';

export const mFlowSuccess = new Rate('business_flow_success');
export const mCheckoutMs = new Trend('checkout_duration_ms', true);
export const mTimeoutCount = new Counter('timeout_count');
export const mStatus2xx = new Counter('http_status_2xx');
export const mStatus4xx = new Counter('http_status_4xx');
export const mStatus429 = new Counter('http_status_429');
export const mStatus5xx = new Counter('http_status_5xx');
export const mStatusOther = new Counter('http_status_other');

function trackStatus(res) {
  const s = res.status;
  if (s === 0) {
    mTimeoutCount.add(1);
    mStatusOther.add(1);
  } else if (s >= 200 && s < 300) {
    mStatus2xx.add(1);
  } else if (s === 429) {
    mStatus429.add(1);
  } else if (s >= 400 && s < 500) {
    mStatus4xx.add(1);
  } else if (s >= 500) {
    mStatus5xx.add(1);
  } else {
    mStatusOther.add(1);
  }
  return s;
}

export function runMixedIteration(data, thinkTimeSec = 0.25) {
  const { manifest, tokens } = data;
  const roll = Math.random();
  const pid = manifest.product_ids[Math.floor(Math.random() * manifest.product_ids.length)];
  const variantId = manifest.load_variant_ids[Math.floor(Math.random() * manifest.load_variant_ids.length)];
  const hasDedicatedUser = (__VU - 1) < tokens.length;
  const user = tokens[(__VU - 1) % tokens.length];
  const headers = authHeaders(user.accessToken);

  if (roll < 0.65) {
    // 65%: Public storefront browsing (facets, catalog list, detail, search/discovery/smartfit)
    const sub = Math.random();
    if (sub < 0.30) {
      const r1 = http.get(`${BASE_URL}/api/v1/products/facets`, { tags: { flow: 'public_facets' } });
      const r2 = http.get(`${BASE_URL}/api/v1/products?page=${__ITER % 5}&size=24`, { tags: { flow: 'public_catalog' } });
      trackStatus(r1);
      trackStatus(r2);
      const ok = check(r1, { 'facets 200': (r) => r.status === 200 }) && check(r2, { 'catalog 200': (r) => r.status === 200 });
      mFlowSuccess.add(ok ? 1 : 0);
    } else if (sub < 0.60) {
      const r1 = http.get(`${BASE_URL}/api/v1/products/${pid}`, { tags: { flow: 'public_detail' } });
      const r2 = http.get(`${BASE_URL}/api/v1/reviews/product/${pid}?page=0&size=5`, { tags: { flow: 'public_reviews' } });
      trackStatus(r1);
      trackStatus(r2);
      const ok = check(r1, { 'detail 200': (r) => r.status === 200 }) && check(r2, { 'reviews 200': (r) => r.status === 200 });
      mFlowSuccess.add(ok ? 1 : 0);
    } else if (sub < 0.85) {
      const terms = ['rtx', 'thinkpad', 'macbook', 'oled', 'ryzen'];
      const q = terms[__ITER % terms.length];
      const r1 = http.get(`${BASE_URL}/api/v1/discovery/suggestions?q=${q}`, { tags: { flow: 'public_discovery' } });
      const r2 = http.get(`${BASE_URL}/api/v1/products?search=${q}&page=0&size=24`, { tags: { flow: 'public_search' } });
      trackStatus(r1);
      trackStatus(r2);
      const ok = check(r1, { 'discovery 200': (r) => r.status === 200 }) && check(r2, { 'search 200': (r) => r.status === 200 });
      mFlowSuccess.add(ok ? 1 : 0);
    } else {
      const r = http.post(
        `${BASE_URL}/api/v1/smartfit/recommend`,
        JSON.stringify({ budgetMax: 35000000, purpose: 'PROGRAMMING', priority: 'PERFORMANCE', minRamGb: 16, minSsdGb: 512, limit: 3 }),
        { headers: { 'Content-Type': 'application/json' }, tags: { flow: 'public_smartfit' } }
      );
      trackStatus(r);
      mFlowSuccess.add(check(r, { 'smartfit 200': (res) => res.status === 200 }) ? 1 : 0);
    }
  } else if (roll < 0.85 || !hasDedicatedUser) {
    // 20% (plus overflow VUs > 200): Authenticated reads (users/me, cart, orders, notifications)
    const r1 = http.get(`${BASE_URL}/api/v1/users/me`, { headers, tags: { flow: 'auth_me' } });
    const r2 = http.get(`${BASE_URL}/api/v1/orders/user?page=0&size=10`, { headers, tags: { flow: 'auth_orders' } });
    const r3 = http.get(`${BASE_URL}/api/v1/notifications/unread-count`, { headers, tags: { flow: 'auth_notifs' } });
    trackStatus(r1);
    trackStatus(r2);
    trackStatus(r3);
    const ok =
      check(r1, { 'me 200': (r) => r.status === 200 }) &&
      check(r2, { 'orders 200': (r) => r.status === 200 }) &&
      check(r3, { 'notifs 200': (r) => r.status === 200 });
    mFlowSuccess.add(ok ? 1 : 0);
  } else if (roll < 0.95) {
    // 10%: Cart add/get + coupon preview
    const rAdd = http.post(
      `${BASE_URL}/api/v1/cart/items`,
      JSON.stringify({ productId: variantId, quantity: 1 }),
      { headers, tags: { flow: 'cart_add' } }
    );
    const rCart = http.get(`${BASE_URL}/api/v1/cart`, { headers, tags: { flow: 'cart_get' } });
    const rCpn = http.post(
      `${BASE_URL}/api/v1/coupons/apply`,
      JSON.stringify({ code: manifest.coupons.load_5pct }),
      { headers, tags: { flow: 'coupon_apply' } }
    );
    trackStatus(rAdd);
    trackStatus(rCart);
    trackStatus(rCpn);
    const ok =
      check(rAdd, { 'cart add ok': (r) => r.status === 200 || r.status === 201 }) &&
      check(rCart, { 'cart get 200': (r) => r.status === 200 }) &&
      check(rCpn, { 'coupon 200': (r) => r.status === 200 });
    mFlowSuccess.add(ok ? 1 : 0);
  } else {
    // 5%: Full Checkout transaction (clear cart -> add -> order -> VNPay IPN or COD cancel)
    const rClr = http.del(`${BASE_URL}/api/v1/cart`, null, { headers, tags: { flow: 'checkout_clear' } });
    trackStatus(rClr);
    const rAdd = http.post(
      `${BASE_URL}/api/v1/cart/items`,
      JSON.stringify({ productId: variantId, quantity: 1 }),
      { headers, tags: { flow: 'checkout_add' } }
    );
    trackStatus(rAdd);
    const useVnpay = (__ITER % 2) === 0;
    const rOrder = http.post(
      `${BASE_URL}/api/v1/orders`,
      JSON.stringify({
        paymentProvider: useVnpay ? 'VNPAY' : 'COD',
        shippingAddress: {
          receiverName: 'Load Test Customer',
          phone: '0901000001',
          street: '100 Nguyen Hue',
          ward: 'Ben Nghe',
          district: 'Quan 1',
          city: 'TP Ho Chi Minh',
        },
        expectedAmount: 20030000,
      }),
      { headers, tags: { flow: 'checkout_create' } }
    );
    trackStatus(rOrder);
    mCheckoutMs.add(rOrder.timings.duration);

    let ok = rOrder.status === 201;
    if (ok) {
      const order = rOrder.json();
      ok = Math.abs(Number(order.finalAmount) - 20030000) < 0.01 && order.status === 'PENDING';
      if (useVnpay) {
        const rPay = http.post(
          `${BASE_URL}/api/v1/payments`,
          JSON.stringify({ orderId: order.id, provider: 'VNPAY' }),
          { headers, tags: { flow: 'checkout_pay' } }
        );
        trackStatus(rPay);
        if (rPay.status === 201) {
          const pay = rPay.json();
          const txnNo = `${String(Date.now()).slice(-9)}${String(__VU % 1000).padStart(3, '0')}${String(__ITER % 1000).padStart(3, '0')}`;
          const q = buildSignedIpnQuery(pay.merchantTxnRef, Number(pay.amount), txnNo, VNPAY_TMN_CODE, VNPAY_HASH_SECRET, '00');
          const rIpn = http.get(`${BASE_URL}/api/v1/payments/vnpay-webhook?${q}`, { tags: { flow: 'checkout_ipn' } });
          trackStatus(rIpn);
          ok = ok && rIpn.status === 200 && rIpn.json().RspCode === '00';
        } else {
          ok = false;
        }
      } else {
        const rCan = http.del(`${BASE_URL}/api/v1/orders/${order.id}`, null, { headers, tags: { flow: 'checkout_cancel' } });
        trackStatus(rCan);
        ok = ok && (rCan.status === 200 || rCan.status === 204);
      }
    }
    check(rOrder, { 'checkout transaction ok': () => ok });
    mFlowSuccess.add(ok ? 1 : 0);
  }

  if (thinkTimeSec > 0) {
    sleep(thinkTimeSec);
  }
}
