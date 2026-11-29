import { check, sleep } from 'k6';
import http from 'k6/http';
import { Counter } from 'k6/metrics';
import { BASE_URL, VNPAY_TMN_CODE, VNPAY_HASH_SECRET, PERF_USER_PASSWORD, getManifest } from './lib/config.js';
import { loginPool, loginUser, authHeaders } from './lib/auth.js';
import { buildSignedIpnQuery } from './lib/vnpay.js';

export const cStock201 = new Counter('race_stock_201');
export const cStock4xx = new Counter('race_stock_4xx');
export const cStock5xx = new Counter('race_stock_5xx');

export const cCoupon201 = new Counter('race_coupon_201');
export const cCoupon4xx = new Counter('race_coupon_4xx');
export const cCoupon5xx = new Counter('race_coupon_5xx');

export const cPerUser201 = new Counter('race_peruser_201');
export const cPerUserReject = new Counter('race_peruser_reject');
export const cPerUser5xx = new Counter('race_peruser_5xx');

export const cAbbaOk = new Counter('race_abba_ok');
export const cAbba4xx = new Counter('race_abba_4xx');
export const cAbba5xx = new Counter('race_abba_5xx');

export const cIpn00 = new Counter('race_ipn_00');
export const cIpn02 = new Counter('race_ipn_02');
export const cIpnErr = new Counter('race_ipn_err');

export const cRefresh200 = new Counter('race_refresh_200');
export const cRefresh401 = new Counter('race_refresh_401');
export const cRefresh500 = new Counter('race_refresh_500');

export const cCancelOk = new Counter('race_cancel_ok');
export const cCancel4xx = new Counter('race_cancel_4xx');
export const cCancel5xx = new Counter('race_cancel_5xx');

export const options = {
  setupTimeout: '120s',
  scenarios: {
    stock_race: {
      executor: 'per-vu-iterations',
      vus: 50,
      iterations: 1,
      exec: 'runStockRace',
      startTime: '0s',
    },
    coupon_global_race: {
      executor: 'per-vu-iterations',
      vus: 50,
      iterations: 1,
      exec: 'runCouponGlobalRace',
      startTime: '5s',
    },
    coupon_per_user_race: {
      executor: 'per-vu-iterations',
      vus: 10,
      iterations: 1,
      exec: 'runPerUserCouponRace',
      startTime: '10s',
    },
    cart_checkout_abba: {
      executor: 'constant-vus',
      vus: 30,
      duration: '15s',
      exec: 'runAbbaDeadlock',
      startTime: '15s',
    },
    vnpay_ipn_race: {
      executor: 'per-vu-iterations',
      vus: 20,
      iterations: 1,
      exec: 'runVnpayIpnRace',
      startTime: '32s',
    },
    refresh_reuse_race: {
      executor: 'per-vu-iterations',
      vus: 10,
      iterations: 1,
      exec: 'runRefreshReuseRace',
      startTime: '37s',
    },
    cancel_race: {
      executor: 'per-vu-iterations',
      vus: 10,
      iterations: 1,
      exec: 'runCancelRace',
      startTime: '42s',
    },
  },
};

const SHIP_ADDR = {
  receiverName: 'Concurrency Tester',
  phone: '0901000001',
  street: '100 Nguyen Hue',
  ward: 'Ben Nghe',
  district: 'Quan 1',
  city: 'TP Ho Chi Minh',
};

function prepCart(token, variantId) {
  const headers = authHeaders(token);
  http.del(`${BASE_URL}/api/v1/cart`, null, { headers });
  const r = http.post(`${BASE_URL}/api/v1/cart/items`, JSON.stringify({ productId: variantId, quantity: 1 }), { headers });
  if (r.status !== 200 && r.status !== 201) {
    throw new Error(`prepCart failed: status=${r.status} body=${r.body}`);
  }
}

export function setup() {
  const manifest = getManifest();
  const tokens = loginPool(manifest.perf_usernames, 125);

  // Pre-fill carts for 50 stock_race users (0..49)
  for (let i = 0; i < 50; i++) {
    prepCart(tokens[i].accessToken, manifest.contention_variant_id);
  }
  // Pre-fill carts for 50 coupon_global_race users (50..99)
  for (let i = 50; i < 100; i++) {
    prepCart(tokens[i].accessToken, manifest.load_variant_ids[0]);
  }
  // Pre-fill cart for per_user coupon user (100)
  prepCart(tokens[100].accessToken, manifest.load_variant_ids[0]);

  // Create 1 VNPay order + payment for vnpay_ipn_race (user 116)
  prepCart(tokens[116].accessToken, manifest.load_variant_ids[0]);
  const vOrderRes = http.post(
    `${BASE_URL}/api/v1/orders`,
    JSON.stringify({ paymentProvider: 'VNPAY', shippingAddress: SHIP_ADDR, expectedAmount: 20030000 }),
    { headers: authHeaders(tokens[116].accessToken) }
  );
  const vOrder = vOrderRes.json();
  const vPayRes = http.post(
    `${BASE_URL}/api/v1/payments`,
    JSON.stringify({ orderId: vOrder.id, provider: 'VNPAY' }),
    { headers: authHeaders(tokens[116].accessToken) }
  );
  const vPay = vPayRes.json();

  // Dedicated login session for refresh_reuse_race (user 117)
  const reuseSess = loginUser(manifest.perf_usernames[117], PERF_USER_PASSWORD);

  // Create 1 COD order on cancel_variant_id for cancel_race (user 118)
  prepCart(tokens[118].accessToken, manifest.cancel_variant_id);
  const cOrderRes = http.post(
    `${BASE_URL}/api/v1/orders`,
    JSON.stringify({ paymentProvider: 'COD', shippingAddress: SHIP_ADDR, expectedAmount: 15030000 }),
    { headers: authHeaders(tokens[118].accessToken) }
  );
  const cOrder = cOrderRes.json();

  return {
    manifest,
    tokens,
    vnpayFixture: { orderId: vOrder.id, merchantTxnRef: vPay.merchantTxnRef, amount: Number(vPay.amount) },
    reuseCookie: reuseSess.refreshCookie,
    cancelOrderId: cOrder.id,
  };
}

export function runStockRace(data) {
  const user = data.tokens[(__VU - 1) % 50];
  const res = http.post(
    `${BASE_URL}/api/v1/orders`,
    JSON.stringify({ paymentProvider: 'COD', shippingAddress: SHIP_ADDR, expectedAmount: 15030000 }),
    { headers: authHeaders(user.accessToken), tags: { race: 'stock' } }
  );
  if (res.status === 201) cStock201.add(1);
  else if (res.status >= 500 || res.status === 0) cStock5xx.add(1);
  else cStock4xx.add(1);
}

export function runCouponGlobalRace(data) {
  const idx = 50 + ((__VU - 1) % 50);
  const user = data.tokens[idx];
  const res = http.post(
    `${BASE_URL}/api/v1/orders`,
    JSON.stringify({
      couponCode: data.manifest.coupons.contention_10,
      paymentProvider: 'COD',
      shippingAddress: SHIP_ADDR,
      expectedAmount: 19530000,
    }),
    { headers: authHeaders(user.accessToken), tags: { race: 'coupon_global' } }
  );
  if (res.status === 201) cCoupon201.add(1);
  else if (res.status >= 500 || res.status === 0) cCoupon5xx.add(1);
  else cCoupon4xx.add(1);
}

export function runPerUserCouponRace(data) {
  const user = data.tokens[100];
  const headers = authHeaders(user.accessToken);
  // First wave tries concurrently on existing cart; then sequential re-add + second order attempt
  const r1 = http.post(
    `${BASE_URL}/api/v1/orders`,
    JSON.stringify({
      couponCode: data.manifest.coupons.per_user_1,
      paymentProvider: 'COD',
      shippingAddress: SHIP_ADDR,
      expectedAmount: 19830000,
    }),
    { headers, tags: { race: 'coupon_per_user' } }
  );
  if (r1.status === 201) cPerUser201.add(1);
  else if (r1.status >= 500 || r1.status === 0) cPerUser5xx.add(1);
  else cPerUserReject.add(1);

  if ((__VU - 1) % 10 === 0) {
    sleep(0.5);
    http.post(`${BASE_URL}/api/v1/cart/items`, JSON.stringify({ productId: data.manifest.load_variant_ids[0], quantity: 1 }), { headers });
    const r2 = http.post(
      `${BASE_URL}/api/v1/orders`,
      JSON.stringify({
        couponCode: data.manifest.coupons.per_user_1,
        paymentProvider: 'COD',
        shippingAddress: SHIP_ADDR,
        expectedAmount: 19830000,
      }),
      { headers, tags: { race: 'coupon_per_user_repeat' } }
    );
    if (r2.status === 201) cPerUser201.add(1);
    else if (r2.status >= 500 || r2.status === 0) cPerUser5xx.add(1);
    else cPerUserReject.add(1);
  }
}

export function runAbbaDeadlock(data) {
  const slot = (__VU - 1) % 30;
  const pairIdx = Math.floor(slot / 2); // 15 shared users: tokens[101..115]
  const user = data.tokens[101 + pairIdx];
  const headers = authHeaders(user.accessToken);
  const variantId = data.manifest.load_variant_ids[pairIdx % data.manifest.load_variant_ids.length];

  if (slot % 2 === 0) {
    const r = http.post(
      `${BASE_URL}/api/v1/cart/items`,
      JSON.stringify({ productId: variantId, quantity: 1 }),
      { headers, tags: { race: 'abba_cart' } }
    );
    if (r.status === 200 || r.status === 201) cAbbaOk.add(1);
    else if (r.status >= 500 || r.status === 0) cAbba5xx.add(1);
    else cAbba4xx.add(1);
  } else {
    const r = http.post(
      `${BASE_URL}/api/v1/orders`,
      JSON.stringify({ paymentProvider: 'COD', shippingAddress: SHIP_ADDR }),
      { headers, tags: { race: 'abba_order' } }
    );
    if (r.status === 201) {
      cAbbaOk.add(1);
      const oid = r.json().id;
      http.del(`${BASE_URL}/api/v1/orders/${oid}`, null, { headers, tags: { race: 'abba_cancel' } });
    } else if (r.status >= 500 || r.status === 0) {
      cAbba5xx.add(1);
    } else {
      cAbba4xx.add(1);
    }
  }
}

export function runVnpayIpnRace(data) {
  const { merchantTxnRef, amount } = data.vnpayFixture;
  const idx = (__VU - 1) % 20;
  // Half share exact txnNo, half have distinct txnNo to test both idempotency guards
  const txnNo = idx < 10 ? '999000111222333' : `999000111222${String(idx).padStart(3, '0')}`;
  const query = buildSignedIpnQuery(merchantTxnRef, amount, txnNo, VNPAY_TMN_CODE, VNPAY_HASH_SECRET, '00');
  const r = http.get(`${BASE_URL}/api/v1/payments/vnpay-webhook?${query}`, { tags: { race: 'vnpay_ipn' } });
  if (r.status === 200) {
    try {
      const code = r.json().RspCode;
      if (code === '00') cIpn00.add(1);
      else if (code === '02') cIpn02.add(1);
      else cIpnErr.add(1);
    } catch (_) {
      cIpnErr.add(1);
    }
  } else {
    cIpnErr.add(1);
  }
}

export function runRefreshReuseRace(data) {
  const r = http.post(`${BASE_URL}/api/v1/auth/refresh`, null, {
    headers: { Cookie: `REFRESH_TOKEN=${data.reuseCookie}` },
    tags: { race: 'refresh_reuse' },
  });
  if (r.status === 200) cRefresh200.add(1);
  else if (r.status === 401 || r.status === 403) cRefresh401.add(1);
  else cRefresh500.add(1);
}

export function runCancelRace(data) {
  const user = data.tokens[118];
  const r = http.del(`${BASE_URL}/api/v1/orders/${data.cancelOrderId}`, null, {
    headers: authHeaders(user.accessToken),
    tags: { race: 'cancel' },
  });
  if (r.status === 200 || r.status === 204) cCancelOk.add(1);
  else if (r.status >= 500 || r.status === 0) cCancel5xx.add(1);
  else cCancel4xx.add(1);
}

export function handleSummary(data) {
  return {
    'results/raw/concurrency_summary.json': JSON.stringify(data, null, 2),
  };
}
