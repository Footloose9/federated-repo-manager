import sys
sys.path.insert(0, r"C:/Users/iamhu/FabricaUltima")

from streaming_assimilation import StreamingAssimilationEngine, run_streaming

engine = StreamingAssimilationEngine(fast_mode=False)  # qualified dedup with SCMFctl/VICReg/Gadfly
roots = [r"R:/ROOT_GENESIS_RECOVERY_STAGING_NONCANONICAL"]  # next root in incremental chain

print(f"Restarting qualified dedup assimilation of ROOT_GENESIS_RECOVERY_STAGING_NONCANONICAL root...")
stats = run_streaming(engine, roots, resume=False)  # fresh scan - new root, no checkpoint exists
print(f"Done. Stats: {stats}")
