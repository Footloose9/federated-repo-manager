import json,sys
sys.path.insert(0,r'C:\Users\iamhu\OpenClaw\project-brain-control-plane')
from src.core.windows_host_resources import observe_windows_host_resources
result=observe_windows_host_resources()
print(json.dumps(result,sort_keys=True))
raise SystemExit(0 if result['status']=='PASS' else 2)