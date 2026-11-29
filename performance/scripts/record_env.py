import json
import os
import platform
import subprocess
import psutil

mem = psutil.virtual_memory()
edge_v = subprocess.check_output(
    [
        "powershell",
        "-NoProfile",
        "-Command",
        r"(Get-Item 'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe').VersionInfo.ProductVersion",
    ],
    text=True,
).strip()

env = {
    "os": platform.platform(),
    "cpu_model": "13th Gen Intel(R) Core(TM) i7-13620H",
    "cpu_physical_cores": psutil.cpu_count(logical=False),
    "cpu_logical_processors": psutil.cpu_count(logical=True),
    "ram_total_gib": round(mem.total / (1024**3), 2),
    "ram_available_gib": round(mem.available / (1024**3), 2),
    "k6": subprocess.getoutput(r'"C:\Program Files\k6\k6.exe" version').strip(),
    "node": subprocess.getoutput("node -v").strip(),
    "npm": subprocess.getoutput("npm -v").strip(),
    "python": platform.python_version(),
    "edge": edge_v,
    "docker_info": subprocess.getoutput('docker info --format "{{.ServerVersion}} | CPUs={{.NCPU}} | Mem={{.MemTotal}} | OSType={{.OSType}}"').strip(),
}

out_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "results", "raw")
os.makedirs(out_dir, exist_ok=True)
out_path = os.path.join(out_dir, "environment.json")
with open(out_path, "w", encoding="utf-8") as f:
    json.dump(env, f, indent=2)
print(json.dumps(env, indent=2))
