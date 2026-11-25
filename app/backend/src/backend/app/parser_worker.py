"""Supervise native parsers. No unbounded in-process fallback is allowed."""
import multiprocessing, os, time, math
from pathlib import Path
from ._security import ResourceLimits, ResourceLimitExceeded, check_limit, no_links, contained, safe_id, native_path
_JOB_HANDLE = None

def impose_limits(limits):
    global _JOB_HANDLE
    if os.name == 'nt':
        import ctypes
        from ctypes import wintypes
        class Basic(ctypes.Structure):
            _fields_=[('ProcessTime',ctypes.c_longlong),('JobTime',ctypes.c_longlong),('Flags',wintypes.DWORD),('MinWS',ctypes.c_size_t),('MaxWS',ctypes.c_size_t),('Active',wintypes.DWORD),('Affinity',ctypes.c_size_t),('Priority',wintypes.DWORD),('Scheduling',wintypes.DWORD)]
        class IO(ctypes.Structure):
            _fields_=[(name,ctypes.c_ulonglong) for name in ('ReadOps','WriteOps','OtherOps','ReadBytes','WriteBytes','OtherBytes')]
        class Extended(ctypes.Structure):
            _fields_=[('Basic',Basic),('IO',IO),('ProcessMemory',ctypes.c_size_t),('JobMemory',ctypes.c_size_t),('PeakProcess',ctypes.c_size_t),('PeakJob',ctypes.c_size_t)]
        kernel=ctypes.WinDLL('kernel32',use_last_error=True)
        kernel.CreateJobObjectW.restype=wintypes.HANDLE
        kernel.SetInformationJobObject.argtypes=[wintypes.HANDLE,ctypes.c_int,ctypes.c_void_p,wintypes.DWORD]
        kernel.AssignProcessToJobObject.argtypes=[wintypes.HANDLE,wintypes.HANDLE]
        kernel.GetCurrentProcess.restype=wintypes.HANDLE
        handle=kernel.CreateJobObjectW(None,None)
        info=Extended();info.Basic.Flags=0x100|0x200|0x2000;info.ProcessMemory=limits.worker_memory;info.JobMemory=limits.worker_memory
        if not handle or not kernel.SetInformationJobObject(handle,9,ctypes.byref(info),ctypes.sizeof(info)) or not kernel.AssignProcessToJobObject(handle,kernel.GetCurrentProcess()):
            raise RuntimeError('Required Windows Job Object isolation is unavailable')
        _JOB_HANDLE=handle
    elif os.name == 'posix':
        import resource
        os.setsid()
        resource.setrlimit(resource.RLIMIT_AS,(limits.worker_memory,limits.worker_memory))
        resource.setrlimit(resource.RLIMIT_CPU,(limits.worker_seconds,limits.worker_seconds))
        resource.setrlimit(resource.RLIMIT_FSIZE,(limits.output_bytes,limits.output_bytes))
    else:raise RuntimeError('Required parser isolation is unsupported on this platform')

def _worker(connection, kwargs, limits):
    try:
        impose_limits(limits)
        from . import parsing
        parsing.ACTIVE_LIMITS=limits
        from ._security import output_budget
        output_budget.set((Path(kwargs["run_dir"]),limits))
        path=no_links(kwargs['pdf_path']);check_limit(limits,'file_bytes',path.stat().st_size)
        pdf = parsing.PDFiumBackend(str(path))
        try:
            check_limit(limits,'document_pages',len(pdf))
            for index in range(len(pdf)):
                width,height=pdf.page_size(index)
                if not math.isfinite(width*height) or min(width,height)<=0:raise ValueError('Invalid PDF page geometry')
                check_limit(limits,'render_pixels',math.ceil(width*height*4))
        finally:
            pdf.close()
        result=parsing._parse_pdf_unisolated(**kwargs)
        doc=result[0]
        check_limit(limits,'document_text',len(doc.full_text))
        check_limit(limits,'document_figures',len(doc.figures))
        connection.send(('ok',result))
    except BaseException as exc:
        connection.send(('error',getattr(exc,'detail',None) or {'code':'parser_worker_failed','message':str(exc)}))
    finally:connection.close()

def _run_parser(kwargs, limits):
    import tempfile, shutil, signal
    root=no_links(kwargs['run_dir']);Path(native_path(root)).mkdir(parents=True,exist_ok=True)
    # Worker writes only into its private temporary tree. Publish after success.
    temporary=tempfile.TemporaryDirectory(prefix='.p-',dir=native_path(root))
    staged=Path(temporary.name.removeprefix('\\\\?\\'))
    original=dict(kwargs);kwargs={**kwargs,'run_dir':staged}
    context=multiprocessing.get_context('spawn');parent,child=context.Pipe(duplex=False)
    from dataclasses import replace
    occupied=sum(p.stat().st_size for p in Path(native_path(root)).rglob('*') if no_links(p).is_file())
    check_limit(limits,'output_bytes',occupied+1)
    worker_limits=replace(limits,output_bytes=limits.output_bytes-occupied)
    process=context.Process(target=_worker,args=(child,kwargs,worker_limits));process.start();child.close()
    started=time.monotonic()
    try:
        while not parent.poll(0.05):
            if not process.is_alive():raise RuntimeError('Parser worker exited without a result (possibly a memory limit)')
            if time.monotonic()-started>limits.worker_seconds:raise ResourceLimitExceeded('worker_seconds',time.monotonic()-started,limits.worker_seconds)
            size=sum(p.stat().st_size for p in Path(native_path(staged)).rglob('*') if p.is_file())
            check_limit(limits,'output_bytes',size)
        # Receiving a large IPC payload must remain subject to the wall clock.
        import concurrent.futures
        receiver=concurrent.futures.ThreadPoolExecutor(max_workers=1)
        pending=receiver.submit(parent.recv)
        try:
            status,result=pending.result(timeout=max(0.01,limits.worker_seconds-(time.monotonic()-started)))
        except concurrent.futures.TimeoutError:
            process.kill()
            raise ResourceLimitExceeded('worker_seconds',time.monotonic()-started,limits.worker_seconds)
        finally:
            receiver.shutdown(wait=False)
        check_limit(limits,'output_bytes',sum(p.stat().st_size for p in Path(native_path(root)).rglob('*') if p.is_file()))
        process.join(timeout=2)
        if status!='ok':
            if result.get('code')=='resource_limit_exceeded':raise ResourceLimitExceeded(result['limit'],result['observed'],result['maximum'])
            raise RuntimeError(result.get('message','Parser failed'))
        # Rebase generated resource paths before publishing a complete new directory.
        doc,diagnostics,paths=result
        def rebase(value):
            if isinstance(value,str):return value.replace(str(staged),str(root))
            if isinstance(value,list):return [rebase(v) for v in value]
            if isinstance(value,dict):return {k:rebase(v) for k,v in value.items()}
            return value
        doc=type(doc).model_validate(rebase(doc.model_dump()))
        from .parsing import get_parsed_dir, persist_parse_artifacts
        source=get_parsed_dir(staged,original['pdf_id']);target=get_parsed_dir(root,original['pdf_id'])
        no_links(target)
        if Path(native_path(target)).exists():raise ValueError('Existing parsed output preserved; use a new run for reparsing')
        for path in Path(native_path(source)).rglob('*.json'):
            import json
            from ._security import _atomic_bytes
            _atomic_bytes(path,json.dumps(rebase(json.loads(path.read_text(encoding='utf-8')))).encode('utf-8'))
        Path(native_path(target.parent)).mkdir(parents=True,exist_ok=True)
        os.rename(native_path(source),native_path(target))
        return doc,diagnostics,rebase(paths)
    finally:
        if os.name=='posix':
            try:os.killpg(process.pid,signal.SIGKILL)
            except ProcessLookupError:pass
        elif process.is_alive():process.kill()
        process.join(timeout=5);parent.close();temporary.cleanup()

# Process-wide accounting also applies when separate runs share the application.
import threading
_parser_condition = threading.Condition()
_active_parsers = 0

def run_parser(kwargs, limits):
    global _active_parsers
    with _parser_condition:
        _parser_condition.wait_for(lambda: _active_parsers < limits.workers)
        _active_parsers += 1
    try:return _run_parser(kwargs, limits)
    finally:
        with _parser_condition:
            _active_parsers -= 1
            _parser_condition.notify_all()


def _image_worker(connection,path,limits):
    try:
        impose_limits(limits)
        from PIL import Image,ImageStat
        path=no_links(path);check_limit(limits,'file_bytes',path.stat().st_size)
        with Image.open(path) as image:
            width,height=image.size;check_limit(limits,'render_pixels',width*height)
            if width<120 or height<120:result=(False,'too_small')
            else:
                grayscale=image.convert('L');stat=ImageStat.Stat(grayscale);extrema=grayscale.getextrema()
                result=(False,'mostly_blank') if extrema[1]-extrema[0]<10 or float(stat.var[0] if stat.var else 0)<8 else (True,'ok')
        connection.send(('ok',result))
    except ResourceLimitExceeded as exc:connection.send(('limit',exc.detail))
    except RuntimeError as exc:connection.send(('error',str(exc)))
    except Exception:connection.send(('ok',(False,'unreadable')))
    finally:connection.close()


def _run_image_check(path,limits):
    import signal
    context=multiprocessing.get_context('spawn');parent,child=context.Pipe(duplex=False)
    process=context.Process(target=_image_worker,args=(child,str(no_links(path)),limits));process.start();child.close()
    try:
        if not parent.poll(limits.worker_seconds):raise ResourceLimitExceeded('worker_seconds',limits.worker_seconds+1,limits.worker_seconds)
        status,result=parent.recv()
        if status=='limit':raise ResourceLimitExceeded(result['limit'],result['observed'],result['maximum'])
        if status=='error':raise RuntimeError(result)
        return result
    finally:
        if os.name=='posix':
            try:os.killpg(process.pid,signal.SIGKILL)
            except ProcessLookupError:pass
        elif process.is_alive():process.kill()
        process.join(timeout=5);parent.close()


def run_image_check(path,limits):
    global _active_parsers
    with _parser_condition:
        _parser_condition.wait_for(lambda: _active_parsers < limits.workers)
        _active_parsers += 1
    try:return _run_image_check(path,limits)
    finally:
        with _parser_condition:
            _active_parsers -= 1
            _parser_condition.notify_all()
