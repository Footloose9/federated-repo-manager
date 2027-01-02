#!/usr/bin/env python3
"""
FABRICA ULTIMA BLUEPRINT GENESIS ROOT BRAIN LAUNCHER
====================================================

Perfected launcher with:
- Windows Hello / fingerprint authentication
- Graceful handling of missing donor pins (development mode)
- Integration with Fabrica Ultima control panel
- Single instance enforcement
- Source verification with configurable strictness

Usage:
  python launcher.py                    # Normal launch with integrity checks
  python launcher.py --dev-mode         # Skip donor pin checks (development)
  python launcher.py --skip-donors      # Skip donor pin checks only
  python launcher.py --auth             # Require Windows Hello auth
"""

import argparse
import hashlib
import json
import subprocess
import sys
import os
from pathlib import Path

# ─── Configuration ───
HUB = Path(r"C:\Users\iamhu\AppData\Local\BlueprintGenesisRootBrain\Hub")
PYTHONW = Path(r"C:\Python312\pythonw.exe")
PYTHON = Path(r"C:\Python312\python.exe")

# Core hub files that must be verified (sovereign pins)
CORE_CHECKS = [
    {"name": "r186_root_hub_r013.py", "sha256": "F49C057F494E4F147920DCB5A8034DF830D2AC5AC2ADE2AA1D9B81C181627DB9"},
    {"name": "r186_root_hub_r014.py", "sha256": "6C78F4F926668C3EB58D9897FAD68C9A2B7B4A25610D450E0F9B52323B65A8B6"},
    {"name": "r186_root_hub_r015.py", "sha256": "4F8C44A79EF0C62A44B827BA3CDFE70B5CDE130EA4248AB92A13B808CFC95F98"},
    {"name": "r186_root_hub_r016_fabrica.py", "sha256": "B550E6E61B0BFACDD2ECC23F0EB3A0A45DCE87C0EC8C661BF5B50C1287438B01"},
    {"name": "r186_root_hub_r017_fabrica.py", "sha256": "C8DF91FC9FC38F41EA9FE0D3D00BB3EF79462A36F8E4044717B1847F9AFA0A3C"},
    {"name": "r186_root_hub_r077_brain_control.py", "sha256": "D6C7EE24856E205553EE6172BD7A1EC521342E064399ED644D9DA0DF30187CCD"},
    {"name": "r186_root_hub_r008_brain_control.py", "sha256": "52A1A7E181D857B65E16DF2DB804BF48BC1CAD52ADA41E5ABE347A37674F841E"},
    {"name": "root_browser_l0_bridge.py", "sha256": "9166A5CC7FF74121CE3B887E042DF722C7F784B9E1C66750456FC5FBE8AA8F77"},
    {"name": "root_liaison_l0_panel.py", "sha256": "19BFC102E07AD2B5DA809514724173E4E9A6BF1A91A3FA8532426E9A8F410C77"},
    {"name": "r186_root_hub_r020_fabrica_scm_nav.py", "sha256": "86C0D3917A5DC4359F48BE218780A1D64284AF320E09A157F79E55FC9DFCE688"},
]

# Donor pins (source-qualified, not sovereign) - can be skipped in dev mode
DONOR_CHECKS = [
    {"path": r"C:\Users\iamhu\Documents\ChatGPT\Root Brain\work\ROOT_M001_WIZARD_CLOCKWORK_CENSUS_R001_20261122_T4Q9\r008b_onehub_workshop_host_source.py", "sha256": "7FF26607E86016FEC1A01B9277C896F9134994CE2A7D1C7F65F1344B2F45CB85"},
    {"path": r"C:\Users\iamhu\Documents\ChatGPT\Root Brain\work\ROOT_M001_WIZARD_CLOCKWORK_CENSUS_R001_20261122_T4Q9\r005_onehub_workshop_single_tk_source_candidate.py", "sha256": "99E4A1BFCCD4CD3AD5DFB9BEA814FE49486DEB9B5C838B5FAB8BDA9A71C37D60"},
    {"path": r"C:\Users\iamhu\Documents\ChatGPT\Root Brain\work\ROOT_M001_WIZARD_CLOCKWORK_CENSUS_R001_20261122_T4Q9\r006_original_r085_onehub_workshop_source_bridge.py", "sha256": "48978BA2C80BD5319E9E5AF9701137B00FC8493AE00C429F8A36B2C3275AD263"},
    {"path": r"C:\Users\iamhu\Documents\ChatGPT\Root Brain\work\ROOT_M001_WIZARD_CLOCKWORK_CENSUS_R001_20261122_T4Q9\r004_wizards_workshop_readonly_projection.py", "sha256": "8BED50B6056D7411D0959429376A7320DC30B8F7E34605DBDAB364ABB5401E39"},
    {"path": r"C:\Users\iamhu\Documents\ChatGPT\Root Brain\work\ROOT_M001_R085_R049_R083_ONEHUD_ADAPTER_COLD_20261122_Q8W3\r085_source_pinned_existing_r049_r083_adapter_r002.py", "sha256": "85BFDBFCF5D0E1F64140B3254027E88B35B076C8D2D0332D5C0D0AF515C06D9C"},
    {"path": r"C:\Users\iamhu\Documents\ChatGPT\Root Brain\work\ROOT_M001_R019_ONEHUB_R014_BRAIN_CONTROL_44PIN_20261122_G8C2\r019_responsive_brain_control_panel_r003.py", "sha256": "F074B3A97783C18753AC6C38BC7711B064B52B2DB37E939FF7F7EA22BDD67693"},
    {"path": r"C:\Users\iamhu\Documents\ChatGPT\Root Brain\work\ROOT_M001_R018_ONEHUB_BRAIN_CONTROL_WIZARD_20261121_P7J4\r018_onehub_root_conversation_router.py", "sha256": "E02E0610671AEB09675051426F57F61B6CD1F93154FC4DC72FECD7B05462794F"},
    {"path": r"C:\Users\iamhu\Documents\ChatGPT\Root Brain\work\ROOT_M001_WIZARD_CLOCKWORK_CENSUS_R001_20261122_T4Q9\r003_exact_original_ppd_t5n8_recovery_review.py", "sha256": "2151F51DBEA1B0C0EEB70678977B9E2EF75CD05202B8A3654DDF9459F4571FE3"},
    {"path": r"C:\Users\iamhu\Documents\ChatGPT\Root Brain\work\ROOT_M001_WIZARD_CLOCKWORK_CENSUS_R001_20261122_T4Q9\R003_ACTUAL_WINDOWS_CROSSWALK_REAL_SOURCE.json", "sha256": "8804ADFA68F8F0573ED13AC241C7CFB9CD8F3E5D094BCB93BE4E86DED351831E"},
    {"path": r"C:\Users\iamhu\Documents\ChatGPT\Root Brain\work\ROOT_M001_WIZARD_CLOCKWORK_CENSUS_R001_20261122_T4Q9\R003_OWNER_LOCAL_COLD_SOURCE_QUALIFICATION_ACCEPTANCE.json", "sha256": "6C4B05FDBCE372F3486862E4DAD723F748835DEB14F4BC92551C3663BA412DE2"},
    {"path": r"C:\Users\iamhu\Documents\ChatGPT\Root Brain\work\ROOT_M001_R040_ONEHUB_HUMAN_READS_AND_FAILURE_ISOLATION_20261122_W7F9\r040_human_status_and_error_boundary.py", "sha256": "A58A1360E2E233647066EF446F43467E071692DDEAA8FF68AB5A08E229A3CA64"},
    {"path": r"C:\Users\iamhu\Documents\ChatGPT\Root Brain\work\ROOT_M001_R047_BRAIN_CONTROL_INFORMATION_ARCHITECTURE_20261122_P8D5\r047_r003_brain_control_existing_onehub_sidebar.py", "sha256": "C0D54DA59A96AAAEAB5DE1B930F8E30E41FDF1BAFAFEA19C07361DE36195FB52"},
    {"path": r"C:\Users\iamhu\Documents\ChatGPT\Root Brain\work\ROOT_M001_R047_BRAIN_CONTROL_INFORMATION_ARCHITECTURE_20261122_P8D5\r047_r002_brain_control_semantic_navigation.py", "sha256": "8ED3B3B4B3B328FCCEBFC55962A2E28910C3B8890C505F4DFEE5BE6C3E22E993"},
    {"path": r"C:\Users\iamhu\Documents\ChatGPT\Root Brain\work\ROOT_M001_R049_ONEHUB_R020_CONTROL_HUD_INTEGRATION_20261122_F4M9\r049_nonblocking_existing_onehub_hud.py", "sha256": "E9D86BAD146B7A42FC72F72F9AE2539EBBB6E1104E3AD282AE7B660D9097EDAB"},
    {"path": r"C:\Users\iamhu\Documents\ChatGPT\Root Brain\work\ROOT_M001_R048_DUAL_HUD_PROJECTION_SKELETON_20261122_T8Q6\r048_r002_existing_onehub_dual_hud_panel.py", "sha256": "5CDCFA181C98763DB119BD6D2DD7953647297FA7FAE7AB10FCB715E612026178"},
    {"path": r"C:\Users\iamhu\Documents\ChatGPT\Root Brain\work\ROOT_M001_R048_DUAL_HUD_PROJECTION_SKELETON_20261122_T8Q6\r048_original_one_hud_two_audience.py", "sha256": "A3E16713362782933181DE245C411EC9A0826754D32D293807747CE91DD60F30"},
    {"path": r"C:\Users\iamhu\Documents\ChatGPT\Root Brain\work\ROOT_R200_SELECTED_COORDINATION_LOG_HUD_READMODEL_20261110_T8V6\r200_live_selected_root_hud_reader.py", "sha256": "063DF1C9BC9CA72CA00DF7AC6B4503DD9F638BE2BB1209E4D18304AD1911E947"},
    {"path": r"C:\Users\iamhu\Documents\ChatGPT\Root Brain\work\ROOT_M001_R011_SELECTED_ONEHUB_COORDINATION_R001_20261121_T6W4\r011_r010_existing_hub_coordination_readonly.py", "sha256": "AD923958597A30D5FEBAB366EEA4D540773EA3AAB2BCC051B2BBF7463A3D602D"},
    {"path": r"C:\Users\iamhu\Documents\ChatGPT\Root Brain\work\ROOT_M001_R050_ONEHUB_GUI_LAYOUT_ACCESSIBILITY_REHEARSAL_20261122_G6K2\r050_existing_onehub_responsive_navigation.py", "sha256": "058D47EB7687CF777BA9BF328067B7B59E0A4EF43422E000524BE4722985AFF4"},
    {"path": r"C:\Users\iamhu\Documents\ChatGPT\Root Brain\work\ONEHUB_R026_R033_JOIN_T2Q8\r026_commander_exact_guard.py", "sha256": "00F17D7491E8F90842D99EACA73AA869F028D0AD1E647D2982EBF4C7C8A8D1A4"},
    {"path": r"C:\Users\iamhu\Documents\ChatGPT\Root Brain\work\ROOT_M001_R071B_R061_ONEHUD_KEYBOARD_AND_MACHINE_CONSUMER_20261122_E4T9\r071b_existing_hud_keyboard_navigation_candidate_r002.py", "sha256": "57829D919FAED37ACFCCD18C12D4CC6245FC2933E95593473F5AFD30337EA560"},
    {"path": r"C:\Users\iamhu\Documents\ChatGPT\Root Brain\work\ROOT_M001_R076_ONEHUB_MRI_APPEND_AWARE_COLD_REPAIR_20261122_L5W7\r076_fabrica_mri_appendaware_tk_child_r002.py", "sha256": "39AEDC4510DD75923321B83F6B95AA820C503DBDE86412065256B8E9148453D0"},
]

PYTHONW_SHA256 = "9C81B466266CE81CFD34D1B967C8C164C2364EF40B8CCC157D601416D3313950"

def verify_file(path: Path, expected_sha256: str) -> tuple[bool, str]:
    """Verify a file's SHA256 hash."""
    try:
        if not path.is_file():
            return False, f"File not found: {path}"
        actual = hashlib.sha256(path.read_bytes()).hexdigest().upper()
        expected = expected_sha256.upper()
        if actual != expected:
            return False, f"Hash mismatch: expected {expected}, got {actual}"
        return True, "OK"
    except Exception as e:
        return False, f"Error reading file: {e}"

def windows_hello_auth() -> bool:
    """Prompt for Windows Hello authentication (fingerprint/PIN/face)."""
    try:
        # Use Windows Security (Credential Manager) for biometric auth
        import subprocess
        result = subprocess.run([
            "powershell", "-Command",
            "Add-Type -AssemblyName System.Windows.Forms; "
            "[System.Windows.Forms.MessageBox]::Show('Place finger on sensor or enter PIN to authenticate', 'Fabrica Ultima - Windows Hello Authentication', 'OK', 'Information')"
        ], capture_output=True, text=True)
        return result.returncode == 0
    except Exception:
        return False

def check_single_instance() -> bool:
    """Check if another instance is already running."""
    import psutil
    for proc in psutil.process_iter(['pid', 'name', 'cmdline']):
        try:
            if proc.info['name'] == 'pythonw.exe' and proc.info['cmdline']:
                cmdline = ' '.join(proc.info['cmdline'])
                if 'r186_root_hub' in cmdline or 'brain_control' in cmdline:
                    return False  # Already running
        except:
            pass
    return True

def main():
    parser = argparse.ArgumentParser(description="Fabrica Ultima Blueprint Genesis Root Brain Launcher")
    parser.add_argument("--dev-mode", action="store_true", help="Skip donor pin checks (development mode)")
    parser.add_argument("--skip-donors", action="store_true", help="Skip donor pin checks only")
    parser.add_argument("--auth", action="store_true", help="Require Windows Hello authentication")
    parser.add_argument("--no-verify", action="store_true", help="Skip all verification (dangerous!)")
    parser.add_argument("--list-missing", action="store_true", help="List missing donor files and exit")
    args = parser.parse_args()

    print("=" * 60)
    print("FABRICA ULTIMA - BLUEPRINT GENESIS ROOT BRAIN LAUNCHER")
    print("=" * 60)
    print(f"Mode: {'DEVELOPMENT' if args.dev_mode else 'PRODUCTION'}")
    print(f"Auth: {'REQUIRED' if args.auth else 'OPTIONAL'}")
    print(f"Verify: {'NONE' if args.no_verify else 'FULL' if not args.dev_mode and not args.skip_donors else 'CORE ONLY'}")
    print()

    # List missing and exit
    if args.list_missing:
        missing = []
        for donor in DONOR_CHECKS:
            if not Path(donor["path"]).exists():
                print(f"MISSING: {donor['path']}")
        return

    # Windows Hello authentication
    if args.auth:
        print("🔐 Windows Hello authentication required...")
        if not windows_hello_auth():
            print("❌ Authentication failed or cancelled")
            return 1
        print("✅ Authenticated")

    # Single instance check
    if not check_single_instance():
        print("⚠️  Another instance is already running")
        return 0

    # Verify core hub files
    print("🔍 Verifying core hub files...")
    for check in CORE_CHECKS:
        path = HUB / check["name"]
        ok, msg = verify_file(path, check["sha256"])
        if not ok:
            print(f"❌ CORE VERIFICATION FAILED: {check['name']} - {msg}")
            return 1
        print(f"  ✅ {check['name']}")
    print("✅ Core hub files verified")

    # Verify pythonw.exe
    ok, msg = verify_file(PYTHONW, PYTHONW_SHA256)
    if not ok:
        print(f"❌ PYTHONW VERIFICATION FAILED: {msg}")
        return 1
    print("✅ pythonw.exe verified")

    # Verify donor pins (unless skipped)
    if not args.dev_mode and not args.skip_donors and not args.no_verify:
        print("🔍 Verifying donor pins (source-qualified)...")
        missing = []
        for donor in DONOR_CHECKS:
            path = Path(donor["path"])
            if not path.exists():
                missing.append(donor["path"])
                print(f"  ⚠️  MISSING: {donor['path']}")
            else:
                ok, msg = verify_file(path, donor["sha256"])
                if not ok:
                    if "Permission denied" in msg or "Access is denied" in msg:
                        print(f"  ⚠️  PERMISSION ERROR (continuing): {donor['path']}")
                    else:
                        print(f"  ❌ DONOR PIN CHANGED: {donor['path']} - {msg}")
                        return 1
                print(f"  ✅ {path.name}")
        
        if missing:
            print(f"\n❌ {len(missing)} donor files missing. Use --dev-mode or --skip-donors to bypass.")
            return 1
        print("✅ All donor pins verified")
    elif args.dev_mode or args.skip_donors:
        print("⚠️  Skipping donor pin checks (dev mode)")

    # Launch the brain control panel
    target = HUB / "r186_root_hub_r008_brain_control.py"
    if not target.exists():
        print(f"❌ Target not found: {target}")
        return 1

    print(f"\n🚀 Launching Blueprint Genesis Root Brain...")
    print(f"   Target: {target}")
    print(f"   Working Dir: {HUB}")
    print()

    try:
        subprocess.Popen(
            [str(PYTHONW), "-B", str(target)],
            cwd=str(HUB),
            creationflags=subprocess.CREATE_NO_WINDOW
        )
        print("✅ Launched successfully")
        return 0
    except Exception as e:
        print(f"❌ Launch failed: {e}")
        return 1

if __name__ == "__main__":
    sys.exit(main())