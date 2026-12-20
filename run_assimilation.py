#!/usr/bin/env python3
"""
Fixed runner for streaming_assimilation - processes one root at a time
with proper standalone function call.
"""
import sys
import os
sys.path.insert(0, r'C:/Users/iamhu/FabricaUltima')

from streaming_assimilation import StreamingAssimilationEngine, run_streaming

def main():
    # Roots to assimilate - process ONE at a time for reliability
    roots = [
        'C:/Users/iamhu/Documents/ChatGPT/Root Brain/work',
        'C:/Users/iamhu/Documents/ChatGPT/Root Brain/OwnerCheckpoints',
        'R:/ROOT_GENESIS_RECOVERY_STAGING_NONCANONICAL',
        'R:/FabricaUltima',
        'F:/FabricaUltima',
    ]
    
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', type=str, help='Specific root to process')
    parser.add_argument('--all', action='store_true', help='Process all roots sequentially')
    parser.add_argument('--resume', action='store_true', help='Resume from checkpoints')
    parser.add_argument('--fast', action='store_true', help='Fast mode (hash-only dedup)')
    args = parser.parse_args()
    
    engine = StreamingAssimilationEngine(fast_mode=args.fast)
    
    if args.root:
        roots = [args.root]
    elif not args.all:
        roots = [roots[0]]  # Default to first root only
    
    print(f"Processing roots: {roots}")
    print(f"Fast mode: {args.fast}, Resume: {args.resume}")
    
    # Call the STANDALONE function: run_streaming(engine, roots, resume)
    stats = run_streaming(engine, roots, resume=args.resume)
    print(f"Final stats: {stats}")
    return stats

if __name__ == '__main__':
    main()
