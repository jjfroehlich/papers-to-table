"""Project-local runtimes. Bootstrap uses only the Python standard library."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import platform
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import venv
import zipfile

ROOT = Path(__file__).resolve().parents[1]
DIST = "https://nodejs.org/dist"
HINT = "Run: python scripts/papers_to_table.py install (or update)."


class SetupError(RuntimeError):
    pass


def read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeError) as exc:
        raise SetupError(f"Cannot read metadata {path}: {exc}. {HINT}") from exc


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def version_tuple(value):
    if not re.fullmatch(r"v?\d+\.\d+\.\d+", value):
        raise SetupError(f"Invalid stable release version: {value!r}")
    return tuple(map(int, value.lstrip("v").split(".")))


def latest_lts(releases):
    candidates = [r for r in releases if r.get("lts") and re.fullmatch(r"v\d+\.\d+\.\d+", r.get("version", ""))]
    if not candidates:
        raise SetupError("Official release metadata contains no stable LTS release.")
    return max(candidates, key=lambda r: version_tuple(r["version"]))


def target_platform(system=None, machine=None):
    system, machine = system or platform.system(), (machine or platform.machine()).lower()
    os_name = {"Windows": "win", "Darwin": "darwin", "Linux": "linux"}.get(system)
    arch = {"amd64": "x64", "x86_64": "x64", "arm64": "arm64", "aarch64": "arm64"}.get(machine)
    if not os_name or not arch:
        raise SetupError(f"Unsupported platform: {system}/{machine}. Supported: Windows/macOS/Linux x64 and ARM64.")
    if system == "Linux" and platform.libc_ver()[0] == "musl":
        raise SetupError("Linux musl is not supported by this installer; use a glibc-based distribution.")
    return os_name, arch


def download(url, destination):
    # All URLs are constructed from validated official release names.
    with urllib.request.urlopen(url, timeout=60) as response, open(destination, "wb") as out:
        shutil.copyfileobj(response, out)


def extract_archive(archive, destination, top):
    """Extract regular files/directories only; npm is invoked through its JS entrypoint."""
    def target(name):
        parts = PurePosixPath(name).parts
        if "\\" in name or not parts or parts[0] != top or any(p in ("..", "") or ":" in p for p in parts):
            raise SetupError(f"Unsafe archive path: {name}")
        result = destination.joinpath(*parts)
        if not result.resolve().is_relative_to(destination.resolve()):
            raise SetupError(f"Archive path escapes destination: {name}")
        return result

    if str(archive).endswith(".zip"):
        with zipfile.ZipFile(archive) as z:
            for item in z.infolist():
                path = target(item.filename)
                if stat.S_ISLNK(item.external_attr >> 16):
                    raise SetupError("Archive symlinks are not accepted in ZIP files.")
                if item.is_dir():
                    path.mkdir(parents=True, exist_ok=True)
                else:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    with z.open(item) as src, path.open("wb") as dst:
                        shutil.copyfileobj(src, dst)
    else:
        with tarfile.open(archive) as tar:
            for item in tar:
                path = target(item.name)
                if item.issym():
                    # Official npm/npx bin links are unnecessary; never materialize links.
                    resolved = (path.parent / item.linkname).resolve()
                    if not resolved.is_relative_to((destination / top).resolve()):
                        raise SetupError("Archive symlink escapes runtime.")
                    continue
                if item.isdir():
                    path.mkdir(parents=True, exist_ok=True)
                elif item.isfile():
                    path.parent.mkdir(parents=True, exist_ok=True)
                    with tar.extractfile(item) as src, path.open("wb") as dst:
                        shutil.copyfileobj(src, dst)
                    path.chmod(item.mode & 0o777)
                else:
                    raise SetupError(f"Unsupported archive entry: {item.name}")


class Environment:
    def __init__(self, root=ROOT):
        self.root = Path(root).resolve()
        self.state = self.root / ".runtime"
        self.python = self.root / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")

    def check_python(self, executable):
        if sys.version_info < (3, 11):
            raise SetupError("The installer requires Python 3.11 or newer. Install a supported Python first.")
        import tomllib
        info = json.loads(subprocess.check_output([str(executable), "-c", "import sys,json; print(json.dumps(list(sys.version_info[:3])))"], text=True))
        for relative in ("app/backend", "tools/eval", "tools/optimizer"):
            requirement = tomllib.loads((self.root / relative / "pyproject.toml").read_text(encoding="utf-8"))["project"]["requires-python"]
            for term in requirement.split(","):
                match = re.fullmatch(r"\s*(>=|<=|==|!=|>|<)\s*(\d+(?:\.\d+){0,2})\s*", term)
                if not match:
                    raise SetupError(f"Unsupported Python requirement {requirement}; update bootstrap validation.")
                op, value = match.groups()
                expected = tuple(int(p) for p in value.split("."))
                actual = tuple(info[:len(expected)])
                valid = {">=": actual >= expected, "<=": actual <= expected, "==": actual == expected, "!=": actual != expected, ">": actual > expected, "<": actual < expected}[op]
                if not valid:
                    raise SetupError(f"Python {'.'.join(map(str, info))} does not satisfy {relative}: {requirement}. Install a compatible Python; existing environments are not removed.")
        return info

    def node_paths(self, home):
        home = Path(home)
        if os.name == "nt":
            return home / "node.exe", home / "node_modules/npm/bin/npm-cli.js"
        return home / "bin/node", home / "lib/node_modules/npm/bin/npm-cli.js"

    def validate_node(self, home, version):
        node, npm = self.node_paths(home)
        actual = subprocess.check_output([str(node), "--version"], text=True).strip()
        if actual != version or not npm.is_file():
            raise SetupError("Downloaded Node runtime failed validation.")
        # npm bundles the canonical semver implementation: no bootstrap npm install needed.
        semver = npm.parent.parent / "node_modules/semver"
        lock = read_json(self.root / "app/frontend/package-lock.json")
        requirements = [(name or "frontend", pkg.get("engines", {}).get("node")) for name, pkg in lock["packages"].items()]
        for relative in ("app/frontend/package.json", "skills/papers-to-table-agent-kit/review_app/package.json"):
            requirements.append((relative, read_json(self.root / relative).get("engines", {}).get("node")))
        code = "const s=require(process.argv[1]);const rs=JSON.parse(process.argv[3]);const bad=rs.filter(([n,r])=>r&&!s.satisfies(process.argv[2],r));if(bad.length){console.error(JSON.stringify(bad));process.exit(1)}"
        result = subprocess.run([str(node), "-e", code, str(semver), version, json.dumps(requirements)], capture_output=True, text=True)
        if result.returncode:
            raise SetupError(f"Latest LTS {version} is incompatible with declared Node requirements: {result.stderr.strip()}. Update the application's dependencies; no older runtime was selected.")

    def prepare_node(self):
        os_name, arch = target_platform()
        self.state.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="node-download-", dir=self.state) as temporary:
            stage = Path(temporary)
            download(f"{DIST}/index.json", stage / "index.json")
            release = latest_lts(read_json(stage / "index.json"))
            version = release["version"]
            top = f"node-{version}-{os_name}-{arch}"
            extension = "zip" if os_name == "win" else "tar.gz"
            name = f"{top}.{extension}"
            entry = f"win-{arch}-zip" if os_name == "win" else f"osx-{arch}-tar" if os_name == "darwin" else f"linux-{arch}"
            if entry not in release["files"]:
                raise SetupError(f"Latest LTS has no official archive for {os_name}/{arch}.")
            home = self.state / top
            url = f"{DIST}/{version}/{name}"
            download(f"{DIST}/{version}/SHASUMS256.txt", stage / "sums")
            checksums = dict((parts[1].lstrip("*"), parts[0]) for line in (stage / "sums").read_text().splitlines() if len(parts := line.split()) == 2)
            expected = checksums.get(name, "")
            if not re.fullmatch(r"[a-fA-F0-9]{64}", expected):
                raise SetupError(f"Official checksum missing for {name}.")
            if not home.exists():
                print(f"Downloading latest Node LTS: {version} ({os_name}/{arch})", flush=True)
                archive = stage / name
                download(url, archive)
                with archive.open("rb") as src:
                    actual = hashlib.file_digest(src, "sha256").hexdigest()
                if actual.lower() != expected.lower():
                    raise SetupError("Node download checksum mismatch; existing runtime preserved.")
                try:
                    extract_archive(archive, stage / "unpacked", top)
                except (tarfile.TarError, zipfile.BadZipFile) as exc:
                    raise SetupError(f"Invalid Node archive: {exc}; previous runtime preserved.") from exc
                candidate = stage / "unpacked" / top
                if os_name != "win":
                    # Recreate only the known npm launchers, not archive-provided links.
                    for tool in ("npm", "npx"):
                        (candidate / "bin" / tool).symlink_to(f"../lib/node_modules/npm/bin/{tool}-cli.js")
                self.validate_node(candidate, version)
                candidate.rename(home)
            self.validate_node(home, version)
            return {"version": version, "directory": top, "source": url, "sha256": expected.lower()}

    def runtime(self):
        try:
            data = read_json(self.state / "node.json")
            directory = data["directory"]
            if Path(directory).name != directory or not re.fullmatch(r"node-v\d+\.\d+\.\d+-(win|darwin|linux)-(x64|arm64)", directory):
                raise ValueError("Invalid runtime directory")
            home = self.state / directory
            node, npm = self.node_paths(home)
            if not node.is_file() or not npm.is_file() or not self.python.is_file():
                raise ValueError("Managed runtime missing")
            return data, node, npm
        except (OSError, ValueError, KeyError) as exc:
            raise SetupError(f"Managed environment unavailable: {exc}. {HINT}") from exc

    def environment(self, node=None):
        if node is None:
            _, node, _ = self.runtime()
        env = os.environ.copy()
        env.pop("PYTHONHOME", None)
        env["VIRTUAL_ENV"] = str(self.python.parent.parent)
        env["PYTHONNOUSERSITE"] = "1"
        env["PATH"] = os.pathsep.join([str(self.python.parent), str(Path(node).parent), env.get("PATH", "")])
        for name in ("PAPER_APP_PYTHON", "PAPER_EVAL_PYTHON", "PAPER_OPTIMIZER_PYTHON"):
            env[name] = str(self.python)
        return env

    def fingerprint(self):
        paths = ["app/backend/pyproject.toml", "tools/eval/pyproject.toml", "tools/optimizer/pyproject.toml", "app/frontend/package.json", "app/frontend/package-lock.json", "skills/papers-to-table-agent-kit/review_app/package.json"]
        return hashlib.sha256(b"".join((self.root / p).read_bytes() for p in paths)).hexdigest()

    def require_ready(self):
        data, node, _ = self.runtime()
        self.check_python(self.python)
        self.validate_node(node.parent if os.name == "nt" else node.parent.parent, data["version"])
        try:
            ready = read_json(self.state / "ready.json")
            if ready != {"fingerprint": self.fingerprint(), "node": data["version"]}:
                raise ValueError("Dependencies changed or setup incomplete")
            if not (self.root / "app/frontend/node_modules/vite/package.json").is_file():
                raise ValueError("Frontend dependencies missing")
            subprocess.run([str(self.python), "-c", "import fastapi,uvicorn,backend.app,paper_eval,paper_optimizer"], env=self.environment(node), check=True, capture_output=True)
        except (SetupError, OSError, ValueError, subprocess.CalledProcessError) as exc:
            raise SetupError(f"Setup is incomplete or dependencies changed. {HINT}") from exc

    def install(self):
        self.state.mkdir(parents=True, exist_ok=True)
        lock = self.state / "install.lock"
        try:
            lock.mkdir()
        except FileExistsError:
            raise SetupError("Another install/update may be running. If it was interrupted, confirm no installer is running, then remove .runtime/install.lock and retry.")
        try:
            self._install()
        finally:
            lock.rmdir()

    def _install(self):
        self.check_python(sys.executable)
        if (self.root / ".venv").exists():
            if not (self.root / ".venv/pyvenv.cfg").is_file() or not self.python.is_file():
                raise SetupError("Existing .venv is incomplete. Move it aside manually before retrying; it was preserved.")
            config = (self.root / ".venv/pyvenv.cfg").read_text().lower()
            if re.search(r"include-system-site-packages\s*=\s*true", config):
                raise SetupError("Existing .venv includes system packages. Move it aside and rerun install to create an isolated environment.")
            self.check_python(self.python)
        candidate = self.prepare_node()  # Failure leaves the active runtime untouched.
        node, npm = self.node_paths(self.state / candidate["directory"])
        # Detect a known-insecure lockfile before lengthy scientific Python installs.
        subprocess.run(
            [str(node), str(npm), "audit", "--package-lock-only", "--audit-level=moderate"],
            cwd=self.root / "app/frontend", env=self.environment(node), check=True,
        )
        if not self.python.exists():
            venv.EnvBuilder(with_pip=True).create(self.root / ".venv")
        env = self.environment(node)
        if subprocess.run([str(self.python), "-m", "pip", "--version"], env=env, capture_output=True).returncode:
            subprocess.run([str(self.python), "-m", "ensurepip", "--upgrade"], env=env, check=True)
        # A partial dependency update must never retain a successful readiness marker.
        atomic_json(self.state / "ready.json", {"status": "installing"})
        commands = [
            [str(self.python), "-m", "pip", "install", "--upgrade", "pip"],
            [str(self.python), "-m", "pip", "install", "-e", str(self.root / "app/backend") + "[test]", "-e", str(self.root / "tools/eval") + "[dev]", "-e", str(self.root / "tools/optimizer") + "[dev]"],
        ]
        for command in commands:
            subprocess.run(command, cwd=self.root, env=env, check=True)
        for arguments in (["ci", "--engine-strict"], ["audit", "--audit-level=moderate"]):
            subprocess.run([str(node), str(npm), *arguments], cwd=self.root / "app/frontend", env=env, check=True)
        subprocess.run([str(self.python), "-c", "import fastapi,uvicorn,backend.app,paper_eval,paper_optimizer"], env=env, check=True)
        atomic_json(self.state / "node.json", candidate)
        atomic_json(self.state / "ready.json", {"fingerprint": self.fingerprint(), "node": candidate["version"]})
        self.require_ready()

    def doctor(self):
        print(f"Project: {self.root}\nManaged Python: {self.python}")
        try:
            data, node, npm = self.runtime()
            print("Python version: " + ".".join(map(str, self.check_python(self.python))))
            print(f"Managed Node: {node}\nInstalled release: {data['version']}\nSource: {data['source']}")
            npm_version = subprocess.check_output([str(node), str(npm), "--version"], env=self.environment(node), text=True).strip()
            print(f"Managed npm: {npm}\nNpm version: {npm_version}")
            self.require_ready()
        except (SetupError, OSError, subprocess.SubprocessError) as exc:
            print(f"NOT READY: {exc}")
            return 2
        print("READY: local runtimes and dependencies are available. Latest release is checked only by install/update.")
        return 0

    def run(self, arguments):
        if not arguments:
            raise SetupError("Specify python, node, npm, or another tool to execute.")
        _, node, npm = self.runtime()
        tool, *rest = arguments
        command = {"python": [str(self.python)], "node": [str(node)], "npm": [str(node), str(npm)]}.get(tool, [tool])
        return subprocess.call([*command, *rest], env=self.environment(node))


if __name__ == "__main__":
    try:
        managed = Environment()
        managed.require_ready()
        raise SystemExit(managed.run(sys.argv[1:]))
    except (SetupError, OSError, subprocess.SubprocessError) as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(2)
