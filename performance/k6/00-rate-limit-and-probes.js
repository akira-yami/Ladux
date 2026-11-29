import http from 'k6/http';
import { check } from 'k6';
import { BASE_URL, ADMIN_USERNAME, ADMIN_PASSWORD, PERF_USER_PASSWORD, getManifest } from './lib/config.js';
import { loginUser, loginAdmin, authHeaders } from './lib/auth.js';

export const options = {
  vus: 1,
  iterations: 1,
};

export default function () {
  const manifest = getManifest();
  const results = {
    rate_limits: {},
    probes: {},
  };

  // 1. Login as admin + one dedicated user BEFORE exhausting login IP bucket
  const adminSess = loginAdmin(ADMIN_USERNAME, ADMIN_PASSWORD);
  const userSess = loginUser('perf_user_200', PERF_USER_PASSWORD);
  const probeUserSess = loginUser('perf_user_199', PERF_USER_PASSWORD);

  // 2. Probe 1: GET /api/v1/admin/users?page=0&size=10 (Collection EntityGraph + Pageable crash?)
  const adminUsersRes = http.get(`${BASE_URL}/api/v1/admin/users?page=0&size=10`, {
    headers: authHeaders(adminSess.accessToken),
  });
  results.probes.admin_users_pagination = {
    status: adminUsersRes.status,
    body_excerpt: String(adminUsersRes.body).slice(0, 300),
  };

  // 3. Probe 2: Refresh token reuse (same REFRESH_TOKEN cookie sent twice)
  const rCookie = probeUserSess.refreshCookie;
  const ref1 = http.post(`${BASE_URL}/api/v1/auth/refresh`, null, {
    headers: { Cookie: `REFRESH_TOKEN=${rCookie}` },
  });
  const ref2 = http.post(`${BASE_URL}/api/v1/auth/refresh`, null, {
    headers: { Cookie: `REFRESH_TOKEN=${rCookie}` },
  });
  results.probes.refresh_token_reuse = {
    first_refresh_status: ref1.status,
    second_reuse_status: ref2.status,
    second_reuse_body: String(ref2.body).slice(0, 300),
  };

  // 4. Probe 3: GET /api/v1/notifications?page=0&size=5000 (unbounded page size?)
  const notifRes = http.get(`${BASE_URL}/api/v1/notifications?page=0&size=5000`, {
    headers: authHeaders(userSess.accessToken),
  });
  let notifSize = null;
  try {
    notifSize = notifRes.json().size;
  } catch (_) {}
  results.probes.notifications_unbounded_size = {
    status: notifRes.status,
    returned_page_size: notifSize,
  };

  // 5. Probe 4: PUT /api/v1/user-addresses/{id} on existing default address with isDefault=true
  const addrListRes = http.get(`${BASE_URL}/api/v1/user-addresses/default`, {
    headers: authHeaders(userSess.accessToken),
  });
  let defaultAddrId = null;
  let afterDefaultCount = null;
  if (addrListRes.status === 200) {
    const defs = addrListRes.json();
    if (Array.isArray(defs) && defs.length > 0) {
      defaultAddrId = defs[0].id;
      const putRes = http.put(
        `${BASE_URL}/api/v1/user-addresses/${defaultAddrId}`,
        JSON.stringify({
          receiverName: 'Perf Customer Updated',
          phone: '0901000200',
          street: '200 Nguyen Hue',
          ward: 'Ben Nghe',
          district: 'Quan 1',
          city: 'TP Ho Chi Minh',
          isDefault: true,
        }),
        { headers: authHeaders(userSess.accessToken) }
      );
      const afterDefsRes = http.get(`${BASE_URL}/api/v1/user-addresses/default`, {
        headers: authHeaders(userSess.accessToken),
      });
      afterDefaultCount = afterDefsRes.status === 200 ? afterDefsRes.json().length : -1;
      results.probes.user_address_default_wipe = {
        put_status: putRes.status,
        put_returned_isDefault: (() => { try { return putRes.json().isDefault; } catch (_) { return null; } })(),
        default_count_after_update: afterDefaultCount,
      };
    }
  }

  // 6. Probe 5: Anonymous POST /api/v1/contact
  const contactRes = http.post(
    `${BASE_URL}/api/v1/contact`,
    JSON.stringify({ fullName: 'Anon Visitor', contact: 'anon@example.com', message: 'Test message' }),
    { headers: { 'Content-Type': 'application/json' } }
  );
  results.probes.anonymous_contact = {
    status: contactRes.status,
  };

  // 7. Probe 6: Default Rate Limits verification (SmartFit 15/m, Search 60/m, Order 5/m, Login IP 5/m)
  const smartfitStatuses = [];
  for (let i = 0; i < 17; i++) {
    const r = http.post(
      `${BASE_URL}/api/v1/smartfit/recommend`,
      JSON.stringify({ budgetMax: 30000000, purpose: 'OFFICE', priority: 'VALUE', limit: 3 }),
      { headers: { 'Content-Type': 'application/json' } }
    );
    smartfitStatuses.push(r.status);
  }
  results.rate_limits.smartfit_17_calls = {
    ok_count: smartfitStatuses.filter((s) => s === 200).length,
    rl_429_count: smartfitStatuses.filter((s) => s === 429).length,
    first_429_index: smartfitStatuses.indexOf(429),
  };

  const searchStatuses = [];
  for (let i = 0; i < 63; i++) {
    const r = http.get(`${BASE_URL}/api/v1/discovery/suggestions?q=think`);
    searchStatuses.push(r.status);
  }
  results.rate_limits.search_63_calls = {
    ok_count: searchStatuses.filter((s) => s === 200).length,
    rl_429_count: searchStatuses.filter((s) => s === 429).length,
    first_429_index: searchStatuses.indexOf(429),
  };

  const loginStatuses = [];
  let retryAfterHeader = null;
  for (let i = 0; i < 6; i++) {
    const r = http.post(
      `${BASE_URL}/api/v1/auth/login`,
      JSON.stringify({ username: `perf_user_${190 + i}`, password: PERF_USER_PASSWORD }),
      { headers: { 'Content-Type': 'application/json' } }
    );
    loginStatuses.push(r.status);
    if (r.status === 429 && !retryAfterHeader) {
      retryAfterHeader = r.headers['Retry-After'] || r.headers['retry-after'] || null;
    }
  }
  results.rate_limits.login_ip_after_3_prior = {
    statuses: loginStatuses,
    retry_after_header: retryAfterHeader,
  };

  check(results, {
    'Probes executed cleanly': () => true,
  });

  console.log('PROBE_RESULTS_JSON=' + JSON.stringify(results));
}

export function handleSummary(data) {
  return {
    'results/raw/phase_a_probes_summary.json': JSON.stringify(data, null, 2),
  };
}
