import subprocess, sys, os

HERMES_PYTHON = r"C:\Program Files\WindowsApps\NousResearchInc.HermesAgent_2026.8397.2045.0_x64__sznbd6dv1j3v4\app\resources\agent-payload\tools\python-3.14.9+20261021-win32-x64\python.exe"
sys.path.insert(0, r"C:/Users/iamhu/FabricaUltima")

ROOT = r"R:/ROOT_GENESIS_RECOVERY_STAGING_NONCANONICAL"
LOG = r"C:/Users/iamhu/FabricaUltima/assimilation_bg_rootgenesis.log"
MAX_RESTARTS = 300

def log(msg):
    with open(LOG, 'a', encoding='utf-8') as f:
        f.write(msg + "\n")
    print(msg, flush=True)

if '--single' in sys.argv:
    # Per-chunk child: run one chunk, exit 42 on memory limit, 0 on complete
    from streaming_assimilation import StreamingAssimilationEngine, run_streaming, MemoryLimitRestart
    try:
        engine = StreamingAssimilationEngine(fast_mode=False)
        stats = run_streaming(engine, [ROOT], resume=True)
        log(f"CHUNK COMPLETE. Stats: {stats}")
        sys.exit(0)
    except MemoryLimitRestart as e:
        log(f"[MEM LIMIT CHUNK END] {e} — checkpoint saved, exiting 42 for restart")
        sys.exit(42)
    except SystemExit:
        raise
    except Exception as e:
        log(f"CHUNK ERROR: {e}")
        import traceback; log(traceback.format_exc())
        sys.exit(1)

# Launcher mode: spawn per-chunk children until root complete or max restarts
log("=" * 60)
log(f"ROOT_GENESIS chunked assimilation launcher starting (max {MAX_RESTARTS} chunks)")
restarts = 0
while restarts < MAX_RESTARTS:
    proc = subprocess.run([HERMES_PYTHON, '-u', __file__, '--single'], capture_output=True, text=True, cwd=r"C:/Users/iamhu/FabricaUltima")
    # Write child output to log
    if proc.stdout:
        with open(LOG, 'a', encoding='utf-8') as f:
            f.write(proc.stdout)
    if proc.returncode == 0:
        log(f"ROOT_GENESIS ASSIMILATION COMPLETE after {restarts} restarts")
        sys.exit(0)
    elif proc.returncode == 42:
        restarts += 1
        log(f"[CHUNK {restarts}] Memory limit hit, restarting with resume=True ({restarts}/{MAX_RESTARTS})")
        continue
    else:
        log(f"Unexpected exit code {proc.returncode} — aborting")
        sys.exit(1)

log(f"Max restarts reached ({MAX_RESTARTS}) — aborting")
sys.exit(1)
