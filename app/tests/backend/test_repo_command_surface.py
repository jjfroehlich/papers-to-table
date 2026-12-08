from __future__ import annotations

import json
import importlib.util
import subprocess
import sys
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[3]
CLI_PATH = REPO_ROOT / "scripts" / "papers_to_table.py"


def _load_cli_module():
    spec = importlib.util.spec_from_file_location("papers_to_table_cli", CLI_PATH)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_central_cli_help_commands_exit_successfully():
    commands = [
        [sys.executable, "scripts/papers_to_table.py", "--help"],
        [sys.executable, "scripts/papers_to_table.py", "review", "--help"],
        [sys.executable, "scripts/papers_to_table.py", "preflight", "--help"],
        [sys.executable, "scripts/papers_to_table.py", "headless", "--help"],
        [sys.executable, "scripts/papers_to_table.py", "optimizer", "compare-models", "--help"],
        [sys.executable, "scripts/papers_to_table.py", "optimizer", "dev-check", "--help"],
        [sys.executable, "scripts/papers_to_table.py", "optimizer", "diff", "--help"],
        [sys.executable, "scripts/papers_to_table.py", "optimizer", "full-benchmark", "--help"],
        [sys.executable, "scripts/papers_to_table.py", "docs", "serve", "--help"],
        [sys.executable, "scripts/papers_to_table.py", "docs", "build", "--help"],
        [sys.executable, "scripts/papers_to_table.py", "test", "--help"],
        [sys.executable, "scripts/papers_to_table.py", "dev", "--help"],
    ]

    for command in commands:
        completed = subprocess.run(command, cwd=REPO_ROOT, check=False, capture_output=True, text=True)
        assert completed.returncode == 0, completed.stderr


def test_review_command_accepts_initial_runs_directory():
    cli = _load_cli_module()
    args = cli.build_parser().parse_args(["review", "--runs-dir", "C:/review-runs"])

    assert args.runs_dir == "C:/review-runs"


def test_documented_configs_exist_and_parse():
    json_files = [
        REPO_ROOT / "app" / "config.example.json",
        REPO_ROOT / "tools" / "optimizer" / "configs" / "compare_models.json",
        REPO_ROOT / "tools" / "optimizer" / "configs" / "compare_prompts.json",
        REPO_ROOT / "tools" / "optimizer" / "configs" / "compare_retrieval_parameters.json",
        REPO_ROOT / "tools" / "optimizer" / "configs" / "compare_extraction_features.json",
    ]

    for path in json_files:
        assert path.exists(), str(path)
        json.loads(path.read_text(encoding="utf-8"))


def test_documented_command_surface_files_exist():
    required_paths = [
        REPO_ROOT / "LICENSE",
        REPO_ROOT / "NOTICE",
        REPO_ROOT / "scripts" / "papers_to_table.py",
        REPO_ROOT / ".readthedocs.yaml",
        REPO_ROOT / "tools" / "docs" / "mkdocs.yml",
        REPO_ROOT / "tools" / "docs" / "requirements.txt",
        REPO_ROOT / "docs" / "README.md",
        REPO_ROOT / "docs" / "main-app" / "browser-review.md",
        REPO_ROOT / "docs" / "main-app" / "headless.md",
        REPO_ROOT / "docs" / "main-app" / "outputs-and-artifacts.md",
        REPO_ROOT / "docs" / "tools" / "eval.md",
        REPO_ROOT / "docs" / "tools" / "optimizer.md",
        REPO_ROOT / "docs" / "tools" / "papers-to-table-agent-kit.md",
        REPO_ROOT / "docs" / "tools" / "papers-to-table-local-app.md",
        REPO_ROOT / "docs" / "getting-started" / "troubleshooting.md",
        REPO_ROOT / "specs" / "spec.md",
        REPO_ROOT / "specs" / "architecture.md",
    ]

    for path in required_paths:
        assert path.exists(), str(path)


def test_readthedocs_config_uses_the_current_mkdocs_surface():
    config = (REPO_ROOT / ".readthedocs.yaml").read_text(encoding="utf-8")

    assert "version: 2" in config
    assert "configuration: tools/docs/mkdocs.yml" in config
    assert "requirements: tools/docs/requirements.txt" in config


def test_project_license_is_apache_2_0():
    license_text = (REPO_ROOT / "LICENSE").read_text(encoding="utf-8")
    notice_text = (REPO_ROOT / "NOTICE").read_text(encoding="utf-8")

    assert "Apache License" in license_text
    assert "Version 2.0, January 2004" in license_text
    assert "MIT License" not in license_text
    assert "Copyright 2026 jjfroehlich" in notice_text


def test_cli_resolves_path_executables_before_launch(monkeypatch):
    cli = _load_cli_module()
    monkeypatch.setattr(cli.shutil, "which", lambda name: f"C:/tools/{name}.CMD" if name == "npm" else None)

    assert cli._resolve_cmd(["npm", "--version"]) == ["C:/tools/npm.CMD", "--version"]


def test_install_delegates_to_managed_environment(monkeypatch):
    cli = _load_cli_module()
    calls = []
    class FakeEnvironment:
        def __init__(self, root):
            calls.append(root)
        def install(self):
            calls.append("install")
    monkeypatch.setattr(cli, "Environment", FakeEnvironment)
    monkeypatch.setattr(cli, "_ensure_local_app_config", lambda: calls.append("config"))
    assert cli.cmd_install(object()) == 0
    assert calls == [cli.REPO_ROOT, "install", "config"]


def test_new_command_help_and_parser():
    cli = _load_cli_module()
    for command in ("update", "doctor", "exec", "test", "dev"):
        result = subprocess.run([sys.executable, str(CLI_PATH), command, "--help"], capture_output=True, text=True)
        assert result.returncode == 0, result.stderr
    args = cli.build_parser().parse_args(["exec", "npm", "--prefix", "app/frontend", "run", "build"])
    assert args.arguments == ["npm", "--prefix", "app/frontend", "run", "build"]
    test_args = cli.build_parser().parse_args(["test", "backend", "-q", "-k", "command_surface"])
    assert test_args.target == "backend"
    assert test_args.extra_args == ["-q", "-k", "command_surface"]
    dev_args = cli.build_parser().parse_args(["dev", "build-frontend"])
    assert dev_args.target == "build-frontend"
    assert dev_args.extra_args == []


def test_startup_rejects_incomplete_environment_before_launch(monkeypatch):
    cli = _load_cli_module()
    class Incomplete:
        def __init__(self, root):
            pass
        def require_ready(self):
            raise cli.SetupError("incomplete")
    monkeypatch.setattr(cli, "Environment", Incomplete)
    monkeypatch.setattr(cli, "_popen", lambda *a, **kw: (_ for _ in ()).throw(AssertionError("server launched")))
    assert cli.main(["review"]) == 2


def test_review_backend_timeout_does_not_start_frontend(monkeypatch):
    cli = _load_cli_module()
    calls = []
    class Backend:
        pid = 12345
        def poll(self): return None
        def send_signal(self, signal): calls.append("terminated")
        def wait(self, timeout): return 0
    class Managed:
        def __init__(self, root): pass
        def runtime(self): return {}, "managed-node", "managed-npm"
    monkeypatch.setattr(cli, "Environment", Managed)
    monkeypatch.setattr(cli, "_popen", lambda cmd, **kw: calls.append(cmd) or Backend())
    monkeypatch.setattr(cli.time, "sleep", lambda _: None)
    monkeypatch.setattr(cli.subprocess, "run", lambda *a, **kw: calls.append("terminated"))
    def unavailable(*a, **kw): raise cli.urllib.error.URLError("not ready")
    monkeypatch.setattr(cli.urllib.request, "urlopen", unavailable)
    args = cli.build_parser().parse_args(["review"])
    assert cli.cmd_review(args) == 2
    assert len(calls) == 2
    assert calls[-1] == "terminated"


def test_dev_check_filter_uses_dev_fast_suite_and_blocks_holdout_by_default():
    import pytest

    cli = _load_cli_module()
    source_config = REPO_ROOT / "tools" / "optimizer" / "configs" / "benchmark_suites.json"
    config = json.loads(source_config.read_text(encoding="utf-8"))

    materialized = cli._filter_compare_config_for_dev_check(
        config,
        model_id="qwen/qwen3.8-27b",
        suite_id="dev_fast_suite",
    )
    assert materialized["compare"]["suite_id"] == "dev_fast_suite"
    assert materialized["baseline_candidate"]["text_model_id"] == "qwen/qwen3.8-27b"
    assert materialized["replicates"]["count"] == 1

    with pytest.raises(ValueError, match="locked holdout split"):
        cli._filter_compare_config_for_dev_check(
            config,
            model_id="qwen/qwen3.8-27b",
            suite_id="holdout_suite",
        )

    single = cli._filter_compare_config_for_dev_check(
        config,
        model_id="google/gemma-4-26b-a4b",
        benchmark_id="bench_genome_editing",
    )
    assert single["compare"]["suite_id"] == "dev_check"
    assert single["benchmark_suites"]["dev_check"]["benchmark_ids"] == ["genome_editing_tools_det"]
