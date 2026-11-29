import http from 'k6/http';
import { BASE_URL, PERF_USER_PASSWORD } from './config.js';

export function loginUser(username, password = PERF_USER_PASSWORD) {
  return loginAtPath('/api/v1/auth/login', username, password);
}

export function loginAdmin(username, password) {
  return loginAtPath('/api/v1/admin/auth/login', username, password);
}

function loginAtPath(path, username, password) {
  const res = http.post(
    `${BASE_URL}${path}`,
    JSON.stringify({ username, password }),
    { headers: { 'Content-Type': 'application/json' } }
  );
  if (res.status !== 200) {
    throw new Error(`Login failed (${path}) for ${username}: status=${res.status} body=${res.body}`);
  }
  const body = res.json();
  const refreshCookie = res.cookies?.REFRESH_TOKEN?.[0]?.value || res.cookies?.ADMIN_REFRESH_TOKEN?.[0]?.value || null;
  const deviceCookie = res.cookies?.DEVICE_TOKEN?.[0]?.value || null;
  return {
    username,
    userId: body.userId,
    accessToken: body.accessToken,
    refreshCookie,
    deviceCookie,
  };
}

export function loginPool(usernames, count) {
  const tokens = [];
  const limit = Math.min(count, usernames.length);
  for (let i = 0; i < limit; i++) {
    tokens.push(loginUser(usernames[i]));
  }
  return tokens;
}

export function authHeaders(token) {
  return {
    Authorization: `Bearer ${token}`,
    'Content-Type': 'application/json',
  };
}
