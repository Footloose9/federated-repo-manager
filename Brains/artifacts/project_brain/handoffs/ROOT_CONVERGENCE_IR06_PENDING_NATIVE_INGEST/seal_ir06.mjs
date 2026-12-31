import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import crypto from "node:crypto";
import {fileURLToPath} from "node:url";
const root=path.dirname(fileURLToPath(import.meta.url));
const sha=b=>crypto.createHash("sha256").update(b).digest("hex").toUpperCase();
const required=[
 "CHECKPOINT_IR06.json",
 "LOCAL_STAGING_NOT_BRAIN_NATIVE.txt",
 "ROOT_INITIALIZATION_WORKER_HANDOFF.md",
 "ROOT_NATIVE_DEPENDENCY_RECEIPT.json",
 "ROOT_WORKER_PASTE_PROMPT.txt",
 "seal_ir06.mjs"
].sort();
const manifest="IR06_SHA256SUMS.txt";
const pointer="IR06_MANIFEST_SHA256.txt";
const list=fs.readdirSync(root,{withFileTypes:true});
if(list.some(e=>!e.isFile()||e.isSymbolicLink()))throw Error("IR06_UNEXPECTED_DIRECTORY_OR_SYMLINK");
const candidates=list.map(e=>e.name).filter(x=>x!==manifest&&x!==pointer).sort();
if(JSON.stringify(candidates)!==JSON.stringify(required))throw Error("IR06_UNEXPECTED_OR_MISSING_MEMBER");
const bytes=Buffer.from(required.map(n=>sha(fs.readFileSync(path.join(root,n)))+"  "+n).join("\n")+"\n");
const digest=sha(bytes);
const mark=Buffer.from(digest+"  "+manifest+"\n");
const action=process.argv[2];
if(action==="verify"){
 if(!fs.existsSync(path.join(root,manifest))||!fs.existsSync(path.join(root,pointer))
  ||!fs.readFileSync(path.join(root,manifest)).equals(bytes)
  ||!fs.readFileSync(path.join(root,pointer)).equals(mark))
  throw Error("IR06_SEAL_MISMATCH");
 console.log(JSON.stringify({state:"IR06_PORTABLE_HANDOFF_SEAL_PASS",files:required.length,manifest_sha256:digest,native_ingest:false,owner_authority:false}));
 process.exit(0);
}
if(action!=="seal"||fs.existsSync(path.join(root,manifest))||fs.existsSync(path.join(root,pointer)))
 throw Error("WRONG_MODE_OR_ALREADY_SEALED");
fs.writeFileSync(path.join(root,manifest),bytes,{flag:"wx"});
fs.writeFileSync(path.join(root,pointer),mark,{flag:"wx"});
const restore=fs.mkdtempSync(path.join(os.tmpdir(),"ir06-hand-off-copy-"));
try{
 for(const n of required){
  fs.copyFileSync(path.join(root,n),path.join(restore,n));
  if(sha(fs.readFileSync(path.join(root,n)))!==sha(fs.readFileSync(path.join(restore,n))))
   throw Error("IR06_INDEPENDENT_COPY_RESTORE_MISMATCH:"+n);
 }
 console.log(JSON.stringify({state:"IR06_SEAL_AND_COPY_RESTORE_PASS",files:required.length,restored:required.length,
   mismatches:0,manifest_sha256:digest,native_ingest:false,brain_store_mutated:false}));
}finally{fs.rmSync(restore,{recursive:true,force:true});}
