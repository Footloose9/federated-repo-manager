import fs from "node:fs";
import path from "node:path";
import os from "node:os";
import crypto from "node:crypto";
import {fileURLToPath} from "node:url";

const root=path.dirname(fileURLToPath(import.meta.url));
const sha=b=>crypto.createHash("sha256").update(b).digest("hex").toUpperCase();
const manifest="R022_SHA256SUMS.txt",pointer="R022_MANIFEST_SHA256.txt";
const entries=fs.readdirSync(root,{withFileTypes:true});
if(entries.some(x=>!x.isFile()||x.isSymbolicLink()))throw Error("R022_SYMLINK_OR_SUBDIRECTORY_NOT_PERMITTED");
const names=entries.map(x=>x.name).filter(x=>![manifest,pointer].includes(x)).sort();
if(names.length<20)throw Error("R022_MISSING_EVIDENCE");
const required=["CHECKPOINT_R022.json","R022_CONVERGENCE_AND_STRATEGY_REPORT.md",
"R022_HISTORICAL_MESH_GRAPH.json","R022_SYNTHETIC_RECYCLING_CAUSAL_TRACE.json",
"R022_INDEPENDENT_READONLY_REVIEW.json","R022_FINAL_TEST_RECEIPT.json",
"R022_LEGACY_RESEARCH_RECOVERY_INDEX.json","R023_LEDGER_EVENT_REPLAY_AND_FULL_GRAPH_HANDOFF.md"];
for(const x of required)if(!names.includes(x))throw Error("R022_REQUIRED_MEMBER_ABSENT:"+x);
const bytes=Buffer.from(names.map(n=>sha(fs.readFileSync(path.join(root,n)))+"  "+n).join("\n")+"\n");
const digest=sha(bytes),head=Buffer.from(digest+"  "+manifest+"\n");
const action=process.argv[2];
if(action==="verify"){
 if(!fs.existsSync(path.join(root,manifest))||!fs.existsSync(path.join(root,pointer))
   ||!fs.readFileSync(path.join(root,manifest)).equals(bytes)
   ||!fs.readFileSync(path.join(root,pointer)).equals(head))throw Error("R022_PORTABLE_SEAL_FAILED");
 console.log(JSON.stringify({status:"R022_MANIFEST_AND_CONTENT_VERIFY_PASS",
  member_count:names.length,manifest_sha256:digest,
  Brain_native_admission:false,live_signing:false}));
 process.exit(0);
}
if(action!=="seal"||fs.existsSync(path.join(root,manifest))||fs.existsSync(path.join(root,pointer)))
  throw Error("R022_MODE_OR_ALREADY_SEALED");
fs.writeFileSync(path.join(root,manifest),bytes,{flag:"wx"});
fs.writeFileSync(path.join(root,pointer),head,{flag:"wx"});
const dest=fs.mkdtempSync(path.join(os.tmpdir(),"r022-verify-"));
try{
 for(const name of names){
  fs.copyFileSync(path.join(root,name),path.join(dest,name));
  if(sha(fs.readFileSync(path.join(dest,name)))!==sha(fs.readFileSync(path.join(root,name))))
    throw Error("R022_COPY_RESTORE_SHA_MISMATCH:"+name);
 }
 console.log(JSON.stringify({status:"R022_MANIFEST_SEAL_AND_COPY_RESTORE_PASS",
  member_count:names.length,restored:names.length,mismatches:0,
  manifest_sha256:digest,Root_store_writes:0,market_RPC_calls:0,capital_moved:0}));
}finally{fs.rmSync(dest,{recursive:true,force:true});}
