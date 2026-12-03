// Portable Windows checks; all test state is disposable. Never use the old live-workstation gates as npm test.
import fs from 'node:fs';
import path from 'node:path';
import {spawnSync} from 'node:child_process';
const mcp=path.resolve(import.meta.dirname,'..');
const python=process.env.ARK_PYTHON||path.join(mcp,'..','.venv','Scripts','python.exe');
if(!fs.existsSync(python))throw Error('Run setup.ps1 first or set ARK_PYTHON');
const env={...process.env,ARK_PYTHON:python};delete env.ARK_TEST_UPSTREAM;
const quick=process.argv.includes('--quick');
const tests=quick?['audit-contracts','stdio-smoke']:['security-audit','http-security','file-integrity','execution-boundary','indirect-audit','audit-contracts','skills-test','task-audit','task-resources','task-descendant-probe','job-containment','multi-manager','stdio-smoke'];
for(const name of tests){
 console.log('=== '+name);
 const r=spawnSync(process.execPath,[path.join(mcp,'tests',name+'.mjs')],{cwd:mcp,env,stdio:'inherit',timeout:120000,windowsHide:true});
 if(r.error||r.status!==0){console.error('FAILED',name,r.error?.message||r.status);process.exit(1)}
}
if(!quick){
 const r=spawnSync('pwsh',['-NoProfile','-NonInteractive','-File',path.join(mcp,'tests','private-dir-test.ps1')],{cwd:mcp,env,stdio:'inherit',timeout:30000,windowsHide:true});
 if(r.error||r.status!==0)process.exit(1);
}
console.log('PASS portable MCP verification');
