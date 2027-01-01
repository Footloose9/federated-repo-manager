"""FU boot stack supervisor (R311): keep the laptop security runtime up 24/7 without the human.

`--ensure` idempotently starts whatever is missing: WSL Nebula peer, 3 local Trapman mazes (18188-90),
3 cloaks (18090-92), the event-driven witness hook, and the event pulse daemon.  `--status` prints the
state.  Records engine_state/arm/boot_stack.json.  Started at logon from the Startup folder (no admin).
"""
import json, os, socket, subprocess, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
PY = r"C:\Python312\python.exe"; PYW = r"C:\Python312\pythonw.exe"
SB = r"C:\Users\iamhu\AppData\Local\hermes\cache\scratch\trapman_r292"
M = ROOT / "engine_state" / "decoy_maze"
LOGS = ROOT / "engine_state" / "arm" / "logs"
OUT = ROOT / "engine_state" / "arm" / "boot_stack.json"
SECRET = M / "secret_v2.txt"

def port_up(p):
    try:
        with socket.create_connection(("127.0.0.1", p), timeout=1.2): return True
    except OSError: return False

def wsl_nebula_up():
    try:
        r = subprocess.run(["wsl", "-u", "root", "--", "pgrep", "-f", "nebula_amd64/nebula -config"], capture_output=True, timeout=15)
        return r.returncode == 0
    except Exception: return False

def hook_alive():
    f = ROOT / "engine_state" / "witness_hook.alive"
    return f.is_file() and (time.time() - f.stat().st_mtime) < 90

ERRORS = []
def _popen(argv, env=None, log=None, cwd=None, flags=0):
    lf = open(log, "ab") if log else subprocess.DEVNULL
    try:
        return subprocess.Popen(argv, env=env, cwd=cwd, stdout=lf, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                creationflags=flags | getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
    except Exception as exc:
        ERRORS.append("%s: %s" % (type(exc).__name__, " ".join(str(a) for a in argv)[:120])); return None

def pulse_pid():
    pf = Path(r"C:/Users/iamhu/AppData/Local/FabricaUltima/event_pulse.pid")
    try: return int(pf.read_text().strip())
    except Exception: return None

def pulse_up():
    pid = pulse_pid()
    if not pid: return False
    r = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True, timeout=15)
    return str(pid) in (r.stdout or "")

def ensure():
    started = []
    PAUSED = (ROOT / "engine_state" / "arm" / "PAUSED_DECEPTION").exists()
    if PAUSED: return status_now(["deception_paused"])
    sec = SECRET.read_text().strip() if SECRET.is_file() else ""
    base = dict(os.environ, TRAP_COMPACT="1", TRAP_TRUST_PROXY="1", TRAP_PROFILE="payments",
                TRAP_COMPANY="Linden Cross Clearing", TRAP_TOKEN_PREFIX="lcc", TRAP_SECRET=sec)
    mazes = [
        (18188, {"TRAP_PORT": "18188", "TRAP_DOMAIN": "the-launchpad.tail0e10a8.ts.net", "TRAP_SCHEME": "https", "TRAP_PUBLIC_PORT": "8443", "DASH_PORT": "19092", "TRAP_DATA_DIR": str(M / "data_funnel_v2")}),
        (18189, {"TRAP_PORT": "18189", "TRAP_DOMAIN": "70.105.227.18.nip.io", "TRAP_SCHEME": "http", "TRAP_PUBLIC_PORT": "8080", "DASH_PORT": "19091", "TRAP_DATA_DIR": str(M / "data_nipio_v2")}),
        (18190, {"TRAP_PORT": "18190", "TRAP_DOMAIN": "decoy.lan", "TRAP_SCHEME": "http", "TRAP_PUBLIC_PORT": "18092", "DASH_PORT": "0", "TRAP_DATA_DIR": str(M / "data_lan_v2")}),
        (18191, {"TRAP_PORT": "18191", "TRAP_DOMAIN": "ubiquityforge.duckdns.org", "TRAP_SCHEME": "https", "TRAP_PUBLIC_PORT": "443", "DASH_PORT": "0", "TRAP_DATA_DIR": str(M / "data_duckdns_v2")}),
    ]
    for port, extra in mazes:
        if not port_up(port):
            env = dict(base, TRAP_HOST="127.0.0.1", **extra)
            _popen(["node", "src/main.js"], env=env, log=str(LOGS / f"maze_{port}.log"), cwd=SB); started.append(f"maze:{port}")
    cloaks = [
        (18090, ["--maze", "127.0.0.1:18188", "--maze-domain", "the-launchpad.tail0e10a8.ts.net", "--ingress", "ingress:funnel", "--listen", "127.0.0.1:18090"]),
        (18091, ["--maze", "127.0.0.1:18189", "--maze-domain", "70.105.227.18.nip.io", "--ingress", "ingress:nipio", "--listen", "0.0.0.0:18091"]),
        (18092, ["--maze", "127.0.0.1:18190", "--maze-domain", "decoy.lan", "--ingress", "ingress:lan", "--listen", "0.0.0.0:18092"]),
        (18093, ["--maze", "127.0.0.1:18191", "--maze-domain", "ubiquityforge.duckdns.org", "--ingress", "ingress:duckdns", "--listen", "127.0.0.1:18093"]),
    ]
    for port, args in cloaks:
        if not port_up(port):
            _popen([PY, "-B", str(ROOT / "Scripts" / "deception_cloak.py"), "--backend", "127.0.0.1:19999", "--repo", str(ROOT)] + args,
                   log=str(LOGS / f"cloak_{port}.log"), cwd=str(ROOT)); started.append(f"cloak:{port}")
    if not wsl_nebula_up():
        _popen(["wsl", "-u", "root", "--", "/root/nebula_amd64/nebula", "-config", "/mnt/c/Users/iamhu/FabricaUltima/engine_state/mesh/wsl-peer.yml"],
               log=str(LOGS / "nebula_wsl.log")); started.append("nebula:peer")
    if not hook_alive():
        _popen([PYW, "-B", str(ROOT / "Scripts" / "witness_event_hook.py")], log=str(LOGS / "witness_hook.log"), cwd=str(ROOT)); started.append("witness_hook")
    if not port_up(443):
        _popen([PYW, "-B", str(ROOT / "Scripts" / "arm" / "tls_front.py")], log=str(LOGS / "tls_front.log"), cwd=str(ROOT)); started.append("tls_front:443")
    if not port_up(18095):
        _popen([PYW, "-B", str(ROOT / "Core" / "external_adapter.py"), "serve", "--port", "18095"], log=str(LOGS / "external_adapter.log"), cwd=str(ROOT)); started.append("gate_adapter:18095")
    if not pulse_up():
        _popen([PYW, "-B", "-m", "Core.recomposition.event_pulse"], log=str(LOGS / "event_pulse.log"), cwd=str(ROOT)); started.append("event_pulse")
    time.sleep(2.5)
    return status_now(started)

def status_now(started=None):
    st = {"ts_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
          "mazes": {str(p): port_up(p) for p in (18188, 18189, 18190)},
          "cloaks": {str(p): port_up(p) for p in (18090, 18091, 18092, 18093)}, "tls_front": port_up(443), "gate_adapter": port_up(18095),
          "wsl_nebula_peer": wsl_nebula_up(), "witness_hook": hook_alive(), "event_pulse": pulse_up(), "started": started or [], "errors": ERRORS}
    st["all_up"] = all(st["mazes"].values()) and all(st["cloaks"].values()) and st["tls_front"] and st["gate_adapter"] and st["wsl_nebula_peer"] and st["witness_hook"] and st["event_pulse"]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(st, indent=1), encoding="utf-8")
    return st

if __name__ == "__main__":
    if "--status" in sys.argv:
        print(json.dumps(status_now()))
    else:
        st = ensure(); print(json.dumps(st))
