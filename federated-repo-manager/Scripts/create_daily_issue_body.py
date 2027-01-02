#!/usr/bin/env python3
"""Create daily run summary issue for RaRa crawler."""
import json
import sys
import os

def main():
    status_path = sys.argv[1]
    body_path = sys.argv[2]
    run_id = sys.argv[3]
    timestamp = sys.argv[4]

    with open(status_path, 'r') as f:
        status = f.read().strip()

    body = f"""## RaRa Crawler Daily Run Summary

Run: {run_id}
Timestamp: {timestamp}

```json
{status}
```"""

    with open(body_path, 'w', encoding='utf-8') as f:
        f.write(body)

if __name__ == '__main__':
    main()