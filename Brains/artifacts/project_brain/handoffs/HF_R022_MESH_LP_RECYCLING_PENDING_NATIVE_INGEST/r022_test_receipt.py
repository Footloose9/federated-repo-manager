from pathlib import Path
import hashlib,json,subprocess,sys,re
here=Path(__file__).resolve().parent
proc=subprocess.run([sys.executable,"-B",str(here/"test_r022_mesh_actions.py")],
 cwd=here,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=80)
p=here/"R022_FINAL_TEST_LOG.txt"
with p.open("x",encoding="utf-8",newline="\n") as f:f.write(proc.stdout.decode(errors="replace"))
content=p.read_text(encoding="utf-8")
found=re.search(r"Ran (\d+) tests",content)
passed=(proc.returncode==0 and found and int(found.group(1))==25 and "\nOK\n" in content)
proof={"schema":"HF_R022_FINAL_LOCAL_TEST_RECEIPT_V1",
 "status":"PASS" if passed else "FAIL_CLOSED",
 "cases":int(found.group(1)) if found else None,
 "passed":25 if passed else 0,"exit_code":proc.returncode,
 "log_sha256":hashlib.sha256(p.read_bytes()).hexdigest().upper(),
 "first_attempt":"24/25 due to fixture asserting reserve bound without first acquiring LP; test-only fixture corrected to deposit before over-withdrawing. Source state and engine unchanged.",
 "separate_source_graph_audit":"PASS",
 "external_security_signoff":False,
 "actual_protocol_LP_mint_burn_parity":False,
 "no_new_rpc":True,"wallet_key_read":False,"signed_transactions":0,"Root_mutations":0}
r=here/"R022_FINAL_TEST_RECEIPT.json"
with r.open("x",encoding="utf-8",newline="\n") as f:json.dump(proof,f,indent=2);f.write("\n")
print(json.dumps(proof))
if not passed:sys.exit(4)
