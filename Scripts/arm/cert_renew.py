"""Free upkeep for the DuckDNS front door (R320): (1) ping DuckDNS so the name stays alive and follows
the home IP; (2) if the Let's Encrypt cert has <30 days left, run lego renew in WSL, copy the new
cert/key to engine_state/tls, restart tls_front (via boot_stack --ensure).  Silent when all is well."""
import json, os, shutil, ssl, subprocess, time, urllib.request
from pathlib import Path
ROOT = Path(os.environ.get("FU_ROOT") or r"C:\Users\iamhu\FabricaUltima")
ARM = ROOT / "engine_state" / "arm"; TLS = ROOT / "engine_state" / "tls"
def _wsl(cmd, timeout=240):
    return subprocess.run(["wsl", "-u", "root", "--", "bash", "-c", cmd], capture_output=True, text=True, timeout=timeout)
def main():
    tok = (ARM / "duckdns_token.txt").read_text(encoding="ascii").strip()
    name = (ARM / "duckdns_name.txt").read_text(encoding="ascii").strip() or "ubiquityforge"
    out = {"ts_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "duckdns_ok": False, "renewed": False}
    try:
        r = urllib.request.urlopen(f"https://www.duckdns.org/update?domains={name}&token={tok}&ip=", timeout=20).read().decode()
        out["duckdns_ok"] = r.strip().upper().startswith("OK")
    except Exception as e:
        out["duckdns_err"] = type(e).__name__
    r = _wsl(f"openssl x509 -in /root/lego/certs/certificates/{name}.duckdns.org.crt -noout -enddate 2>/dev/null")
    left = None
    try:
        ts = time.mktime(time.strptime(r.stdout.strip().split("=", 1)[1].strip(), "%b %d %H:%M:%S %Y %Z"))
        left = (ts - time.time()) / 86400
    except Exception:
        left = None
    out["days_left"] = round(left, 1) if left is not None else None
    if left is not None and left < 30:
        cmd = (f'cd /root/lego && DUCKDNS_TOKEN={tok} /root/lego/lego run --accept-tos --email fu@{name}.duckdns.org '
               f'--dns duckdns --domains {name}.duckdns.org --domains "*.{name}.duckdns.org" --path /root/lego/certs 2>&1 | tail -2')
        rr = _wsl(cmd, timeout=280); out["lego_tail"] = (rr.stdout or rr.stderr)[-200:]
        _wsl(f'cp /root/lego/certs/certificates/{name}.duckdns.org.crt /mnt/c/Users/iamhu/FabricaUltima/engine_state/tls/{name}.duckdns.org.crt; cp /root/lego/certs/certificates/{name}.duckdns.org.key /mnt/c/Users/iamhu/FabricaUltima/engine_state/tls/{name}.duckdns.org.key')
        subprocess.run(["powershell", "-NoProfile", "-Command", "Get-NetTCPConnection -LocalPort 443 -State Listen -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }"], capture_output=True)
        time.sleep(2); subprocess.run(["python", "-B", str(ARM / "boot_stack.py"), "--ensure"], capture_output=True)
        out["renewed"] = True
    (ARM / "cert_renew.json").write_text(json.dumps(out), encoding="utf-8")
    if out["renewed"] or not out["duckdns_ok"]: print(json.dumps(out))
    return 0
if __name__ == "__main__":
    raise SystemExit(main())
