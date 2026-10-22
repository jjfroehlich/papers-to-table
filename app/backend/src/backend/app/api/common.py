from __future__ import annotations

import os
import pathlib
import subprocess
import sys
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from fastapi import HTTPException, UploadFile

from ..artifacts import get_run_dir, read_json, write_json


def open_in_local_viewer(path: pathlib.Path) -> None:
    if sys.platform.startswith('win'):
        os.startfile(str(path))  # type: ignore[attr-defined]
        return
    if sys.platform == 'darwin':
        subprocess.Popen(['open', str(path)])
        return
    subprocess.Popen(['xdg-open', str(path)])


def resolve_path_like(value: str, base_dir: pathlib.Path) -> str:
    candidate = pathlib.Path(value)
    if candidate.is_absolute():
        return str(candidate.resolve())
    return str((base_dir / candidate).resolve())


def validate_output_dir_access(output_dir: str) -> pathlib.Path:
    from .authority import registry_context
    from .._security import no_links
    requested = no_links(output_dir).resolve()
    registry = registry_context.get()
    allowed = list(registry.roots.values()) if registry else [pathlib.Path('./runs').resolve()]
    if requested not in allowed:
        raise HTTPException(403, "Folder is not approved for this session")
    return requested


def validate_runs_directory(path_value: str) -> pathlib.Path:
    requested = validate_output_dir_access(path_value)
    if not requested.exists():
        raise HTTPException(status_code=422, detail=f"Runs directory does not exist: {requested}")
    if not requested.is_dir():
        raise HTTPException(status_code=422, detail=f"Runs directory is not a directory: {requested}")
    return requested


def _directory_picker_error(detail: str) -> RuntimeError:
    return RuntimeError(f'{detail} Enter the directory path manually instead.')


def _valid_initial_directory(initial_directory: str | None) -> str | None:
    if not initial_directory:
        return None
    candidate = pathlib.Path(initial_directory).resolve()
    return str(candidate) if candidate.is_dir() else None


def _pick_directory_with_tkinter(initial_directory: str | None = None) -> str | None:
    try:
        import tkinter as tk
        from tkinter import filedialog
    except ImportError as exc:
        raise _directory_picker_error('The native folder chooser requires Python tkinter support.') from exc

    try:
        root = tk.Tk()
        root.withdraw()
    except Exception as exc:
        raise _directory_picker_error('The native folder chooser could not connect to a graphical desktop.') from exc
    try:
        try:
            root.attributes('-topmost', True)
        except Exception:
            pass
        try:
            selected = filedialog.askdirectory(
                parent=root,
                title='Select papers-to-table runs directory',
                initialdir=_valid_initial_directory(initial_directory),
                mustexist=True,
            )
        except Exception as exc:
            raise _directory_picker_error('The native folder chooser could not be opened.') from exc
    finally:
        root.destroy()
    return selected or None


def _pick_directory_with_macos(initial_directory: str | None = None) -> str | None:
    script = '''
on run argv
    if (count of argv) > 0 then
        set selectedFolder to choose folder with prompt "Select papers-to-table runs directory" default location (POSIX file (item 1 of argv))
    else
        set selectedFolder to choose folder with prompt "Select papers-to-table runs directory"
    end if
    return POSIX path of selectedFolder
end run
'''.strip()
    command = ['osascript', '-']
    initial_path = _valid_initial_directory(initial_directory)
    if initial_path:
        command.append(initial_path)
    try:
        completed = subprocess.run(
            command,
            input=script,
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as exc:
        raise _directory_picker_error('The macOS Finder folder chooser could not be started.') from exc

    if completed.returncode == 0:
        return completed.stdout.strip() or None

    error_text = (completed.stderr or completed.stdout).strip()
    if 'User canceled' in error_text or '(-128)' in error_text:
        return None
    raise _directory_picker_error(
        f'The macOS Finder folder chooser failed{f": {error_text}" if error_text else "."}'
    )


def pick_local_directory(initial_directory: str | None = None) -> str | None:
    if sys.platform == 'darwin':
        return _pick_directory_with_macos(initial_directory)
    return _pick_directory_with_tkinter(initial_directory)


def ensure_local_host_action_allowed(client_host: str | None) -> None:
    trusted_hosts = {"127.0.0.1", "::1", "localhost"}
    if client_host not in trusted_hosts:
        raise HTTPException(
            status_code=403,
            detail="Host OS viewer actions are disabled for non-local clients. Use trusted loopback access.",
        )


def staged_root(output_dir: str) -> pathlib.Path:
    return pathlib.Path(output_dir).resolve() / '.staged_inputs'


def staged_metadata_path(output_dir: str, handle: str) -> pathlib.Path:
    from .._security import contained, safe_id
    return contained(staged_root(output_dir), safe_id(handle) + '/metadata.json')


def load_staged_input_metadata(output_dir: str, handle: str, expected_kind: str) -> dict[str, Any]:
    from .authority import registry_context
    registry=registry_context.get()
    key=(str(pathlib.Path(output_dir).resolve()),handle)
    metadata=registry.staged.get(key) if registry else None
    if metadata is None:raise HTTPException(403,'Staged resource is not registered in this session; upload again')
    if metadata.get('kind') != expected_kind:
        raise HTTPException(
            status_code=422,
            detail=(
                f"Staged handle '{handle}' is for kind={metadata.get('kind')}, "
                f'but {expected_kind} was requested.'
            ),
        )
    runtime_locator = metadata.get('runtime_locator')
    if not runtime_locator:
        raise HTTPException(status_code=422, detail=f"Staged handle '{handle}' has no runtime locator.")
    return metadata


async def materialize_staged_input_files(
    *,
    kind: str,
    output_dir: str,
    files: list[UploadFile],
) -> dict[str, str]:
    allowed_kinds = {'table_path', 'schema_path', 'pdf_dir'}
    if kind not in allowed_kinds:
        raise HTTPException(status_code=422, detail=f'Invalid staged input kind: {kind}')
    if not files:
        raise HTTPException(status_code=422, detail='No files were uploaded for staging.')
    if kind in {'table_path', 'schema_path'} and len(files) != 1:
        raise HTTPException(status_code=422, detail=f'{kind} staging expects exactly one file.')

    from .._security import ResourceLimits, check_limit, contained, no_links
    from .authority import registry_context
    registry = registry_context.get()
    limits = registry.limits if registry else ResourceLimits()
    check_limit(limits, 'upload_files', len(files))
    total = 0
    async def persist(upload, destination):
        nonlocal total
        size = 0
        try:
            with no_links(destination).open('xb') as stream:
                while chunk := await upload.read(1024*1024):
                    size += len(chunk); total += len(chunk)
                    check_limit(limits, 'file_bytes', size)
                    check_limit(limits, 'upload_bytes', total)
                    stream.write(chunk)
        except BaseException:
            # Only this operation's exclusively created partial file is removable.
            if size: no_links(destination).unlink(missing_ok=True)
            raise
    handle = f'staged_{kind}_{uuid4().hex[:12]}'
    staged_dir = staged_root(output_dir) / handle
    staged_dir.mkdir(parents=True, exist_ok=True)

    persisted_names: list[str] = []
    if kind == 'pdf_dir':
        runtime_dir = staged_dir / 'pdf_dir'
        runtime_dir.mkdir(parents=True, exist_ok=True)
        for upload in files:
            filename = pathlib.Path(upload.filename or 'upload.pdf').name
            if not filename.lower().endswith('.pdf'):
                continue
            destination = contained(runtime_dir, filename)
            await persist(upload, destination)
            persisted_names.append(filename)
            await upload.close()
        if not persisted_names:
            raise HTTPException(status_code=422, detail='pdf_dir staging requires at least one PDF file.')
        logical_source = f"{len(persisted_names)} picked PDF(s): " + ', '.join(persisted_names[:3])
        runtime_locator = str(runtime_dir.resolve())
    else:
        upload = files[0]
        filename = pathlib.Path(upload.filename or 'upload').name
        destination = contained(staged_dir, filename)
        await persist(upload, destination)
        await upload.close()
        persisted_names = [filename]
        logical_source = filename
        runtime_locator = str(destination.resolve())

    metadata = {
        'handle': handle,
        'kind': kind,
        'logical_source': logical_source,
        'runtime_locator': runtime_locator,
        'persisted_names': persisted_names,
        'created_at': datetime.now(timezone.utc).isoformat(),
    }
    write_json(staged_dir / 'metadata.json', metadata)
    if registry is not None: registry.staged[(str(pathlib.Path(output_dir).resolve()),handle)]=dict(metadata)
    return metadata


def read_run_or_404(run_id: str, output_dir: str) -> dict[str, Any]:
    run_dir = get_run_dir(output_dir, run_id)
    if not run_dir.exists():
        raise HTTPException(status_code=404, detail=f'Run not found: {run_id}')
    return read_json(run_dir / 'run.json')
