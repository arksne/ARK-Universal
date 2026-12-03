import fs from 'node:fs';import os from 'node:os';import path from 'node:path';import assert from 'node:assert/strict';import {spawn} from 'node:child_process';import {fileURLToPath} from 'node:url';import {TaskManager} from '../src/core/tasks.js';
const delay=ms=>new Promise(r=>setTimeout(r,ms));
if(process.argv[2]==='child'){
 const m=new TaskManager({taskDir:process.argv[3],maxActiveTasks:1});
 while(!fs.existsSync(path.join(process.argv[3],'go')))await delay(20);
 try{
  const t=await m.start({command:process.execPath,args:['-e','setTimeout(()=>{},3000)']});
  console.log('ACCEPTED');const r=await m.wait(t.id,12000);assert.equal(r.status,'completed');
 }catch(e){if(!['TASK_LIMIT','TASK_ADMISSION_BUSY'].includes(e.code))throw e;console.log('REJECTED '+e.code)}
}else{
 const root=fs.mkdtempSync(path.join(os.tmpdir(),'ark-multi-'));
 let pass=0;
 function launch(dir){
  return new Promise((resolve,reject)=>{
   const p=spawn(process.execPath,[fileURLToPath(import.meta.url),'child',dir],{windowsHide:true});
   let out='',err='';p.stdout.on('data',b=>out+=b);p.stderr.on('data',b=>err+=b);p.on('error',reject);p.on('close',code=>code===0?resolve(out.trim()):reject(Error(err)));
  });
 }
 try{
  const dir=path.join(root,'same');const a=new TaskManager({taskDir:dir,maxActiveTasks:1}),b=new TaskManager({taskDir:dir,maxActiveTasks:1});
  let rows=[];
  try{
   rows=await Promise.allSettled([a.start({command:process.execPath,args:['-e','setTimeout(()=>{},3000)']}),b.start({command:process.execPath,args:['-e','setTimeout(()=>{},3000)']})]);
   assert.equal(rows.filter(x=>x.status==='fulfilled').length,1);assert.equal(rows.find(x=>x.status==='rejected').reason.code,'TASK_LIMIT');
  }finally{for(let i=0;i<rows.length;i++)if(rows[i].status==='fulfilled')await [a,b][i].wait(rows[i].value.id,12000)}
  console.log('PASS shared quota two manager instances');pass++;
  const d2=path.join(root,'cross');fs.mkdirSync(d2);
  const jobs=[launch(d2),launch(d2)];await delay(300);fs.writeFileSync(path.join(d2,'go'),'');
  const q=await Promise.all(jobs);assert.equal(q.filter(x=>x==='ACCEPTED').length,1,JSON.stringify(q));assert.equal(q.filter(x=>x.startsWith('REJECTED')).length,1);
  console.log('PASS actual independent process admission');pass++;
  const d3=path.join(root,'stopped'),m=new TaskManager({taskDir:d3,security:{stopped:()=>true}});
  await assert.rejects(m.start({command:process.execPath,args:['-e','throw Error("must not start")']}),e=>e.code==='STOP_ACTIVE');assert.equal(fs.readdirSync(d3).length,0);
  console.log('PASS stop checked before admission');pass++;
  const d4=path.join(root,'lock'),l=new TaskManager({taskDir:d4});
  fs.writeFileSync(path.join(d4,'.admission.lock'),'fixture');
  await assert.rejects(l.start({command:process.execPath}),e=>e.code==='TASK_ADMISSION_BUSY');
  assert.equal(fs.readFileSync(path.join(d4,'.admission.lock'),'utf8'),'fixture');
  console.log('PASS stale lock fails closed');pass++;
  fs.unlinkSync(path.join(d4,'.admission.lock'));fs.mkdirSync(path.join(d4,'t_fixture_abcd'));
  await assert.rejects(l.start({command:process.execPath}),e=>e.code==='TASK_STATE_UNCONFIRMED');
  console.log('PASS incomplete reservation fails closed');pass++;
 }finally{fs.rmSync(root,{recursive:true,force:true})}
 console.log('TOTAL',pass,'/ 5');
}
