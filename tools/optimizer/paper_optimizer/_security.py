"""Canonical standard-library security contracts. Copies are checked by sync_security.py."""

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import asdict, dataclass
from pathlib import Path, PureWindowsPath
from urllib.parse import urlsplit, urlunsplit
import csv
import hashlib
import io
import ipaddress
import json
import os
import re
import stat
import threading
import unicodedata
import uuid

VERSION = "p2t-security-v1"

_output_lock = threading.RLock()
output_budget = ContextVar("output_budget", default=None)


class SecurityPolicyError(ValueError):
    """Raised when a filesystem, endpoint, or export security policy check fails."""


@contextmanager
def parent_anchor(path):
    """Pin parent directories while accessing a leaf; never follow reparse points."""
    path = no_links(path)
    if os.name == "posix":
        fd = os.open(path.anchor, os.O_RDONLY | os.O_DIRECTORY)
        try:
            for component in path.parent.parts[1:]:
                child = os.open(
                    component,
                    os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                    dir_fd=fd,
                )
                os.close(fd)
                fd = child
            yield fd
        finally:
            os.close(fd)
    elif os.name == "nt":
        import ctypes
        from ctypes import wintypes

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateFileW.argtypes = [
            wintypes.LPCWSTR,
            wintypes.DWORD,
            wintypes.DWORD,
            ctypes.c_void_p,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.HANDLE,
        ]
        kernel.CreateFileW.restype = wintypes.HANDLE
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        handles = []
        try:
            for directory in reversed((path.parent, *path.parent.parents)):
                # Deny delete sharing: no ancestor can be renamed or replaced while pinned.
                h = kernel.CreateFileW(
                    native_path(directory),
                    0x80000000,
                    3,
                    None,
                    3,
                    0x02200000,
                    None,
                )
                if h == ctypes.c_void_p(-1).value:
                    raise ctypes.WinError(ctypes.get_last_error())
                handles.append(h)
                if Path(native_path(directory)).is_symlink() or Path(native_path(directory)).is_junction():
                    raise SecurityPolicyError(f"Links/junctions are forbidden: {directory}")
            yield None
        finally:
            for h in reversed(handles):
                kernel.CloseHandle(h)
    else:
        raise RuntimeError("Safe filesystem access is unavailable on this platform")


@contextmanager
def open_read(path):
    path = no_links(path)
    with parent_anchor(path) as parent:
        if os.name == "posix":
            fd = os.open(
                path.name,
                os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                dir_fd=parent,
            )
        else:
            import ctypes
            import msvcrt
            from ctypes import wintypes

            kernel = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel.CreateFileW.argtypes = [
                wintypes.LPCWSTR,
                wintypes.DWORD,
                wintypes.DWORD,
                ctypes.c_void_p,
                wintypes.DWORD,
                wintypes.DWORD,
                wintypes.HANDLE,
            ]
            kernel.CreateFileW.restype = wintypes.HANDLE
            kernel.CloseHandle.argtypes = [wintypes.HANDLE]
            h = kernel.CreateFileW(
                native_path(path),
                0x80000000,
                1,
                None,
                3,
                0x00200000,
                None,
            )
            if h == ctypes.c_void_p(-1).value:
                raise ctypes.WinError(ctypes.get_last_error())
            try:
                no_links(path)
                fd = msvcrt.open_osfhandle(h, os.O_RDONLY | os.O_BINARY)
            except BaseException:
                kernel.CloseHandle(h)
                raise
        with os.fdopen(fd, "rb") as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                raise SecurityPolicyError("Expected a regular file")
            yield stream


def native_path(path):
    value = os.path.abspath(os.fspath(path))
    slash = chr(92)
    prefix = slash * 2 + "?" + slash
    if os.name == "nt" and not value.startswith(prefix):
        if value.startswith(slash * 2):
            return prefix + "UNC" + slash + value[2:]
        return prefix + value
    return value


def safe_id(value):
    if (
        not isinstance(value, str)
        or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}", value)
        or re.fullmatch(r"(?i)(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])", value)
    ):
        raise SecurityPolicyError(
            "Invalid filesystem identifier; use 1-128 ASCII letters, digits, underscores or hyphens"
        )
    return value


def no_links(path):
    path = Path(os.path.abspath(path))
    for item in (path, *path.parents):
        native_item = Path(native_path(item))
        if native_item.is_symlink() or (hasattr(item, "is_junction") and native_item.is_junction()):
            raise SecurityPolicyError(f"Links/junctions are forbidden: {item}")
    return path


def contained(root, relative):
    root = no_links(root).resolve()
    value = str(relative)
    win = PureWindowsPath(value)
    if not value or win.drive or win.root or value.startswith("/") or "\\" in value or ":" in value:
        raise SecurityPolicyError("Artifact path must be a contained relative path")
    parts = value.split("/")
    if any(
        p in ("", ".", "..")
        or p.endswith((".", " "))
        or re.fullmatch(r"(?i)(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?", p)
        for p in parts
    ):
        raise SecurityPolicyError("Unsafe artifact path")
    target = no_links(root.joinpath(*parts))
    if not target.resolve().is_relative_to(root):
        raise SecurityPolicyError("Path escapes authorized root")
    return target


def sha256(path):
    result = hashlib.sha256()
    with open_read(path) as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(chunk)
    return result.hexdigest()


def local_endpoint(value):
    u = urlsplit(value)
    if (
        u.scheme not in ("http", "https")
        or not u.hostname
        or u.username is not None
        or u.password is not None
        or u.query
        or u.fragment
    ):
        raise SecurityPolicyError(
            "Local provider requires an HTTP(S) loopback endpoint without credentials/query/fragment"
        )
    host = u.hostname
    if host == "localhost":
        host = "127.0.0.1"
    try:
        address = ipaddress.ip_address(host)
    except ValueError as exc:
        raise SecurityPolicyError("Local provider endpoint must use localhost or a loopback IP") from exc
    if not address.is_loopback or "%" in host:
        raise SecurityPolicyError("Remote endpoints cannot be configured as local")
    port = u.port
    authority = f"[{address}]" if address.version == 6 else str(address)
    if port is not None:
        authority += f":{port}"
    return urlunsplit((u.scheme, authority, u.path.rstrip("/"), "", ""))


def literal_csv(value):
    if not isinstance(value, str):
        return value
    leading = value.lstrip()
    while leading and unicodedata.category(leading[0]).startswith("C"):
        leading = leading[1:].lstrip()
    if leading.startswith(("=", "+", "-", "@")) or value.startswith(("\t", "\r", "\n")):
        return "'" + value
    return value


def literal_xlsx(cell, value):
    if isinstance(value, str):
        # XML 1.0 cannot encode these controls; keep originals in the JSON companion.
        text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", lambda m: "\\u%04x" % ord(m[0]), value)
        cell.value = text[:32767]
        cell.data_type = "s"
    else:
        cell.value = value
    return cell


def literal_worksheet(worksheet):
    """Set explicit text types and return lossless rows plus transformation addresses."""
    rows = []
    text_cells = []
    formula_like = []
    for row in worksheet.iter_rows():
        rows.append([cell.value for cell in row])
        for cell in row:
            value = cell.value
            if isinstance(value, str):
                text_cells.append(cell.coordinate)
                if literal_csv(value) != value:
                    formula_like.append(cell.coordinate)
            literal_xlsx(cell, value)
    return {
        "export_format_version": "literal-spreadsheet-v1",
        "rows": rows,
        "text_cells": text_cells,
        "escaped_cells": formula_like,
        "escaped_headers": [c for c in formula_like if worksheet[c].row == 1],
    }


def spreadsheet_csv(rows, fields):
    rows = list(rows)
    fields = list(fields)
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow([literal_csv(f) for f in fields])
    escaped = []
    for index, row in enumerate(rows):
        values = [row.get(f, "") for f in fields]
        safe = [
            literal_csv(json.dumps(v, ensure_ascii=False, sort_keys=True) if isinstance(v, (dict, list)) else v)
            for v in values
        ]
        escaped.extend({"row": index, "column": i} for i, (a, b) in enumerate(zip(values, safe)) if a != b)
        writer.writerow(safe)
    metadata = {
        "export_format_version": "literal-spreadsheet-v1",
        "fields": fields,
        "rows": rows,
        "escaped_headers": [i for i, f in enumerate(fields) if literal_csv(f) != f],
        "escaped_cells": escaped,
    }
    return stream.getvalue().encode("utf-8"), metadata


def atomic_json(path, value):
    _atomic_bytes(
        path,
        json.dumps(value, ensure_ascii=False, allow_nan=False, default=str).encode("utf-8"),
    )


@dataclass(frozen=True)
class ResourceLimits:
    version: str = "resource-limits-v1"
    file_bytes: int = 100 * 1024**2
    upload_bytes: int = 1024**3
    upload_files: int = 200
    input_bytes: int = 2 * 1024**3
    document_pages: int = 1000
    run_pages: int = 20000
    render_pixels: int = 48000000
    document_text: int = 20000000
    document_figures: int = 5000
    table_rows: int = 100000
    table_columns: int = 1000
    table_cells: int = 2000000
    cell_text: int = 1000000
    archive_bytes: int = 512 * 1024**2
    archive_members: int = 10000
    archive_ratio: int = 100
    worker_memory: int = 8 * 1024**3
    worker_seconds: int = 600
    workers: int = 1
    output_bytes: int = 20 * 1024**3

    def __post_init__(self):
        if self.version != "resource-limits-v1":
            raise SecurityPolicyError("Unsupported resource limits version")
        for key, value in asdict(self).items():
            if key != "version" and (type(value) is not int or value <= 0):
                raise SecurityPolicyError(f"Invalid resource limit: {key}")


class ResourceLimitExceeded(ValueError):
    def __init__(self, limit, observed, maximum):
        self.detail = {
            "code": "resource_limit_exceeded",
            "limit": limit,
            "observed": observed,
            "maximum": maximum,
        }
        super().__init__(json.dumps(self.detail))


def check_limit(limits, key, observed):
    maximum = getattr(limits, key)
    if observed > maximum:
        raise ResourceLimitExceeded(key, observed, maximum)


def write_export_pair(path, data, metadata):
    path = no_links(path)
    Path(native_path(path.parent)).mkdir(parents=True, exist_ok=True)
    with _output_lock, parent_anchor(path) as parent:
        companion = no_links(path.with_suffix(path.suffix + ".raw.json"))
        lock = no_links(path.with_name("." + path.name + ".export-lock"))
        lock_target = native_path(lock) if parent is None else lock.name
        kw = {} if parent is None else {"dir_fd": parent}
        fd = os.open(lock_target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600, **kw)
        os.close(fd)
        try:
            if companion.exists():
                with open_read(companion) as stream:
                    previous = stream.read()
            else:
                previous = None
            metadata["spreadsheet_sha256"] = hashlib.sha256(data).hexdigest()
            atomic_json(companion, metadata)
            try:
                _atomic_bytes(path, data)
            except BaseException:
                if previous is None:
                    companion.unlink(missing_ok=True)
                else:
                    _atomic_bytes(companion, previous)
                raise
        finally:
            os.unlink(lock_target, **kw)


def write_spreadsheet_csv(path, rows, fields):
    data, metadata = spreadsheet_csv(rows, fields)
    write_export_pair(path, data, metadata)


def local_urlopen(http_request, timeout):
    from urllib import request

    class NoRedirect(request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            raise SecurityPolicyError("Local provider redirects are forbidden")

    url = local_endpoint(http_request.full_url)
    http_request.full_url = url
    return request.build_opener(request.ProxyHandler({}), NoRedirect()).open(http_request, timeout=timeout)


def check_table_file(path, limits=None):
    limits = limits or ResourceLimits()
    path = no_links(path)
    suffix = path.suffix.lower()
    if suffix in (".xlsx", ".xlsm", ".xltx", ".xltm"):
        import xml.etree.ElementTree as ET
        import zipfile

        total = 0
        cells = 0
        with open_read(path) as raw_stream:
            check_limit(limits, "file_bytes", os.fstat(raw_stream.fileno()).st_size)
            with zipfile.ZipFile(raw_stream) as archive:
                members = archive.infolist()
                check_limit(limits, "archive_members", len(members))
                check_limit(limits, "archive_bytes", sum(m.file_size for m in members))
                for member in members:
                    if member.flag_bits & 1:
                        raise SecurityPolicyError("Encrypted workbook archives are unsupported")
                    ratio = member.file_size / max(1, member.compress_size)
                    if ratio > limits.archive_ratio:
                        raise ResourceLimitExceeded("archive_ratio", ratio, limits.archive_ratio)
                    with archive.open(member) as stream:
                        # Count actual expansion, not just ZIP metadata.
                        while True:
                            chunk = stream.read(1024 * 1024)
                            if not chunk:
                                break
                            total += len(chunk)
                            check_limit(limits, "archive_bytes", total)
                    if member.filename.startswith("xl/worksheets/") and member.filename.endswith(".xml"):
                        with archive.open(member) as stream:
                            row_cells = 0
                            rows = 0
                            cell_chars = 0
                            for _, elem in ET.iterparse(stream, events=("end",)):
                                tag = elem.tag.rsplit("}", 1)[-1]
                                if tag == "c":
                                    check_limit(limits, "cell_text", cell_chars)
                                    cell_chars = 0
                                    cells += 1
                                    row_cells += 1
                                    check_limit(limits, "table_cells", cells)
                                    check_limit(limits, "table_columns", row_cells)
                                    reference = elem.get("r", "")
                                    letters = "".join(c for c in reference if c.isalpha())
                                    col = 0
                                    for c in letters.upper():
                                        col = col * 26 + ord(c) - 64
                                    check_limit(limits, "table_columns", col)
                                if tag == "row":
                                    rows += 1
                                    check_limit(limits, "table_rows", max(rows, int(elem.get("r", rows))))
                                    row_cells = 0
                                if tag in ("t", "v"):
                                    cell_chars += len(elem.text or "")
                                    check_limit(limits, "cell_text", cell_chars)
                                elem.clear()
                    elif member.filename == "xl/sharedStrings.xml":
                        with archive.open(member) as stream:
                            cell_chars = 0
                            for _, elem in ET.iterparse(stream, events=("end",)):
                                tag = elem.tag.rsplit("}", 1)[-1]
                                if tag == "t":
                                    cell_chars += len(elem.text or "")
                                    check_limit(limits, "cell_text", cell_chars)
                                if tag == "si":
                                    cell_chars = 0
                                elem.clear()
    elif suffix == ".xls":
        with open_read(path) as raw_stream:
            check_limit(limits, "file_bytes", os.fstat(raw_stream.fileno()).st_size)
        raise SecurityPolicyError("Legacy binary XLS must be converted explicitly to XLSX or CSV")
    else:
        previous = csv.field_size_limit()
        csv.field_size_limit(limits.cell_text)
        try:
            for encoding in ("utf-8-sig", "cp1252"):
                try:
                    cells = 0
                    with open_read(path) as raw_stream:
                        check_limit(limits, "file_bytes", os.fstat(raw_stream.fileno()).st_size)
                        text_stream = io.TextIOWrapper(raw_stream, encoding=encoding, newline="")
                        try:
                            for count, row in enumerate(csv.reader(text_stream), 1):
                                check_limit(limits, "table_rows", count)
                                check_limit(limits, "table_columns", len(row))
                                cells += sum(bool(v) for v in row)
                                check_limit(limits, "table_cells", cells)
                        finally:
                            text_stream.detach()
                    break
                except csv.Error as exc:
                    if "field larger than field limit" in str(exc):
                        raise ResourceLimitExceeded("cell_text", limits.cell_text + 1, limits.cell_text) from exc
                    raise
                except UnicodeDecodeError:
                    if encoding == "cp1252":
                        raise
        finally:
            csv.field_size_limit(previous)


def publish(path, data, replace_hash=None):
    """Publish under a pinned parent, with exclusive numbered allocation."""
    path = no_links(path)
    Path(native_path(path.parent)).mkdir(parents=True, exist_ok=True)
    with _output_lock, parent_anchor(path) as parent:
        check_output_write(path, len(data))
        if replace_hash is not None:
            lock = no_links(path.with_name("." + path.name + ".replace-lock"))
            lock_target = native_path(lock) if parent is None else lock.name
            lock_kw = {} if parent is None else {"dir_fd": parent}
            fd = os.open(lock_target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600, **lock_kw)
            os.close(fd)
            try:
                if not path.is_file() or sha256(path) != replace_hash:
                    raise SecurityPolicyError("Replacement target changed or is missing; approve it again")
                _atomic_bytes(path, data)
                return path
            finally:
                os.unlink(lock_target, **lock_kw)
        name = ".export-" + uuid.uuid4().hex
        temp = native_path(path.parent / name) if parent is None else name
        kw = {} if parent is None else {"dir_fd": parent}
        fd = os.open(temp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600, **kw)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            number = 1
            while True:
                target = path if number == 1 else path.with_name(f"{path.stem}_{number}{path.suffix}")
                no_links(target)
                try:
                    if parent is None:
                        os.rename(temp, native_path(target))
                    else:
                        os.link(
                            name,
                            target.name,
                            src_dir_fd=parent,
                            dst_dir_fd=parent,
                            follow_symlinks=False,
                        )
                    return target
                except FileExistsError:
                    number += 1
        finally:
            try:
                os.unlink(temp, **kw)
            except FileNotFoundError:
                pass


def _atomic_bytes(path, data):
    path = no_links(path)
    Path(native_path(path.parent)).mkdir(parents=True, exist_ok=True)
    with _output_lock, parent_anchor(path) as parent:
        check_output_write(path, len(data))
        name = ".write-" + uuid.uuid4().hex
        temp = native_path(path.parent / name) if parent is None else name
        kw = {} if parent is None else {"dir_fd": parent}
        fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, **kw)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            no_links(path)
            if parent is None:
                os.replace(temp, native_path(path))
            else:
                os.replace(name, path.name, src_dir_fd=parent, dst_dir_fd=parent)
        finally:
            try:
                os.unlink(temp, **kw)
            except FileNotFoundError:
                pass


def owned_reference(root, reference):
    """Read legacy producer locators only inside an operator-approved tool root."""
    root = no_links(root).resolve()
    candidate = Path(reference)
    if candidate.is_absolute():
        candidate = no_links(candidate)
        if not candidate.resolve().is_relative_to(root):
            raise SecurityPolicyError(
                "Artifact reference escapes the approved root; migrate or approve and copy inputs"
            )
        return contained(root, candidate.relative_to(root).as_posix())
    return contained(root, str(reference))


def _output_budget_baseline(path):
    policy = output_budget.get()
    if policy is None:
        return None
    root, limits = policy
    path = no_links(path)
    root = no_links(root)
    if not Path(native_path(path)).is_relative_to(Path(native_path(root))):
        raise SecurityPolicyError("Write outside the active run output root")
    native_target = native_path(path)
    total = 0
    scan_root = Path(native_path(root)) if os.name == "nt" and len(str(root)) >= 200 else root
    for item in scan_root.rglob("*"):
        no_links(item)
        native_item = Path(native_path(item))
        if native_item.is_file() and native_path(item) != native_target:
            total += native_item.stat().st_size
    return total, limits


def check_output_write(path, size):
    baseline = _output_budget_baseline(path)
    if baseline is None:
        return
    total, limits = baseline
    check_limit(limits, "output_bytes", total + size)


def read_export_companion(path):
    """Reject torn/stale spreadsheet pairs before consuming their original values."""
    path = no_links(path)
    companion = no_links(path.with_suffix(path.suffix + ".raw.json"))
    with open_read(companion) as stream:
        payload = json.loads(stream.read().decode("utf-8"))
    if payload.get("export_format_version") != "literal-spreadsheet-v1":
        raise SecurityPolicyError("Unsupported spreadsheet companion")
    if not path.is_file() or payload.get("spreadsheet_sha256") != sha256(path):
        raise SecurityPolicyError(
            "Incomplete or changed spreadsheet export; preserve both files and "
            "regenerate from the original run JSON before scoring or appending"
        )
    return payload


def copy_file(source, target):
    """Bounded-memory copy to a new destination; publish only after complete input."""
    target = no_links(target)
    Path(native_path(target.parent)).mkdir(parents=True, exist_ok=True)
    if target.exists():
        raise SecurityPolicyError("Existing copy destination preserved")
    with _output_lock, parent_anchor(target) as parent, open_read(source) as incoming:
        name = ".copy-" + uuid.uuid4().hex
        temp_path = target.parent / name
        budget_baseline = _output_budget_baseline(temp_path)
        if budget_baseline is not None:
            check_limit(budget_baseline[1], "output_bytes", budget_baseline[0])
        temp = temp_path if parent is None else name
        kw = {} if parent is None else {"dir_fd": parent}
        fd = os.open(
            native_path(temp) if parent is None else temp,
            os.O_CREAT | os.O_EXCL | os.O_WRONLY,
            0o600,
            **kw,
        )
        total = 0
        try:
            with os.fdopen(fd, "wb") as outgoing:
                for chunk in iter(lambda: incoming.read(1024 * 1024), b""):
                    total += len(chunk)
                    if budget_baseline is not None:
                        base_total, limits = budget_baseline
                        check_limit(limits, "output_bytes", base_total + total)
                    outgoing.write(chunk)
                outgoing.flush()
                os.fsync(outgoing.fileno())
            no_links(target)
            if parent is None:
                os.rename(native_path(temp), native_path(target))
            else:
                os.link(
                    name,
                    target.name,
                    src_dir_fd=parent,
                    dst_dir_fd=parent,
                    follow_symlinks=False,
                )
        finally:
            try:
                os.unlink(native_path(temp) if parent is None else temp, **kw)
            except FileNotFoundError:
                pass
