"""ARK resumable local pipeline. Only explicit, trusted project scripts are executed."""
import argparse, hashlib, json, os, pathlib, re, subprocess, sys, time, contextlib
def inside(root, value):
    if not isinstance(value,str) or not value or pathlib.Path(value).is_absolute():
        raise ValueError("Expected project-relative path")
    p=(root/value).resolve()
    if not p.is_relative_to(root): raise ValueError("Path escapes project: "+value)
    return p
def sha(p):
    h=hashlib.sha256()
    with p.open("rb") as f:
        for block in iter(lambda:f.read(1024*1024),b""):h.update(block)
    return h.hexdigest()
def atomic(p,data):
    tmp=p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data,indent=2,ensure_ascii=False),encoding="utf8")
    os.replace(tmp,p)
def load(p):
    return json.loads(p.read_text(encoding="utf-8-sig"))
def status(root):
    p=pathlib.Path(root).resolve()/".ark"/"state.json"
    return load(p) if p.exists() else {"status":"not_started","stages":{}}
@contextlib.contextmanager
def locked(p):
    p.parent.mkdir(parents=True,exist_ok=True)
    f=p.open("a+b")
    try:
        f.seek(0,2)
        if not f.tell(): f.write(b"0");f.flush()
        f.seek(0)
        if os.name=="nt":
            import msvcrt
            try: msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
            except OSError as e: raise RuntimeError("Pipeline already running") from e
        else:
            import fcntl
            fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield
    finally:
        f.close()
def artifact(p):
    if not p.is_file() or p.stat().st_size==0: raise ValueError("Missing or empty artifact: "+str(p))
    return {"sha256":sha(p),"bytes":p.stat().st_size}
def blender_exe():
    candidates=[]
    if os.environ.get("ARK_BLENDER_EXE"):candidates.append(pathlib.Path(os.environ["ARK_BLENDER_EXE"]))
    import shutil
    found=shutil.which("blender")
    if found:candidates.append(pathlib.Path(found))
    for disk in (pathlib.Path("D:/"),pathlib.Path("C:/Program Files/Blender Foundation")):
        if disk.exists():candidates.extend(sorted(disk.glob("blender*/blender.exe"),reverse=True));candidates.extend(sorted(disk.glob("Blender*/blender.exe"),reverse=True))
    for p in candidates:
        if p.is_file():return str(p)
    raise ValueError("Blender not found; set ARK_BLENDER_EXE")
def stage_command(engine, script, blend=None, executable=None):
    if engine == "python":
        return [sys.executable, str(script)]
    return [executable or blender_exe(), "-b", "--factory-startup", "--disable-autoexec",
            *([str(blend)] if blend else []), "--python-exit-code", "1", "-P", str(script)]

def toolchain_fingerprint(engine, executable=None):
    exe=pathlib.Path(executable or sys.executable).resolve()
    result={"path":str(exe),"binary":artifact(exe),
            "runner_sha256":sha(pathlib.Path(__file__).resolve()),
            "python":sys.version,"platform":sys.platform}
    if engine=="blender":
        version=subprocess.run([str(exe),"--version"],capture_output=True,text=True,check=True,timeout=30)
        result["blender_version"]=version.stdout.strip()
    return result

def run_stage(cmd, root, log, timeout):
    """On Windows, contain the stage and all descendants in a kill-on-close job.
    A waiting launcher cannot execute the stage before successful assignment.
    """
    if os.name != "nt":
        return subprocess.run(cmd,cwd=root,stdout=log,stderr=subprocess.STDOUT,timeout=timeout).returncode
    import ctypes
    from ctypes import wintypes
    class BasicLimits(ctypes.Structure):
        _fields_=[("PerProcessUserTimeLimit",ctypes.c_longlong),
                  ("PerJobUserTimeLimit",ctypes.c_longlong),
                  ("LimitFlags",wintypes.DWORD),
                  ("MinimumWorkingSetSize",ctypes.c_size_t),
                  ("MaximumWorkingSetSize",ctypes.c_size_t),
                  ("ActiveProcessLimit",wintypes.DWORD),
                  ("Affinity",ctypes.c_size_t),
                  ("PriorityClass",wintypes.DWORD),
                  ("SchedulingClass",wintypes.DWORD)]
    class IOCounters(ctypes.Structure):
        _fields_=[(n,ctypes.c_ulonglong) for n in
                  ("ReadOperationCount","WriteOperationCount","OtherOperationCount",
                   "ReadTransferCount","WriteTransferCount","OtherTransferCount")]
    class ExtendedLimits(ctypes.Structure):
        _fields_=[("BasicLimitInformation",BasicLimits),("IoInfo",IOCounters),
                  ("ProcessMemoryLimit",ctypes.c_size_t),("JobMemoryLimit",ctypes.c_size_t),
                  ("PeakProcessMemoryUsed",ctypes.c_size_t),("PeakJobMemoryUsed",ctypes.c_size_t)]
    k=ctypes.WinDLL("kernel32",use_last_error=True)
    k.CreateJobObjectW.argtypes=[ctypes.c_void_p,wintypes.LPCWSTR]
    k.CreateJobObjectW.restype=wintypes.HANDLE
    k.SetInformationJobObject.argtypes=[wintypes.HANDLE,ctypes.c_int,ctypes.c_void_p,wintypes.DWORD]
    k.SetInformationJobObject.restype=wintypes.BOOL
    k.AssignProcessToJobObject.argtypes=[wintypes.HANDLE,wintypes.HANDLE]
    k.AssignProcessToJobObject.restype=wintypes.BOOL
    k.CloseHandle.argtypes=[wintypes.HANDLE]
    k.CloseHandle.restype=wintypes.BOOL
    job=k.CreateJobObjectW(None,None)
    if not job: raise ctypes.WinError(ctypes.get_last_error())
    proc=None
    try:
        limits=ExtendedLimits()
        limits.BasicLimitInformation.LimitFlags=0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not k.SetInformationJobObject(job,9,ctypes.byref(limits),ctypes.sizeof(limits)):
            raise ctypes.WinError(ctypes.get_last_error())
        launcher=("import sys,subprocess; "
                  "sys.exit(subprocess.call(sys.argv[1:],stdin=subprocess.DEVNULL) "
                  "if sys.stdin.buffer.read(1)==b'G' else 125)")
        proc=subprocess.Popen([sys.executable,"-c",launcher,*cmd],cwd=root,
                              stdin=subprocess.PIPE,stdout=log,stderr=subprocess.STDOUT)
        if not k.AssignProcessToJobObject(job,wintypes.HANDLE(int(proc._handle))):
            raise ctypes.WinError(ctypes.get_last_error())
        proc.stdin.write(b"G")
        proc.stdin.close()
        return proc.wait(timeout=timeout)
    finally:
        # The non-inheritable job handle also closes on a forced parent exit.
        k.CloseHandle(job)
        if proc is not None:
            if proc.stdin and not proc.stdin.closed: proc.stdin.close()
            if proc.poll() is None: proc.kill()
            proc.wait()

def validate_qa(path, allowed):
    try:
        report=load(path)
    except (OSError, ValueError) as e:
        raise ValueError("QA report unreadable: "+str(e)) from e
    if not isinstance(report,dict):
        raise ValueError("QA report must be an object")
    for key in ("errors","warnings"):
        values=report.get(key)
        if not isinstance(values,list) or any(not isinstance(v,str) for v in values):
            raise ValueError("QA report requires string array: "+key)
    if report.get("ok") is not True or report.get("pass") is not True or report["errors"]:
        raise ValueError("QA rejected: "+repr(report["errors"]))
    unexpected=[w for w in report["warnings"] if w not in allowed]
    if unexpected:
        raise ValueError("QA unapproved warnings: "+repr(unexpected))

def run(root):
    root=pathlib.Path(root).resolve()
    meta=inside(root,".ark");meta.mkdir(exist_ok=True)
    with locked(meta/"lock"):
        manifest=load(inside(root,"pipeline.json"))
        stages=manifest["stages"]
        if not isinstance(stages,list) or not 1<=len(stages)<=64:raise ValueError("Expected 1-64 stages")
        ids=set(); outputs=set(); scripts=set(); prepared=[]
        for s in stages:
            i=s["id"]
            if not isinstance(i,str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}",i) or i in ids:raise ValueError("Invalid/duplicate stage id")
            ids.add(i)
            script=inside(root,s["script"]);scripts.add(script)
            if script.suffix.lower()!=".py" or not script.is_file():raise ValueError("Missing Python script")
            if s.get("engine") not in ("python","blender"):raise ValueError("Invalid engine")
            if not isinstance(s.get("outputs"),list) or not s["outputs"]:raise ValueError("Stage requires outputs")
            out=[inside(root,x) for x in s["outputs"]]
            if len(set(out))!=len(out) or any(x in outputs or x.is_relative_to(meta) or x==root/"pipeline.json" for x in out):raise ValueError("Invalid/duplicate output")
            outputs.update(out)
            inp=[inside(root,x) for x in s.get("inputs",[])]
            blend=inside(root,s["blend"]) if s.get("blend") else None
            if blend: inp.append(blend)
            if blend and s["engine"]!="blender":raise ValueError("blend requires Blender engine")
            timeout=int(s.get("timeout_s",300))
            if not 1<=timeout<=3600:raise ValueError("Invalid timeout")
            gate=inside(root,s["qa_report"]) if "qa_report" in s else None
            allowed=s.get("allow_warnings",[])
            if gate is not None and (gate not in out or gate.suffix.lower()!=".json"):
                raise ValueError("QA report must be a declared JSON output")
            if not isinstance(allowed,list) or any(not isinstance(w,str) for w in allowed):
                raise ValueError("QA allow_warnings must be a string array")
            if allowed and gate is None:
                raise ValueError("QA warnings require a QA report")
            prepared.append((s,script,out,inp,blend,timeout,gate,allowed))
        if scripts&outputs:raise ValueError("Output overwrites stage script")
        state=status(root)
        state["stages"]={k:v for k,v in state.get("stages",{}).items() if k in ids}
        state["status"]="running";atomic(meta/"state.json",state)
        chain=""
        fingerprints={}
        executables={}
        for index,(s,script,out,inp,blend,timeout,gate,allowed) in enumerate(prepared):
            i=s["id"]
            try:
                engine=s["engine"]
                if engine not in fingerprints:
                    exe=blender_exe() if engine=="blender" else sys.executable
                    executables[engine]=exe
                    fingerprints[engine]=toolchain_fingerprint(engine,exe)
                signature=hashlib.sha256(json.dumps([s,sha(script),[(str(x),artifact(x)) for x in inp],chain,fingerprints[engine]],sort_keys=True).encode()).hexdigest()
                old=state["stages"].get(i,{})
                try: current={str(x.relative_to(root)):artifact(x) for x in out}
                except (OSError,ValueError):current={}
                if old.get("status")=="pass" and old.get("signature")==signature and old.get("artifacts")==current and current:
                    if gate is not None: validate_qa(gate,allowed)
                    chain=hashlib.sha256(json.dumps([signature,current],sort_keys=True).encode()).hexdigest()
                    print("SKIP",i,flush=True);continue
                before={x:x.stat().st_mtime_ns if x.exists() else None for x in out}
                state["stages"][i]={"status":"running","signature":signature,"started":time.time()}
                atomic(meta/"state.json",state)
                log=meta/(i+".log")
                cmd=stage_command(engine,script,blend,executables[engine])
                with log.open("wb") as f:
                    exit_code=run_stage(cmd,root,f,timeout)
                if exit_code:raise RuntimeError("Exit code "+str(exit_code))
                current={str(x.relative_to(root)):artifact(x) for x in out}
                if any(x.stat().st_mtime_ns==before[x] for x in out):raise ValueError("Stage did not rewrite declared output")
                if gate is not None: validate_qa(gate,allowed)
                state["stages"][i]={"status":"pass","signature":signature,"artifacts":current,"log":str(log.relative_to(root)),"finished":time.time()}
                chain=hashlib.sha256(json.dumps([signature,current],sort_keys=True).encode()).hexdigest()
                print("PASS",i,flush=True)
            except Exception as e:
                state["stages"][i]={"status":"fail","error":str(e),"log":".ark/"+i+".log"}
                for later in prepared[index+1:]:
                    state["stages"].pop(later[0]["id"],None)
                state["status"]="failed";atomic(meta/"state.json",state)
                print("FAIL",i,str(e),flush=True);return False
            atomic(meta/"state.json",state)
        state["status"]="completed";atomic(meta/"state.json",state);return True
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("command",choices=["run","resume","status"]);p.add_argument("project");a=p.parse_args()
    if a.command=="status":print(json.dumps(status(a.project),ensure_ascii=False,indent=2))
    else:sys.exit(0 if run(a.project) else 1)
