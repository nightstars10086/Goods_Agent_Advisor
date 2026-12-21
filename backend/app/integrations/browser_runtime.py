"""Start only the dedicated validation Edge; never attach to a daily profile."""
import hashlib, json, subprocess, time
from pathlib import Path
import httpx

def ensure_validation_edge(root: Path) -> str:
    endpoint = "http://127.0.0.1:9223"
    profile = (root/".local-validation"/"browser-profile"/"jd").resolve()
    record = root/".local-validation"/"cdp-runtime.json"
    def info():
        with httpx.Client(timeout=1, trust_env=False) as client:
            response = client.get(endpoint+"/json/version")
            response.raise_for_status()
            return response.json()
    try:
        current = info()
    except httpx.HTTPError:
        current = None
    if current is not None:
        if not record.is_file():
            raise RuntimeError("CDP port already in use by an unverified browser")
        saved = json.loads(record.read_text(encoding="utf-8"))
        fingerprint = hashlib.sha256(current["webSocketDebuggerUrl"].encode()).hexdigest()
        if saved.get("profile") != str(profile) or saved.get("fingerprint") != fingerprint:
            raise RuntimeError("CDP endpoint ownership mismatch")
        return endpoint
    executable = next((p for p in (
        Path("C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"),
        Path("C:/Program Files/Microsoft/Edge/Application/msedge.exe"),
    ) if p.is_file()), None)
    if executable is None:
        raise RuntimeError("Microsoft Edge is not installed")
    profile.mkdir(parents=True, exist_ok=True)
    process = subprocess.Popen([
        str(executable), "--remote-debugging-address=127.0.0.1", "--remote-debugging-port=9223",
        "--user-data-dir="+str(profile), "--new-window", "https://www.jd.com/"
    ], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
       creationflags=subprocess.CREATE_NO_WINDOW)
    for _ in range(50):
        try:
            current = info()
            record.write_text(json.dumps({
                "endpoint": endpoint, "profile": str(profile), "started_pid": process.pid,
                "fingerprint": hashlib.sha256(current["webSocketDebuggerUrl"].encode()).hexdigest(),
                "mode": "dedicated normal Edge with loopback CDP; user manually logs in",
            }, indent=2), encoding="utf-8")
            return endpoint
        except httpx.HTTPError:
            time.sleep(0.2)
    raise RuntimeError("Dedicated Edge did not expose its loopback connection")
