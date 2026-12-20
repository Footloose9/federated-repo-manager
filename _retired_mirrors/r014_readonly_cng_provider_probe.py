from __future__ import annotations

import ctypes
import json
from ctypes import wintypes


ncrypt = ctypes.WinDLL("ncrypt.dll")
NCryptOpenStorageProvider = ncrypt.NCryptOpenStorageProvider
NCryptOpenStorageProvider.argtypes = [ctypes.POINTER(ctypes.c_void_p), wintypes.LPCWSTR, wintypes.DWORD]
NCryptOpenStorageProvider.restype = wintypes.LONG
NCryptIsAlgSupported = ncrypt.NCryptIsAlgSupported
NCryptIsAlgSupported.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR, wintypes.DWORD]
NCryptIsAlgSupported.restype = wintypes.LONG
NCryptFreeObject = ncrypt.NCryptFreeObject
NCryptFreeObject.argtypes = [ctypes.c_void_p]
NCryptFreeObject.restype = wintypes.LONG


def hx(value: int) -> str:
    return f"0x{value & 0xFFFFFFFF:08X}"


providers = [
    "Microsoft Platform Crypto Provider",
    "Microsoft Pluton Cryptographic Provider",
    "Microsoft Software Key Storage Provider",
    "Microsoft Passport Key Storage Provider",
    "Microsoft Smart Card Key Storage Provider",
]
algorithms = ["ED25519", "Ed25519", "ECDSA_P256", "ECDSA", "RSA"]
rows = []
for provider_name in providers:
    handle = ctypes.c_void_p()
    open_status = NCryptOpenStorageProvider(ctypes.byref(handle), provider_name, 0)
    row = {"provider": provider_name, "open_status": hx(open_status), "algorithms": []}
    if open_status == 0:
        for algorithm in algorithms:
            status = NCryptIsAlgSupported(handle, algorithm, 0)
            row["algorithms"].append({"algorithm": algorithm, "status": hx(status), "supported": status == 0})
        NCryptFreeObject(handle)
    rows.append(row)
print(json.dumps({"schema": "BG_R014_CNG_PROVIDER_ED25519_READONLY_PROBE_V1", "providers": rows, "effects": {"key_created": False, "signing": False, "import_export": False, "tpm_write": False}}, indent=2, sort_keys=True))
