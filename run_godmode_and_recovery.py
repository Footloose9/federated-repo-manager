#!/usr/bin/env python
"""
Run God Mode benchmark AND activate Librarian lineage recovery.
This script:
1. Creates the God Mode system facade (mathematics + librarian)
2. Starts continuous self-simulation (the autonomous work loop)
3. Calls librarian recover_index_from_history() to rebuild the index from bus history
"""

import sys
import os
sys.path.insert(0, r'C:\Users\iamhu\FabricaUltima')

from Faculties.god_mode_faculty import create_god_mode
from Faculties.librarian import create_librarian
from Core.content_store import ContentStore
import tempfile
import json
from datetime import datetime

print("=" * 60)
print("GOD MODE BENCHMARK + LIBRARIAN LINEAGE RECOVERY")
print(f"Started: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
print("=" * 60)

# Step 1: Create the system facade (mathematics + librarian)
print("\n[1/3] Creating system facade...")
tmpdir = tempfile.mkdtemp(prefix='gm_recovery_')
from Core.events import EventBus
content_store = ContentStore(tmpdir)

# We need an event bus - let me check if there's a global one
# or create a temporary one

# Actually, let me try the God Mode creation which sets up everything
try:
    god_mode = create_god_mode(
        event_bus=content_store._bus if hasattr(content_store, '_bus') else None,
        autonomous_engine=None,  # Will use existing engine state
        estate_roots=[r'C:\Users\iamhu\FabricaUltima']
    )
    print(f"    ✓ God Mode created successfully")
    print(f"    - Cycles completed: {god_mode._state.cycles_completed if hasattr(god_mode, '_state') else 'N/A'}")
    print(f"    - God Mode active: {god_mode._god_mode is not None if hasattr(god_mode, '_god_mode') else 'N/A'}")
except Exception as e:
    print(f"    ✗ God Mode creation error: {e}")
    import traceback
    traceback.print_exc()
    sys.exit(1)

# Step 2: Start continuous self-simulation (the autonomous work loop)
print("\n[2/3] Starting God Mode self-simulation (continuous autonomous cycle)...")
try:
    # max_cycles=0 means continuous
    result = god_mode.start_self_simulation(max_cycles=0)
    print(f"    ✓ Self-simulation started: {result}")
except Exception as e:
    print(f"    ✗ Self-simulation error: {e}")
    import traceback
    traceback.print_exc()

# Step 3: Activate Librarian lineage recovery
print("\n[3/3] Activating Librarian lineage recovery from bus history...")
try:
    # Get the librarian from the god mode system facade
    if hasattr(god_mode, '_system_facade') and god_mode._system_facade:
        facade = god_mode._system_facade
        if hasattr(facade, 'librarian') and facade.librarian:
            librarian = facade.librarian
            # Run recover_index_from_history
            result = librarian.recover_index_from_history()
            print(f"    ✓ Librarian recovery completed")
            print(f"    - Added: {result.get('added', 0)} index entries")
            print(f"    - Diagnostics: {len(result.get('diagnostics', []))} events had errors")
            # Save the lineage learning index
            if 'lineage_learning_index' not in dir():
                lineage_index = result
            else:
                lineage_index = lineage_result
        else:
            print("    ⚠ No librarian found in system facade")
    else:
        print("    ⚠ No system facade found")
except Exception as e:
    print(f"    ✗ Librarian recovery error: {e}")
    import traceback
    traceback.print_exc()

print("\n" + "=" * 60)
print("COMPLETE")
print(f"Finished: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
print("=" * 60)