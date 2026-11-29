import json
import os
import urllib.error
import urllib.request

BASE_URL = os.environ.get("LADUX_BASE_URL", "http://localhost:18080")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JWT_PATH = os.path.join(ROOT, "monitoring", ".secrets", "actuator_jwt")
CHECK_PATH = os.path.join(ROOT, "results", "raw", "monitoring_security_check.json")


def get_status(url, headers=None):
    req = urllib.request.Request(url, headers=headers or {}, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", errors="replace")


def main():
    unauth_prom_status, _ = get_status(f"{BASE_URL}/actuator/prometheus")
    health_status, health_body = get_status(f"{BASE_URL}/actuator/health")

    req = urllib.request.Request(
        f"{BASE_URL}/api/v1/admin/auth/login",
        data=json.dumps({"username": "admin", "password": "Admin@123"}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        login_data = json.loads(resp.read().decode("utf-8"))

    token = login_data["accessToken"]
    os.makedirs(os.path.dirname(JWT_PATH), exist_ok=True)
    with open(JWT_PATH, "w", encoding="utf-8", newline="") as f:
        f.write(token)

    auth_prom_status, auth_prom_body = get_status(
        f"{BASE_URL}/actuator/prometheus",
        headers={"Authorization": f"Bearer {token}"},
    )

    result = {
        "unauth_prometheus_status": unauth_prom_status,
        "unauth_health_status": health_status,
        "unauth_health_body": json.loads(health_body),
        "admin_auth_prometheus_status": auth_prom_status,
        "prometheus_sample_lines": [ln for ln in auth_prom_body.splitlines()[:10] if ln],
    }
    os.makedirs(os.path.dirname(CHECK_PATH), exist_ok=True)
    with open(CHECK_PATH, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2)
    print(json.dumps({k: v for k, v in result.items() if k != "prometheus_sample_lines"}, indent=2))


if __name__ == "__main__":
    main()
