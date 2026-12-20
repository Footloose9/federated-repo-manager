"""Exact-source hourly entry for existing R007/R142 Root read-only intake.

No new scheduler. Existing R007 launcher invokes this after its current QA and
R142 observer. It never issues Root/PB grants or executes unknown candidate code.
"""
from __future__ import annotations
import hashlib, runpy, sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
SOURCE=HERE/"r176_auto_intake.py"
PIN="D34922A022532D802B23472F956AB4387003F2FDFF74DFE628199D43095FD364"
def main():
    if sys.platform!="win32" or len(sys.argv)!=2 or sys.argv[1]!="observe":
        raise RuntimeError("R176_HOURLY_READONLY_OBSERVE_ONLY")
    if not SOURCE.is_file() or SOURCE.is_symlink() or SOURCE.is_junction() or SOURCE.stat().st_size>40000:
        raise RuntimeError("R176_HOURLY_SOURCE_REPARSE_OR_SIZE")
    if hashlib.sha256(SOURCE.read_bytes()).hexdigest().upper()!=PIN:
        raise RuntimeError("R176_HOURLY_SOURCE_PIN_DRIFT")
    sys.argv=[str(SOURCE),"observe"]
    runpy.run_path(str(SOURCE),run_name="__main__")
if __name__=="__main__":
    main()
