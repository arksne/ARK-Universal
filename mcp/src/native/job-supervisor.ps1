# Windows task containment supervisor. No unsupervised fallback.
param([Parameter(Mandatory=$true)][string]$NodeExe,[Parameter(Mandatory=$true)][string]$Runner,[Parameter(Mandatory=$true)][string]$TaskDir)
$ErrorActionPreference='Stop'
$cfg=Get-Content -LiteralPath (Join-Path $TaskDir 'cmd.json') -Raw -Encoding utf8|ConvertFrom-Json
if($cfg.task_id -ne (Split-Path $TaskDir -Leaf) -or !$cfg.run_id){throw 'Invalid task identity'}
function Receipt($name,$data){
 $data.task_id=$cfg.task_id;$data.run_id=$cfg.run_id;$data.runner_pid=$PID
 $dest=Join-Path $TaskDir $name;$tmp="$dest.$PID.tmp"
 [IO.File]::WriteAllText($tmp,($data|ConvertTo-Json -Depth 8 -Compress),[Text.UTF8Encoding]::new($false))
 [IO.File]::Move($tmp,$dest,$true)
}
$job=$null;$canceled=$false;$timedOut=$false;$logsComplete=$false;$logsTruncated=$false;$launched=$false;$treeConfirmed=$false;$failure=$null;$code=-1;$signal=$null
try{
 # Do not execute anything until the launcher persisted the owner identity.
 $launchPath=Join-Path $TaskDir 'launch.json';$launch=$null
 for($i=0;$i -lt 100;$i++){
  if(Test-Path -LiteralPath $launchPath){try{$launch=Get-Content -LiteralPath $launchPath -Raw -Encoding utf8|ConvertFrom-Json}catch{}}
  if($launch){break}
  Start-Sleep -Milliseconds 50
 }
 if(!$launch -or $launch.task_id -ne $cfg.task_id -or $launch.run_id -ne $cfg.run_id -or $launch.runner_pid -ne $PID){throw 'Launch identity not committed'}
 Add-Type -TypeDefinition @'
using System;
using System.Text;
using System.Runtime.InteropServices;
using System.ComponentModel;
using System.Threading;
public sealed class ArkJob : IDisposable {
 [StructLayout(LayoutKind.Sequential)] struct Basic {
  public long PerProcessUserTimeLimit,PerJobUserTimeLimit; public uint LimitFlags;
  public UIntPtr MinimumWorkingSetSize,MaximumWorkingSetSize; public uint ActiveProcessLimit;
  public UIntPtr Affinity; public uint PriorityClass,SchedulingClass;
 }
 [StructLayout(LayoutKind.Sequential)] struct IO { public ulong ReadOperationCount,WriteOperationCount,OtherOperationCount,ReadTransferCount,WriteTransferCount,OtherTransferCount; }
 [StructLayout(LayoutKind.Sequential)] struct Extended { public Basic BasicLimitInformation;public IO IoInfo;public UIntPtr ProcessMemoryLimit,JobMemoryLimit,PeakProcessMemoryUsed,PeakJobMemoryUsed; }
 [StructLayout(LayoutKind.Sequential)] struct CpuRate {public uint ControlFlags,Rate;}
 [StructLayout(LayoutKind.Sequential)] struct Accounting {
  public long TotalUserTime,TotalKernelTime,ThisPeriodTotalUserTime,ThisPeriodTotalKernelTime;
  public uint TotalPageFaultCount,TotalProcesses,ActiveProcesses,TotalTerminatedProcesses;
 }
 [StructLayout(LayoutKind.Sequential,CharSet=CharSet.Unicode)] struct Startup {
  public uint cb; public string reserved,desktop,title;public uint x,y,xSize,ySize,xCountChars,yCountChars,fillAttribute,flags;
  public ushort showWindow,cbReserved2;public IntPtr reserved2,stdInput,stdOutput,stdError;
 }
 [StructLayout(LayoutKind.Sequential)] struct StartupEx {public Startup startup;public IntPtr attributes;}
 [StructLayout(LayoutKind.Sequential)] struct Info {public IntPtr process,thread;public uint processId,threadId;}
 [DllImport("kernel32.dll",SetLastError=true,CharSet=CharSet.Unicode)] static extern IntPtr CreateJobObject(IntPtr a,string n);
 [DllImport("kernel32.dll",SetLastError=true)] static extern bool SetInformationJobObject(IntPtr j,int c,ref Extended i,uint l);
 [DllImport("kernel32.dll",SetLastError=true)] static extern bool QueryInformationJobObject(IntPtr j,int c,out Accounting i,uint l,IntPtr ret);
 [DllImport("kernel32.dll",EntryPoint="SetInformationJobObject",SetLastError=true)] static extern bool SetCpu(IntPtr j,int c,ref CpuRate i,uint l);
 [DllImport("kernel32.dll",EntryPoint="QueryInformationJobObject",SetLastError=true)] static extern bool QueryLimits(IntPtr j,int c,out Extended i,uint l,IntPtr ret);
 [DllImport("kernel32.dll",EntryPoint="QueryInformationJobObject",SetLastError=true)] static extern bool QueryCpu(IntPtr j,int c,out CpuRate i,uint l,IntPtr ret);
 [DllImport("kernel32.dll",SetLastError=true,CharSet=CharSet.Unicode)] static extern bool CreateProcessW(string app,StringBuilder cmd,IntPtr pa,IntPtr ta,bool inherit,uint flags,IntPtr env,string cwd,ref StartupEx si,out Info pi);
 [DllImport("kernel32.dll",SetLastError=true)] static extern bool InitializeProcThreadAttributeList(IntPtr list,int count,uint flags,ref IntPtr size);
 [DllImport("kernel32.dll",SetLastError=true)] static extern bool UpdateProcThreadAttribute(IntPtr list,uint flags,IntPtr attr,IntPtr value,IntPtr size,IntPtr prev,IntPtr ret);
 [DllImport("kernel32.dll")] static extern void DeleteProcThreadAttributeList(IntPtr list);
 [DllImport("kernel32.dll",SetLastError=true)] static extern bool IsProcessInJob(IntPtr p,IntPtr j,out bool result);
 [DllImport("kernel32.dll",SetLastError=true)] static extern uint ResumeThread(IntPtr t);
 [DllImport("kernel32.dll",SetLastError=true)] static extern bool TerminateProcess(IntPtr p,uint code);
 [DllImport("kernel32.dll",SetLastError=true)] static extern bool TerminateJobObject(IntPtr j,uint code);
 [DllImport("kernel32.dll",SetLastError=true)] static extern uint WaitForSingleObject(IntPtr p,uint ms);
 [DllImport("kernel32.dll",SetLastError=true)] static extern bool CloseHandle(IntPtr h);
 IntPtr job,process; public uint RunnerPid {get;private set;} public ulong MemoryLimit {get;private set;} public uint ProcessLimit {get;private set;} public uint CpuLimit {get;private set;}
 static void Check(bool ok){if(!ok)throw new Win32Exception(Marshal.GetLastWin32Error());}
 public ArkJob(string exe,string runner,string dir,ulong memory,uint processes,uint cpu){
  if(exe.Contains("\"")||runner.Contains("\"")||dir.Contains("\""))throw new ArgumentException("Invalid path");
  Info pi=new Info();IntPtr list=IntPtr.Zero,value=IntPtr.Zero;bool initialized=false;
  try{
   job=CreateJobObject(IntPtr.Zero,null);Check(job!=IntPtr.Zero);
   Extended lim=new Extended();lim.BasicLimitInformation.LimitFlags=0x2000|0x200|0x8; // kill-on-close, job commit limit, active process limit
   lim.JobMemoryLimit=new UIntPtr(memory);lim.BasicLimitInformation.ActiveProcessLimit=processes;
   Check(SetInformationJobObject(job,9,ref lim,(uint)Marshal.SizeOf<Extended>()));
   CpuRate rate=new CpuRate();rate.ControlFlags=1|4;rate.Rate=cpu;
   Check(SetCpu(job,15,ref rate,(uint)Marshal.SizeOf<CpuRate>()));
   Extended got;CpuRate gotCpu;
   Check(QueryLimits(job,9,out got,(uint)Marshal.SizeOf<Extended>(),IntPtr.Zero));
   Check(QueryCpu(job,15,out gotCpu,(uint)Marshal.SizeOf<CpuRate>(),IntPtr.Zero));
   if((got.BasicLimitInformation.LimitFlags&0x2208)!=0x2208||got.JobMemoryLimit.ToUInt64()!=memory||got.BasicLimitInformation.ActiveProcessLimit!=processes||(gotCpu.ControlFlags&5)!=5||gotCpu.Rate!=cpu)throw new InvalidOperationException("Job resource limits not confirmed");
   MemoryLimit=got.JobMemoryLimit.ToUInt64();ProcessLimit=got.BasicLimitInformation.ActiveProcessLimit;CpuLimit=gotCpu.Rate;
   IntPtr size=IntPtr.Zero;InitializeProcThreadAttributeList(IntPtr.Zero,1,0,ref size);
   if(size==IntPtr.Zero)throw new Win32Exception(Marshal.GetLastWin32Error());
   list=Marshal.AllocHGlobal(size);Check(InitializeProcThreadAttributeList(list,1,0,ref size));initialized=true;
   value=Marshal.AllocHGlobal(IntPtr.Size);Marshal.WriteIntPtr(value,job);
   // JOB_LIST attaches atomically at CreateProcess, including supervisor crash during startup.
   Check(UpdateProcThreadAttribute(list,0,new IntPtr(0x2000d),value,new IntPtr(IntPtr.Size),IntPtr.Zero,IntPtr.Zero));
   StartupEx si=new StartupEx();si.startup.cb=(uint)Marshal.SizeOf<StartupEx>();si.attributes=list;
   // Suspended creation; no user code runs until verified assignment.
   StringBuilder command=new StringBuilder("\""+exe+"\" \""+runner+"\" \""+dir.TrimEnd('\\')+"\"");
   Check(CreateProcessW(exe,command,IntPtr.Zero,IntPtr.Zero,false,0x08080004,IntPtr.Zero,null,ref si,out pi));
   process=pi.process;RunnerPid=pi.processId;
   bool member;Check(IsProcessInJob(process,job,out member));if(!member)throw new InvalidOperationException("Job assignment not verified");
   Check(ResumeThread(pi.thread)!=0xffffffff);
  }catch{
   if(process!=IntPtr.Zero){TerminateProcess(process,1);WaitForSingleObject(process,5000);}
   Dispose();throw;
  }finally{if(pi.thread!=IntPtr.Zero)CloseHandle(pi.thread);if(initialized)DeleteProcThreadAttributeList(list);if(list!=IntPtr.Zero)Marshal.FreeHGlobal(list);if(value!=IntPtr.Zero)Marshal.FreeHGlobal(value);}
 }
 public bool Exited(){uint r=WaitForSingleObject(process,0);if(r==0)return true;if(r==258)return false;throw new Win32Exception();}
 public uint Active(){Accounting a;Check(QueryInformationJobObject(job,1,out a,(uint)Marshal.SizeOf<Accounting>(),IntPtr.Zero));return a.ActiveProcesses;}
 public void Drain(){
  if(Active()!=0)Check(TerminateJobObject(job,1));
  for(int i=0;i<100;i++){if(Active()==0)return;Thread.Sleep(50);}
  throw new InvalidOperationException("Job did not drain");
 }
 public void Dispose(){if(job!=IntPtr.Zero){CloseHandle(job);job=IntPtr.Zero;}if(process!=IntPtr.Zero){CloseHandle(process);process=IntPtr.Zero;}}
}
'@
 $limit=if($null -eq $cfg.max_runtime_ms){1800000}else{[long]$cfg.max_runtime_ms}
 if($limit -lt 1000 -or $limit -gt 14400000){throw 'Invalid task runtime budget'}
 $memory=if($null -eq $cfg.max_job_memory_bytes){[ulong]4294967296}else{[ulong]$cfg.max_job_memory_bytes}
 $processes=if($null -eq $cfg.max_job_processes){[uint]32}else{[uint]$cfg.max_job_processes}
 $cpu=if($null -eq $cfg.max_job_cpu_rate){[uint]7500}else{[uint]$cfg.max_job_cpu_rate}
 if($memory -lt 134217728 -or $memory -gt 17179869184 -or $processes -lt 4 -or $processes -gt 128 -or $cpu -lt 100 -or $cpu -gt 10000){throw 'Invalid native job resource budget'}
 $env:ARK_JOB_OWNER_PID=[string]$PID
 $job=[ArkJob]::new($NodeExe,$Runner,$TaskDir,$memory,$processes,$cpu);$launched=$true
 Receipt 'containment.json' @{mode='windows_job';contained_runner_pid=$job.RunnerPid;assigned_before_execution=$true;resource_limits_verified=$true;max_job_memory_bytes=$job.MemoryLimit;max_job_processes=$job.ProcessLimit;max_job_cpu_rate=$job.CpuLimit}
 $control=Join-Path $TaskDir 'control.json'
 $clock=[Diagnostics.Stopwatch]::StartNew()
 while(!$job.Exited()){
  if($clock.ElapsedMilliseconds -ge $limit){
   $timedOut=$true;$failure='Task wall-clock budget exceeded';$job.Drain();$treeConfirmed=$true;break
  }
  if(Test-Path -LiteralPath $control){
   $req=$null;try{$req=Get-Content -LiteralPath $control -Raw -Encoding utf8|ConvertFrom-Json}catch{}
   if($req -and $req.task_id -eq $cfg.task_id -and $req.run_id -eq $cfg.run_id -and $req.request_id -match '^[a-f0-9-]{36}$' -and $req.action -eq 'cancel'){
    $canceled=$true
    $job.Drain();$treeConfirmed=$true
    Receipt ("ack-"+$req.request_id+".json") @{request_id=$req.request_id;ok=$true;tree_confirmed=$true}
    break
   }
  }
  Start-Sleep -Milliseconds 80
 }
 if(!$treeConfirmed){$job.Drain();$treeConfirmed=$true}
 if(!$canceled -and !$timedOut){
  $pending=Get-Content -LiteralPath (Join-Path $TaskDir 'runner-exit.json') -Raw -Encoding utf8|ConvertFrom-Json
  if($pending.task_id -ne $cfg.task_id -or $pending.run_id -ne $cfg.run_id -or $pending.runner_pid -ne $PID -or $pending.contained_runner_pid -ne $job.RunnerPid){throw 'Unbound runner receipt'}
  $code=[int]$pending.exit_code;$failure=$pending.error;$signal=$pending.signal;$logsComplete=($pending.logs_complete -eq $true);$logsTruncated=($pending.logs_truncated -eq $true)
 }
}catch{
 $failure=$_.Exception.Message
 if($job){try{$job.Drain();$treeConfirmed=$true}catch{$treeConfirmed=$false}}
 elseif(!$launched){$treeConfirmed=$false} # fail closed; no success receipt for failed launch
}finally{if($job){$job.Dispose()}}
Receipt 'exit.json' @{exit_code=$code;canceled=($canceled -and $treeConfirmed);ended_at=[DateTime]::UtcNow.ToString('o');error=$failure;signal=$signal;tree_confirmed=$treeConfirmed;containment='windows_job';launch_confirmed=$launched;contained_runner_pid=$(if($job){$job.RunnerPid}else{$null});logs_complete=(!$canceled -and !$timedOut -and !$failure -and $launched -and $logsComplete);logs_truncated=$logsTruncated;timed_out=$timedOut}
