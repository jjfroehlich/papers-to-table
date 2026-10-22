from pathlib import Path
import hashlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tarfile
import zipfile

import pytest

spec = importlib.util.spec_from_file_location("managed_environment_test", Path(__file__).resolve().parents[3] / "scripts/managed_environment.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


def test_latest_lts_is_numeric_and_excludes_current_and_prerelease():
    releases = [{"version": "v9.9.9", "lts": "old"}, {"version": "v100.0.0", "lts": False}, {"version": "v10.1.0", "lts": "new"}, {"version": "v11.0.0-rc.1", "lts": "bad"}]
    assert m.latest_lts(releases)["version"] == "v10.1.0"
    with pytest.raises(m.SetupError):
        m.latest_lts([])


@pytest.mark.parametrize("system,machine,result", [("Windows", "AMD64", ("win", "x64")), ("Windows", "ARM64", ("win", "arm64")), ("Darwin", "x86_64", ("darwin", "x64")), ("Darwin", "arm64", ("darwin", "arm64")), ("Linux", "x86_64", ("linux", "x64")), ("Linux", "aarch64", ("linux", "arm64"))])
def test_platform_mapping(system, machine, result):
    assert m.target_platform(system, machine) == result


def test_unsupported_platform():
    with pytest.raises(m.SetupError):
        m.target_platform("Linux", "riscv64")


@pytest.mark.parametrize("name", ["../escape", "/absolute", "node/../../escape", "node/C:/escape"])
def test_zip_traversal_rejected(tmp_path, name):
    archive = tmp_path / "test.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr(name, "bad")
    with pytest.raises(m.SetupError):
        m.extract_archive(archive, tmp_path / "out", "node")


def test_tar_escaping_link_rejected(tmp_path):
    archive = tmp_path / "test.tar.gz"
    with tarfile.open(archive, "w:gz") as tar:
        info = tarfile.TarInfo("node/bin/npm")
        info.type = tarfile.SYMTYPE
        info.linkname = "../../../outside"
        tar.addfile(info)
    with pytest.raises(m.SetupError):
        m.extract_archive(archive, tmp_path / "out", "node")


def test_regular_archive_and_internal_symlink(tmp_path):
    archive = tmp_path / "test.tar.gz"
    with tarfile.open(archive, "w:gz") as tar:
        info = tarfile.TarInfo("node/bin/node")
        info.size = 2
        info.mode = 0o755
        tar.addfile(info, io.BytesIO(b"ok"))
        info = tarfile.TarInfo("node/bin/npm")
        info.type = tarfile.SYMTYPE
        info.linkname = "../lib/npm.js"
        tar.addfile(info)
    m.extract_archive(archive, tmp_path / "out", "node")
    assert (tmp_path / "out/node/bin/node").read_bytes() == b"ok"
    assert not (tmp_path / "out/node/bin/npm").exists()


@pytest.mark.parametrize("failure", ["checksum", "download", "compatibility"])
def test_failed_candidate_preserves_active_runtime(tmp_path, monkeypatch, failure):
    env = m.Environment(tmp_path)
    env.state.mkdir()
    active = {"version": "v1.0.0", "directory": "old"}
    m.atomic_json(env.state / "node.json", active)
    monkeypatch.setattr(m, "target_platform", lambda: ("win", "x64"))
    name = "node-v2.0.0-win-x64.zip"
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("node-v2.0.0-win-x64/node.exe", "fake")
    data = archive.getvalue()
    def download(url, path):
        if url.endswith("index.json"):
            Path(path).write_text(json.dumps([{"version":"v2.0.0", "lts":"test", "files":["win-x64-zip"]}]))
        elif url.endswith("SHASUMS256.txt"):
            digest = "0" * 64 if failure == "checksum" else hashlib.sha256(data).hexdigest()
            Path(path).write_text(digest + "  " + name)
        else:
            if failure == "download":
                raise OSError("interrupted")
            Path(path).write_bytes(data)
    monkeypatch.setattr(m, "download", download)
    monkeypatch.setattr(env, "validate_node", lambda *args: (_ for _ in ()).throw(m.SetupError("incompatible")))
    with pytest.raises((m.SetupError, OSError)):
        env.prepare_node()
    assert m.read_json(env.state / "node.json") == active
    assert not (env.state / "node-v2.0.0-win-x64").exists()


def fake_runtime(env):
    env.python.parent.mkdir(parents=True)
    env.python.touch()
    home = env.state / "node-v1.0.0-win-x64"
    node, npm = env.node_paths(home)
    node.parent.mkdir(parents=True, exist_ok=True)
    npm.parent.mkdir(parents=True, exist_ok=True)
    node.touch()
    npm.touch()
    m.atomic_json(env.state / "node.json", {"version":"v1.0.0", "directory":home.name,"source":"test"})
    return node, npm


def test_managed_exec_ignores_system_node_and_does_not_download(tmp_path, monkeypatch):
    env = m.Environment(tmp_path)
    node, npm = fake_runtime(env)
    monkeypatch.setenv("PATH", "old-system-node")
    monkeypatch.setattr(m, "download", lambda *args: pytest.fail("offline command attempted download"))
    seen = []
    monkeypatch.setattr(m.subprocess, "call", lambda command, env: seen.append((command, env)) or 0)
    assert env.run(["npm", "--version"]) == 0
    assert seen[0][0] == [str(node), str(npm), "--version"]
    assert seen[0][1]["PATH"].split(os.pathsep)[:2] == [str(env.python.parent), str(node.parent)]
    assert seen[0][1]["PAPER_OPTIMIZER_PYTHON"] == str(env.python)


def test_incomplete_setup_fails_offline(tmp_path, monkeypatch):
    env = m.Environment(tmp_path)
    fake_runtime(env)
    monkeypatch.setattr(env, "check_python", lambda *args: None)
    monkeypatch.setattr(env, "validate_node", lambda *args: None)
    monkeypatch.setattr(m, "download", lambda *args: pytest.fail("offline check attempted download"))
    with pytest.raises(m.SetupError, match="incomplete"):
        env.require_ready()


def test_existing_incomplete_venv_is_preserved(tmp_path, monkeypatch):
    env = m.Environment(tmp_path)
    (tmp_path / ".venv").mkdir()
    sentinel = tmp_path / ".venv/user-file"
    sentinel.write_text("keep")
    monkeypatch.setattr(env, "check_python", lambda *args: None)
    with pytest.raises(m.SetupError, match="preserved"):
        env.install()
    assert sentinel.read_text() == "keep"
    assert not (env.state / "install.lock").exists()


def test_concurrent_install_rejected(tmp_path):
    env = m.Environment(tmp_path)
    (env.state / "install.lock").mkdir(parents=True)
    with pytest.raises(m.SetupError, match="Another install"):
        env.install()


def test_install_uses_lockfile_and_audit_without_mutating_lockfile(tmp_path, monkeypatch):
    env = m.Environment(tmp_path)
    node, npm = fake_runtime(env)
    (tmp_path / ".venv/pyvenv.cfg").touch()
    candidate = m.read_json(env.state / "node.json")
    monkeypatch.setattr(env, "check_python", lambda *args: None)
    monkeypatch.setattr(env, "prepare_node", lambda: candidate)
    monkeypatch.setattr(env, "fingerprint", lambda: "test-hash")
    monkeypatch.setattr(env, "require_ready", lambda: None)
    commands = []
    monkeypatch.setattr(m.subprocess, "run", lambda cmd, **kw: commands.append((cmd, kw)) or subprocess.CompletedProcess(cmd, 0))
    env.install()
    env.install()
    assert sum(c[0][-2:] == ["ci", "--engine-strict"] for c in commands) == 2
    assert sum(c[0][-2:] == ["audit", "--audit-level=moderate"] for c in commands) == 2
    assert not any("fix" in c[0] for c in commands)
    assert m.read_json(env.state / "ready.json") == {"fingerprint":"test-hash", "node":"v1.0.0"}
    assert all(c[1]["env"]["VIRTUAL_ENV"] == str(tmp_path / ".venv") for c in commands)


def test_dependency_failure_invalidates_readiness_but_preserves_node(tmp_path, monkeypatch):
    env = m.Environment(tmp_path)
    fake_runtime(env)
    (tmp_path / ".venv/pyvenv.cfg").touch()
    active = m.read_json(env.state / "node.json")
    m.atomic_json(env.state / "ready.json", {"old":"success"})
    monkeypatch.setattr(env, "check_python", lambda *args: None)
    monkeypatch.setattr(env, "prepare_node", lambda: active)
    def run(command, **kwargs):
        if "install" in command:
            raise subprocess.CalledProcessError(1, command)
        return subprocess.CompletedProcess(command, 0)
    monkeypatch.setattr(m.subprocess, "run", run)
    with pytest.raises(subprocess.CalledProcessError):
        env.install()
    assert m.read_json(env.state / "node.json") == active
    assert m.read_json(env.state / "ready.json") == {"status":"installing"}
    assert not (env.state / "install.lock").exists()


def test_system_site_package_environment_is_preserved_and_rejected(tmp_path, monkeypatch):
    env = m.Environment(tmp_path)
    fake_runtime(env)
    config = tmp_path / ".venv/pyvenv.cfg"
    config.write_text("include-system-site-packages = true")
    monkeypatch.setattr(env, "check_python", lambda *args: None)
    with pytest.raises(m.SetupError, match="system packages"):
        env.install()
    assert config.read_text() == "include-system-site-packages = true"


def test_python_requirements_checked_before_download(tmp_path, monkeypatch):
    env = m.Environment(tmp_path)
    path = tmp_path / "app/backend"
    path.mkdir(parents=True)
    (path / "pyproject.toml").write_text('[project]\nrequires-python = ">=3.11"\n')
    monkeypatch.setattr(m.subprocess, "check_output", lambda *args, **kwargs: "[3, 10, 0]")
    monkeypatch.setattr(m, "download", lambda *args: pytest.fail("download before prerequisites"))
    with pytest.raises(m.SetupError, match="does not satisfy"):
        env.install()
