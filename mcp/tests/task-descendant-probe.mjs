/** Regression gate A22. Isolated, bounded, self-terminating test processes only. */
import {TaskManager} from '../src/core/tasks.js';
import fs from 'node:fs';import os from 'node:os';import path from 'node:path';
const root=fs.mkdtempSync(path.join(os.tmpdir(),'ark-descendant-audit-'));
const m=new TaskManager({taskDir:path.join(root,'tasks')});
const started=path.join(root,'started'),finished=path.join(root,'finished');
const script=path.join(root,'fixture.cjs'),sub=path.join(root,'child.cjs');
fs.writeFileSync(sub,'const fs=require("fs");fs.writeFileSync(process.argv[2],"started");setTimeout(()=>fs.writeFileSync(process.argv[3],"finished"),4000)');
fs.writeFileSync(script,'const cp=require("child_process").spawn(process.execPath,[process.argv[2],process.argv[3],process.argv[4]],{stdio:"ignore",windowsHide:true,detached:true});cp.unref();setTimeout(()=>{},9000)');
const delay=ms=>new Promise(r=>setTimeout(r,ms));
try {
 const t=await m.start({command:process.execPath,args:[script,sub,started,finished]});
 for(let i=0;i<80&&!fs.existsSync(started);i++)await delay(50);
 if(!fs.existsSync(started)){console.log('NOT_TESTED: descendant did not start');await m.wait(t.id,10000);process.exitCode=2;}
 else {
  const c=await m.cancel(t.id);
  for(let i=0;i<100&&!fs.existsSync(finished);i++)await delay(50);
  const survived=fs.existsSync(finished);
  console.log(JSON.stringify({direct_child:c.status,direct_confirmed:c.confirmed,descendant_survived:survived,tree_confirmed:c.tree_confirmed,pass:c.confirmed===true&&c.tree_confirmed===true&&!survived}));
  process.exitCode=c.confirmed===true&&c.tree_confirmed===true&&!survived?0:1;
 }
} finally {await delay(200);fs.rmSync(root,{recursive:true,force:true});}