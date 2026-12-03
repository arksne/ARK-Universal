"""Bounded ZIP/TAR extraction into a NEW disposable directory, no links or metadata restoration."""
import json,os,re,stat,sys,tarfile,zipfile
from pathlib import Path
MAX_ENTRIES=10000
MAX_BYTES=512*1024**2
MAX_ARCHIVE=256*1024**2
DEVICE=re.compile(r'^(con|prn|aux|nul|com[1-9¹²³]|lpt[1-9¹²³])(?:\.|$)',re.I)
def parts(name):
    if not isinstance(name,str) or '\\' in name or ':' in name or name.startswith('/') or len(name)>512:raise ValueError('invalid archive path')
    name=name.rstrip('/')
    p=name.split('/')
    if any(not x or x in ('.','..') or x[-1] in ' .' or DEVICE.match(x) or any(ord(c)<32 or c in '<>"|?*' for c in x) for x in p):raise ValueError('ambiguous archive path')
    return p
def extract(src,dst):
    if not src.is_file() or src.stat().st_size>MAX_ARCHIVE:raise ValueError('archive size budget')
    seen={};entries=[];total=0
    def reserve(name,size,isdir):
        nonlocal total
        p=parts(name);key='/'.join(p).casefold()
        if len(entries)>=MAX_ENTRIES or size<0 or total+size>MAX_BYTES:raise ValueError('archive expansion budget')
        if key in seen:raise ValueError('duplicate archive path')
        for i in range(1,len(p)):
            parent='/'.join(p[:i]).casefold()
            if parent in seen and not seen[parent]:raise ValueError('file/directory collision')
        if not isdir and any(k.startswith(key+'/') for k in seen):raise ValueError('file/directory collision')
        seen[key]=isdir;total+=size;return p
    def write(p,size,isdir,stream):
        target=dst.joinpath(*p)
        if isdir:
            target.mkdir(parents=True,exist_ok=True);return
        target.parent.mkdir(parents=True,exist_ok=True)
        n=0
        with stream, target.open('xb') as out:
            while True:
                b=stream.read(65536)
                if not b:break
                n+=len(b)
                if n>size:raise ValueError('archive entry exceeds declared size')
                out.write(b)
        if n!=size:raise ValueError('archive entry size mismatch')
    if src.suffix.lower()=='.zip':
        with zipfile.ZipFile(src) as z:
            for e in z.infolist():
                mode=(e.external_attr>>16)&0xffff
                typ=stat.S_IFMT(mode)
                if typ not in (0,stat.S_IFREG,stat.S_IFDIR) or e.external_attr&0x400 or e.flag_bits&1:raise ValueError('linked, special or encrypted ZIP entry')
                isdir=e.is_dir()
                if typ==stat.S_IFDIR and not isdir:raise ValueError('directory marker mismatch')
                p=reserve(e.filename,e.file_size,isdir);entries.append((p,e,isdir))
            for p,e,isdir in entries:write(p,e.file_size,isdir,None if isdir else z.open(e))
    elif src.name.lower().endswith(('.tar','.tar.gz','.tgz')):
        with tarfile.open(src,'r:*') as t:
            for e in t:
                if not (e.isfile() or e.isdir()) or e.issparse():raise ValueError('linked or special TAR entry')
                p=reserve(e.name,e.size,e.isdir());entries.append((p,e,e.isdir()))
            for p,e,isdir in entries:write(p,e.size,isdir,None if isdir else t.extractfile(e))
    else:raise ValueError('unsupported archive format')
    return {'pass':True,'entries':len(entries),'bytes':total}
if __name__=='__main__':
    try:
        src,dst=map(Path,sys.argv[1:])
        if not dst.is_dir() or any(dst.iterdir()):raise ValueError('empty staging directory required')
        print(json.dumps(extract(src,dst)))
    except Exception as e:
        print(json.dumps({'pass':False,'error':str(e)}),file=sys.stderr);sys.exit(1)
