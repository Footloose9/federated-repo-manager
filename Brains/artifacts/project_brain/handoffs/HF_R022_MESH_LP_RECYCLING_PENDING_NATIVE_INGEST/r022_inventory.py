"""Read-only source-name census. Exclude keys, encrypted media, and private secrets.
Strictly inspect filenames, sizes, and JSON high-level schema. NO network or writes
outside this isolated directory.
"""
from __future__ import annotations
import os,re,json,hashlib
from pathlib import Path
from collections import Counter
BASE=Path(__file__).resolve().parent
ROOTS=[
 Path(r"C:\Users\iamhu\Documents\Codex"),
 Path(r"C:\Users\iamhu\Documents\ProjectBrain"),
 Path(r"C:\Users\iamhu\Documents\RootBrainLocalGit")
]
DENY_NAMES=("key","secret","seed","passphrase","private","credential","password","vault","wallet.json","auth","pem","backup","veracrypt")
SEARCH=("mesh","matrix","liquidity","lp_","amm_","amm-","pools","backtest",
 "historical","ladder","harvest","deposit","withdraw","divine","icube",
 "treasury","xmagnetic","phase5","phase_5","formal_mesh","cause_effect",
 "simulator","graft","hyperfabric","xahau","mXRP","buyback","mint","lattice")
CATEGORY={"backtest":["backtest","simulator","historical_eval","strategy","replay"],
 "mesh":["mesh","matrix","graft","icube","phase5","phase_5","formal_mesh","lattice"],
 "liquidity":["liquidity","amm_","amm-","pool","deposit","withdraw","harvest","lp_"],
 "dex":["ladder","orderbook","book_offers","dex"],
 "record":["cause_effect","timeline","checkpoint","state","receipt"]}
MAX_FILES=90000
def run():
 matches=[]
 totals=Counter()
 for root in ROOTS:
  if not root.is_dir():continue
  count=0
  for base,dirs,files in os.walk(root):
   dirs[:]=[x for x in dirs if not x.startswith(".") and
    x.lower() not in ("node_modules","__pycache__","venv",".git","site-packages","recovery","secrets","vault") and
    not any(k in x.lower() for k in ("private_key","passphrase","secret","credential"))]
   for name in files:
    count+=1
    if count>MAX_FILES:break
    lower=name.lower()
    if any(k in lower for k in DENY_NAMES):continue
    if not any(k in lower for k in SEARCH):continue
    path=Path(base)/name
    try:size=path.stat().st_size
    except OSError:continue
    if size>100000000:continue
    rel=str(path.relative_to(root))
    if rel.startswith("2026-10-23\\HF_PERSONAL_BOT_R022_"):continue
    cats=[c for c,words in CATEGORY.items() if any(w in lower for w in words)]
    totals.update(cats)
    matches.append({"root":str(root),"path":str(path),"name":name,"bytes":size,"tags":cats})
   if count>MAX_FILES:break
  totals[str(root)+"_visited_files"]=count
 matches=sorted(matches,key=lambda x:(-len(x["tags"]),x["path"]))
 out={"schema":"HF_R022_READONLY_FILENAME_DISCOVERY_V1",
  "searched_roots":[str(x) for x in ROOTS],
  "excluded_key_or_secret_like_names":True,
  "matched_file_count":len(matches),"category_counts":dict(totals),
  "selected_evidence_paths":matches[:350],
  "all_matches_scoped_to_source":"FILENAME_ONLY_NOT_CANONICAL_RESEARCH",
  "root_native_admission":False,"network_requests":0}
 target=BASE/"R022_LOCAL_SOURCE_NAME_CENSUS.json"
 with target.open("x",encoding="utf8",newline="\n") as f:json.dump(out,f,indent=2);f.write("\n")
 print(json.dumps({"matched_file_count":len(matches),"totals":dict(totals)},indent=2))
 print("SELECTED_RESEARCH",json.dumps([{"n":x["name"],"p":x["path"]} for x in matches if
  any(w in x["name"].lower() for w in ("mesh_simulator","formal_mesh","cause_effect",
  "historical_eval","backtest","xmagnetic","liquidity_mining","phase5"))][:55],indent=2))
if __name__=="__main__":run()
