#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import signal
import secrets
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parent))
from managed_environment import Environment, SetupError

REPO_ROOT = Path(__file__).resolve().parents[1]
APP_DIR = REPO_ROOT / "app"
BACKEND_SRC_DIR = APP_DIR / "backend" / "src"
FRONTEND_DIR = APP_DIR / "frontend"
EVAL_DIR = REPO_ROOT / "tools" / "eval"
OPTIMIZER_DIR = REPO_ROOT / "tools" / "optimizer"
AGENT_KIT_DIR = REPO_ROOT / "skills" / "papers-to-table-agent-kit"
MKDOCS_CONFIG = REPO_ROOT / "tools" / "docs" / "mkdocs.yml"
DOCS_REQUIREMENTS = REPO_ROOT / "tools" / "docs" / "requirements.txt"


def _ensure_local_app_config() -> None:
    target = APP_DIR / "config.json"
    if target.exists():
        return
    with open(APP_DIR / "config.example.json", "r", encoding="utf-8") as handle:
        data = json.load(handle)
    data["table_path"] = ""
    data["schema_path"] = ""
    data["pdf_dir"] = ""
    data["output_dir"] = ""
    with open(target, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2)
        handle.write("\n")


def _env_with_pythonpath(*extra_paths: Path) -> dict[str, str]:
    env = os.environ.copy()
    pythonpath_parts = [str(path) for path in extra_paths]
    existing = env.get("PYTHONPATH")
    if existing:
        pythonpath_parts.append(existing)
    env["PYTHONPATH"] = os.pathsep.join(pythonpath_parts)
    return env


def _resolve_executable(name: str) -> str | None:
    if os.path.dirname(name):
        return name
    return shutil.which(name)


def _resolve_cmd(cmd: list[str]) -> list[str] | None:
    executable = _resolve_executable(cmd[0])
    if executable is None:
        print(
            f"Required executable '{cmd[0]}' was not found on PATH. "
            "Install it or start a shell where it is available, then rerun the command.",
            file=sys.stderr,
        )
        return None
    return [executable, *cmd[1:]]


def _run(cmd: list[str], *, cwd: Path, env: dict[str, str] | None = None) -> int:
    resolved_cmd = _resolve_cmd(cmd)
    if resolved_cmd is None:
        return 127
    completed = subprocess.run(resolved_cmd, cwd=str(cwd), env=env, check=False)
    return int(completed.returncode)


def _popen(cmd: list[str], *, cwd: Path, env: dict[str, str] | None = None) -> subprocess.Popen[bytes] | None:
    resolved_cmd = _resolve_cmd(cmd)
    if resolved_cmd is None:
        return None
    return subprocess.Popen(resolved_cmd, cwd=str(cwd), env=env)


def _mkdocs_cmd(subcommand: str) -> list[str] | None:
    mkdocs_bin = shutil.which("mkdocs")
    if mkdocs_bin is not None:
        return [mkdocs_bin, subcommand, "-f", str(MKDOCS_CONFIG)]
    try:
        import mkdocs  # type: ignore  # noqa: F401
    except Exception:
        print(
            f"mkdocs is not installed. Install docs dependencies with: python -m pip install -r {DOCS_REQUIREMENTS.relative_to(REPO_ROOT).as_posix()}",
            file=sys.stderr,
        )
        return None
    return [sys.executable, "-m", "mkdocs", subcommand, "-f", str(MKDOCS_CONFIG)]


def _optimizer_default_out(name: str) -> Path:
    timestamp = time.strftime("%Y%m%d-%H%M%S")
    return OPTIMIZER_DIR / "runs" / f"{name}_{timestamp}"


def _safe_label(value: str) -> str:
    safe = "".join(ch if ch.isalnum() or ch in {"-", "_"} else "_" for ch in value.strip())
    safe = "_".join(part for part in safe.split("_") if part)
    return safe or "run"


def cmd_install(_args: argparse.Namespace) -> int:
    Environment(REPO_ROOT).install()
    _ensure_local_app_config()
    print("Installation complete. Run: python scripts/papers_to_table.py doctor")
    return 0


def cmd_doctor(_args):
    return Environment(REPO_ROOT).doctor()


def cmd_exec(args):
    if not args.arguments:
        raise SetupError("exec requires a tool and arguments: exec python|node|npm ...")
    return Environment(REPO_ROOT).run(args.arguments)


def cmd_review(args: argparse.Namespace) -> int:
    for field in ("backend_host", "frontend_host"):
        if getattr(args, field) not in ("127.0.0.1", "localhost", "::1"):
            raise SetupError("Review is local-only; use a loopback host.")
        if getattr(args, field) in ("localhost", "::1"):
            setattr(args, field, "127.0.0.1")
    token = secrets.token_urlsafe(32)
    env = _env_with_pythonpath(BACKEND_SRC_DIR)
    env["PAPER_APP_SESSION_TOKEN"] = token
    frontend_env = os.environ.copy()
    frontend_env["VITE_API_BASE_URL"] = f"http://{args.backend_host}:{args.backend_port}"
    origins = [origin for origin in env.get("PAPER_APP_CORS_ORIGINS", "").split(",") if origin]
    origins.append(f"http://{args.frontend_host}:{args.frontend_port}")
    env["PAPER_APP_CORS_ORIGINS"] = ",".join(dict.fromkeys(origins))
    env["PAPER_APP_APPROVED_ROOTS"] = json.dumps([str(APP_DIR / "runs")])
    if getattr(args, 'resource_limits', None):
        env['PAPER_APP_RESOURCE_LIMITS'] = json.dumps(json.loads(Path(args.resource_limits).read_text(encoding='utf-8')))

    if args.runs_dir:
        runs_dir = Path(args.runs_dir).expanduser().resolve()
        if not runs_dir.is_dir():
            print(f"Runs directory does not exist or is not a directory: {runs_dir}", file=sys.stderr)
            return 2
        frontend_env["VITE_DEFAULT_RUNS_DIR"] = str(runs_dir)
        env["PAPER_APP_APPROVED_ROOTS"] = json.dumps([str(runs_dir), str(APP_DIR / "runs")])
    backend_cmd = [
        sys.executable,
        "-m",
        "uvicorn",
        "backend.app.main:app",
        "--reload",
        "--no-proxy-headers",
        "--host",
        args.backend_host,
        "--port",
        str(args.backend_port),
    ]
    _, managed_node, managed_npm = Environment(REPO_ROOT).runtime()
    frontend_cmd = [
        str(managed_node), str(managed_npm),
        "run",
        "dev",
        "--",
        "--host",
        args.frontend_host,
        "--port",
        str(args.frontend_port),
    ]

    backend = _popen(backend_cmd, cwd=APP_DIR, env=env)
    if backend is None:
        return 127
    frontend = None
    try:
        health_url = f"http://{args.backend_host}:{args.backend_port}/api/health"
        for _ in range(60):
            if backend.poll() is not None:
                return int(backend.returncode or 1)
            try:
                with urllib.request.urlopen(health_url, timeout=1):
                    break
            except (urllib.error.URLError, TimeoutError):
                time.sleep(1)
        else:
            print("Backend health check timed out; frontend was not started.", file=sys.stderr)
            return 2
        frontend = _popen(frontend_cmd, cwd=FRONTEND_DIR, env=frontend_env)
        if frontend is None:
            return 127
        print(
            f"papers-to-table review mode ready.\n"
            f"Backend:  {health_url}\n"
            f"Frontend: http://{args.frontend_host}:{args.frontend_port}/#session={token}\n"
            f"Press Ctrl+C to stop both processes.",
            flush=True,
        )
        while True:
            if backend.poll() is not None:
                return int(backend.returncode or 1)
            if frontend.poll() is not None:
                return int(frontend.returncode or 1)
            time.sleep(1)
    except KeyboardInterrupt:
        return 130
    finally:
        for process in (frontend, backend):
            if process is None or process.poll() is not None:
                continue
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True, check=False)
            else:
                process.send_signal(signal.SIGINT)
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.terminate()




def _resolve_repo_path(path_value: str) -> str:
    candidate = Path(path_value)
    if candidate.is_absolute():
        return str(candidate)
    repo_candidate = (REPO_ROOT / candidate).resolve()
    if repo_candidate.exists():
        return str(repo_candidate)
    return path_value

def _backend_automation_cmd(args: argparse.Namespace, command: str) -> list[str]:
    cmd = [sys.executable, "-m", "backend.app.automation", command, "--config-path", _resolve_repo_path(args.config)]
    if args.table_path:
        cmd.extend(["--table-path", args.table_path])
    if args.schema_path:
        cmd.extend(["--schema-path", args.schema_path])
    if args.pdf_dir:
        cmd.extend(["--pdf-dir", args.pdf_dir])
    timeout = getattr(args, "timeout_seconds", None)
    if timeout is not None:
        cmd.extend(["--timeout-seconds", str(timeout)])
    return cmd


def cmd_preflight(args: argparse.Namespace) -> int:
    env = _env_with_pythonpath(BACKEND_SRC_DIR)
    return _run(_backend_automation_cmd(args, "preflight"), cwd=APP_DIR, env=env)


def cmd_headless(args: argparse.Namespace) -> int:
    env = _env_with_pythonpath(BACKEND_SRC_DIR)
    cmd = _backend_automation_cmd(args, "headless")
    if args.accept_all:
        cmd.append("--accept-all")
    if args.export:
        cmd.append("--export")
    return _run(cmd, cwd=APP_DIR, env=env)




def cmd_verify_contract(args: argparse.Namespace) -> int:
    env = _env_with_pythonpath(BACKEND_SRC_DIR)
    cmd = [sys.executable, "-m", "backend.app.contract_verify_cli", "--run", args.run]
    if args.json:
        cmd.append("--json")
    return _run(cmd, cwd=APP_DIR, env=env)

def cmd_eval(args: argparse.Namespace) -> int:
    env = _env_with_pythonpath(EVAL_DIR)
    cmd = [sys.executable, "-m", "paper_eval", "evaluate"]
    if args.run:
        cmd.extend(["--run", args.run])
    if args.runs_root:
        cmd.extend(["--runs-root", args.runs_root])
    if args.external_result:
        cmd.extend(["--external-result", args.external_result])
    cmd.extend(["--gold", args.gold, "--out", args.out])
    if args.schema:
        cmd.extend(["--schema", args.schema])
    if args.judge_model:
        cmd.extend(["--judge-model", args.judge_model])
    if args.judge_model_b:
        cmd.extend(["--judge-model-b", args.judge_model_b])
    if args.gold_sheet:
        cmd.extend(["--gold-sheet", args.gold_sheet])
    if args.judge_api_base:
        cmd.extend(["--judge-api-base", args.judge_api_base])
    if args.judge_api_base_b:
        cmd.extend(["--judge-api-base-b", args.judge_api_base_b])
    if args.json_output:
        cmd.append("--json-output")
    return _run(cmd, cwd=EVAL_DIR, env=env)


def cmd_optimizer_compare_models(args: argparse.Namespace) -> int:
    label = args.label or f"compare_models_{time.strftime('%Y%m%d-%H%M%S')}"
    cmd = ["bash", str(OPTIMIZER_DIR / "scripts" / "compare_models.sh"), "--label", label]
    if args.initial_model:
        cmd.extend(["--initial-model", args.initial_model])
    return _run(cmd, cwd=OPTIMIZER_DIR, env=os.environ.copy())


def cmd_optimizer_full_benchmark(args: argparse.Namespace) -> int:
    label = args.label or f"full_benchmark_{time.strftime('%Y%m%d-%H%M%S')}"
    cmd = ["bash", str(OPTIMIZER_DIR / "scripts" / "full_benchmark.sh")]
    if args.resume:
        cmd.extend(["--resume", args.resume])
    else:
        cmd.extend(["--label", label])
    if args.initial_model:
        cmd.extend(["--initial-model", args.initial_model])
    return _run(cmd, cwd=OPTIMIZER_DIR, env=os.environ.copy())


def _remove_external_results(config: dict) -> None:
    manifests = config.get("benchmarks", {}).get("manifests", {})
    if not isinstance(manifests, dict):
        return
    for manifest in manifests.values():
        if isinstance(manifest, dict):
            manifest.pop("external_results", None)


def _resolve_optimizer_config_paths(config: dict, *, source_config: Path) -> None:
    base_dir = source_config.resolve().parent

    def resolve(value: object) -> object:
        if not isinstance(value, str) or not value.strip():
            return value
        candidate = Path(value)
        if candidate.is_absolute():
            return str(candidate)
        return str((base_dir / candidate).resolve())

    for section_name in ("main_app", "eval_app"):
        section = config.get(section_name)
        if isinstance(section, dict):
            for key in ("repo_root", "base_config_path"):
                if key in section:
                    section[key] = resolve(section[key])

    manifests = config.get("benchmarks", {}).get("manifests", {})
    if isinstance(manifests, dict):
        for manifest in manifests.values():
            if not isinstance(manifest, dict):
                continue
            for key in ("table_path", "schema_path", "pdf_dir", "gold_path", "eval_schema_path"):
                if key in manifest:
                    manifest[key] = resolve(manifest[key])
            for external in manifest.get("external_results", []) or []:
                if not isinstance(external, dict):
                    continue
                for replicate in external.get("replicates", []) or []:
                    if isinstance(replicate, dict) and "path" in replicate:
                        replicate["path"] = resolve(replicate["path"])


def _filter_compare_config_for_dev_check(
    config: dict,
    *,
    model_id: str,
    suite_id: str = "dev_fast_suite",
    benchmark_id: str | None = None,
    allow_holdout: bool = False,
) -> dict:
    config = json.loads(json.dumps(config))
    config.setdefault("operator_todo", {}).setdefault("notes", []).append(
        "Run-local development check: one model, deterministic single pass, no external result scoring. "
        "Checked-in optimizer configs were not changed."
    )

    candidate_sources = list(config.get("compare_candidates") or [])
    if isinstance(config.get("baseline_candidate"), dict):
        candidate_sources.insert(0, config["baseline_candidate"])
    matching = [candidate for candidate in candidate_sources if candidate.get("text_model_id") == model_id]
    if matching:
        selected = json.loads(json.dumps(matching[0]))
    elif candidate_sources:
        selected = json.loads(json.dumps(candidate_sources[0]))
    else:
        raise ValueError(f"Model id {model_id!r} cannot be materialized because config has no candidate template")

    selected["text_model_id"] = model_id
    if selected.get("vision_model_id") is not None:
        selected["vision_model_id"] = model_id
    config["baseline_candidate"] = selected
    config["compare_candidates"] = [selected]

    search_space = config.get("search_space")
    if isinstance(search_space, dict):
        search_space["text_model_ids"] = [model_id]
        if "vision_model_ids" in search_space:
            search_space["vision_model_ids"] = [model_id]

    manifests = (config.get("benchmarks") or {}).get("manifests") or {}
    suites = config.setdefault("benchmark_suites", {})

    if benchmark_id:
        resolved_bench = benchmark_id
        if resolved_bench not in manifests and resolved_bench.startswith("bench_"):
            stripped = resolved_bench[len("bench_") :]
            if stripped in manifests:
                resolved_bench = stripped
            elif f"{stripped}_det" in manifests:
                resolved_bench = f"{stripped}_det"
            elif stripped == "genome_editing" and "genome_editing_tools_det" in manifests:
                resolved_bench = "genome_editing_tools_det"
        if resolved_bench not in manifests:
            available = ", ".join(sorted(manifests.keys()))
            raise ValueError(f"Benchmark id {benchmark_id!r} is not defined; available: {available}")
        kind = str((manifests[resolved_bench] or {}).get("benchmark_kind") or "")
        if not allow_holdout and "holdout" in kind:
            raise ValueError(
                f"Benchmark {resolved_bench!r} belongs to the locked holdout split. "
                "Keep holdout untouched during iterative development (or pass --allow-holdout explicitly)."
            )
        suites["dev_check"] = {
            "benchmark_ids": [resolved_bench],
            "aggregation": {
                "method": "weighted_mean",
                "primary_metric": "content_correctness",
                "weights": {resolved_bench: 1.0},
            },
            "description": "Single-benchmark development check suite.",
            "split": "dev",
        }
        effective_suite_id = "dev_check"
    else:
        if suite_id not in suites:
            available_suites = ", ".join(sorted(suites.keys()))
            raise ValueError(f"Suite id {suite_id!r} is not defined; available: {available_suites}")
        if not allow_holdout and suite_id in ("holdout_suite", "full_suite"):
            raise ValueError(
                f"Suite {suite_id!r} includes the locked holdout split. "
                "Use smoke_suite, dev_fast_suite, dev_check_suite, or dev_suite for development checks "
                "(or pass --allow-holdout explicitly)."
            )
        suite_benchmarks = list((suites[suite_id] or {}).get("benchmark_ids") or [])
        if not allow_holdout:
            for b_id in suite_benchmarks:
                kind = str((manifests.get(b_id) or {}).get("benchmark_kind") or "")
                if "holdout" in kind:
                    raise ValueError(
                        f"Suite {suite_id!r} contains holdout benchmark {b_id!r}; pass --allow-holdout explicitly."
                    )
        effective_suite_id = suite_id

    config.setdefault("compare", {})["suite_id"] = effective_suite_id
    config["replicates"] = {"count": 1, "continue_on_failure": True}
    _remove_external_results(config)
    return config


def cmd_optimizer_dev_check(args: argparse.Namespace) -> int:
    label = args.label or f"dev_check_{time.strftime('%Y%m%d-%H%M%S')}"
    safe_label = _safe_label(label)
    run_root = OPTIMIZER_DIR / "runs" / safe_label
    materialized_dir = run_root / "materialized_configs"
    experiment_dir = run_root / "dev_check" / "experiment"
    materialized_dir.mkdir(parents=True, exist_ok=True)
    experiment_dir.mkdir(parents=True, exist_ok=True)

    source_config = OPTIMIZER_DIR / "configs" / "benchmark_suites.json"
    target_config = materialized_dir / "dev_check_benchmark_suites.json"
    with open(source_config, "r", encoding="utf-8") as handle:
        config = json.load(handle)
    _resolve_optimizer_config_paths(config, source_config=source_config)
    try:
        materialized = _filter_compare_config_for_dev_check(
            config,
            model_id=args.model,
            suite_id=args.suite,
            benchmark_id=args.benchmark_id,
            allow_holdout=bool(args.allow_holdout),
        )
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    with open(target_config, "w", encoding="utf-8") as handle:
        json.dump(materialized, handle, indent=2)
        handle.write("\n")

    effective_suite_id = str(materialized["compare"]["suite_id"])
    env = _env_with_pythonpath(OPTIMIZER_DIR)
    print(f"Dev-check config: {target_config}", flush=True)
    print(f"Dev-check suite:  {effective_suite_id}", flush=True)
    print(f"Experiment dir:   {experiment_dir}", flush=True)
    preflight = _run(
        [sys.executable, "-m", "paper_optimizer.cli", "preflight", "--config", str(target_config)],
        cwd=OPTIMIZER_DIR,
        env=env,
    )
    if preflight != 0:
        return preflight
    return _run(
        [
            sys.executable,
            "-m",
            "paper_optimizer.cli",
            "compare",
            "--config",
            str(target_config),
            "--out",
            str(experiment_dir),
            "--suite",
            effective_suite_id,
            "--replicates",
            "1",
        ],
        cwd=OPTIMIZER_DIR,
        env=env,
    )


def cmd_optimizer_diff(args: argparse.Namespace) -> int:
    cmd = [
        sys.executable,
        "-m",
        "paper_optimizer.cli",
        "diff",
        "--baseline",
        str(Path(args.baseline).resolve()),
        "--candidate",
        str(Path(args.candidate).resolve()),
        "--replicate",
        str(args.replicate),
        "--min-net-wins",
        str(args.min_net_wins),
        "--format",
        args.format,
    ]
    if args.baseline_candidate:
        cmd.extend(["--baseline-candidate", args.baseline_candidate])
    if args.candidate_id:
        cmd.extend(["--candidate-id", args.candidate_id])
    if args.benchmarks:
        cmd.extend(["--benchmarks", args.benchmarks])
    if args.out:
        cmd.extend(["--out", str(Path(args.out).resolve())])
    if args.markdown:
        cmd.extend(["--markdown", str(Path(args.markdown).resolve())])
    return _run(cmd, cwd=OPTIMIZER_DIR, env=_env_with_pythonpath(OPTIMIZER_DIR))


def cmd_docs_serve(args: argparse.Namespace) -> int:
    cmd = _mkdocs_cmd("serve")
    if cmd is None:
        return 2
    cmd.extend(["--dev-addr", f"{args.host}:{args.port}"])
    return _run(cmd, cwd=REPO_ROOT, env=os.environ.copy())


def cmd_docs_build(args: argparse.Namespace) -> int:
    cmd = _mkdocs_cmd("build")
    if cmd is None:
        return 2
    if args.strict:
        cmd.append("--strict")
    return _run(cmd, cwd=REPO_ROOT, env=os.environ.copy())


def _strip_leading_dashdash(extra: list[str]) -> list[str]:
    if extra and extra[0] == "--":
        return extra[1:]
    return extra


def _run_test_target(target: str, extra_args: list[str]) -> int:
    if target == "backend":
        env = _env_with_pythonpath(BACKEND_SRC_DIR)
        cmd = [sys.executable, "-m", "pytest", "tests/backend"]
        if not any(arg == "-m" or arg.startswith("-m") for arg in extra_args):
            cmd.extend(["-m", "not e2e and not smoke"])
        cmd.extend(extra_args)
        return _run(cmd, cwd=APP_DIR, env=env)
    if target == "frontend":
        _, managed_node, managed_npm = Environment(REPO_ROOT).runtime()
        cmd = [str(managed_node), str(managed_npm), "test", "--", "--run", *extra_args]
        return _run(cmd, cwd=FRONTEND_DIR, env=os.environ.copy())
    if target == "eval":
        env = _env_with_pythonpath(EVAL_DIR)
        cmd = [sys.executable, "-m", "pytest", "tests", *extra_args]
        return _run(cmd, cwd=EVAL_DIR, env=env)
    if target == "optimizer":
        env = _env_with_pythonpath(OPTIMIZER_DIR)
        env.setdefault("MPLBACKEND", "Agg")
        cmd = [sys.executable, "-m", "pytest", "tests", *extra_args]
        return _run(cmd, cwd=OPTIMIZER_DIR, env=env)
    if target == "agent-kit":
        cmd = [sys.executable, "-m", "pytest", str(AGENT_KIT_DIR / "tests"), *extra_args]
        return _run(cmd, cwd=REPO_ROOT, env=os.environ.copy())
    raise SetupError(f"Unknown test target: {target}")


def cmd_test(args: argparse.Namespace) -> int:
    extra_args = _strip_leading_dashdash(list(args.extra_args))
    if args.target != "all":
        return _run_test_target(args.target, extra_args)
    if extra_args:
        print(
            "Extra arguments are not supported with 'test all'. Pass them to a single suite target instead.",
            file=sys.stderr,
        )
        return 2
    suites = ("backend", "frontend", "eval", "optimizer", "agent-kit")
    results: list[tuple[str, int]] = []
    for suite in suites:
        print(f"== Running test suite: {suite} ==", flush=True)
        code = _run_test_target(suite, [])
        results.append((suite, code))
        print(flush=True)
    print("== Test Summary ==", flush=True)
    for suite, code in results:
        status = "PASS" if code == 0 else f"FAIL (exit {code})"
        print(f"  {suite:<12} {status}", flush=True)
    return 0 if all(code == 0 for _, code in results) else 1


def cmd_dev(args: argparse.Namespace) -> int:
    extra_args = _strip_leading_dashdash(list(args.extra_args))
    if args.target == "backend":
        env = _env_with_pythonpath(BACKEND_SRC_DIR)
        cmd = [sys.executable, "-m", "uvicorn", "backend.app.main:app", "--reload", "--no-proxy-headers"]
        if not any(arg == "--host" or arg.startswith("--host=") for arg in extra_args):
            cmd.extend(["--host", "127.0.0.1"])
        if not any(arg == "--port" or arg.startswith("--port=") for arg in extra_args):
            cmd.extend(["--port", "8000"])
        cmd.extend(extra_args)
        return _run(cmd, cwd=APP_DIR, env=env)
    if args.target == "frontend":
        _, managed_node, managed_npm = Environment(REPO_ROOT).runtime()
        cmd = [str(managed_node), str(managed_npm), "run", "dev"]
        if extra_args:
            cmd.extend(["--", *extra_args])
        return _run(cmd, cwd=FRONTEND_DIR, env=os.environ.copy())
    if args.target == "build-frontend":
        _, managed_node, managed_npm = Environment(REPO_ROOT).runtime()
        cmd = [str(managed_node), str(managed_npm), "run", "build", *extra_args]
        return _run(cmd, cwd=FRONTEND_DIR, env=os.environ.copy())
    raise SetupError(f"Unknown dev target: {args.target}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="papers-to-table")
    subparsers = parser.add_subparsers(dest="command", required=True)

    install = subparsers.add_parser("install", help="Install backend, frontend, eval, and optimizer dependencies")
    install.set_defaults(func=cmd_install)

    update = subparsers.add_parser("update", help="Refresh Node LTS and install dependencies from this checkout")
    update.set_defaults(func=cmd_install)
    doctor = subparsers.add_parser("doctor", help="Check local runtime and dependency readiness without network access")
    doctor.set_defaults(func=cmd_doctor)
    execute = subparsers.add_parser("exec", help="Run a tool with project-local runtimes (also usable for repair)")
    execute.add_argument("arguments", nargs=argparse.REMAINDER)
    execute.set_defaults(func=cmd_exec)

    review = subparsers.add_parser("review", help="Start backend and frontend together for browser review mode")
    review.add_argument("--backend-host", default="127.0.0.1")
    review.add_argument("--backend-port", type=int, default=8000)
    review.add_argument("--frontend-host", default="127.0.0.1")
    review.add_argument("--frontend-port", type=int, default=5173)
    review.add_argument("--resource-limits", help="Trusted JSON resource-limit overrides for this launch")
    review.add_argument("--runs-dir", help="Initial runs directory shown in the browser review interface")
    review.set_defaults(func=cmd_review)

    for name, help_text, handler in (
        ("preflight", "Run main-app preflight from the terminal", cmd_preflight),
        ("headless", "Run main-app extraction without the browser UI", cmd_headless),
    ):
        sub = subparsers.add_parser(name, help=help_text)
        sub.add_argument("--config", required=True)
        sub.add_argument("--table-path")
        sub.add_argument("--schema-path")
        sub.add_argument("--pdf-dir")
        sub.add_argument("--timeout-seconds", type=float)
        if name == "headless":
            sub.add_argument("--accept-all", action="store_true")
            sub.add_argument("--export", action="store_true")
        sub.set_defaults(func=handler)

    verify_cmd = subparsers.add_parser("verify-contract", help="Validate run-bundle artifact contracts")
    verify_cmd.add_argument("--run", required=True, help="Path to run bundle directory")
    verify_cmd.add_argument("--json", action="store_true", help="Emit machine-readable JSON")
    verify_cmd.set_defaults(func=cmd_verify_contract)

    eval_cmd = subparsers.add_parser("eval", help="Evaluate one run bundle or a runs root")
    eval_cmd.add_argument("--run")
    eval_cmd.add_argument("--runs-root")
    eval_cmd.add_argument("--external-result")
    eval_cmd.add_argument("--gold", required=True)
    eval_cmd.add_argument("--schema")
    eval_cmd.add_argument("--out", required=True)
    eval_cmd.add_argument("--judge-model")
    eval_cmd.add_argument("--judge-model-b")
    eval_cmd.add_argument("--gold-sheet", help="Gold workbook sheet name override for reproducible eval joins")
    eval_cmd.add_argument("--judge-api-base", help="Primary judge API base URL")
    eval_cmd.add_argument("--judge-api-base-b", help="Secondary judge API base URL for dual-judge mode")
    eval_cmd.add_argument("--json-output", action="store_true", help="Emit machine-readable eval JSON to stdout")
    eval_cmd.set_defaults(func=cmd_eval)

    optimizer = subparsers.add_parser("optimizer", help="Run optimizer companion workflows")
    optimizer_sub = optimizer.add_subparsers(dest="optimizer_command", required=True)

    compare = optimizer_sub.add_parser("compare-models", help="Run the canonical model-comparison workflow")
    compare.add_argument("--label")
    compare.add_argument(
        "--initial-model",
        help="Run a run-local model-compare config limited to this text model id",
    )
    compare.set_defaults(func=cmd_optimizer_compare_models)

    full_benchmark = optimizer_sub.add_parser(
        "full-benchmark",
        help="Run the full phased benchmark workflow",
    )
    full_benchmark.add_argument("--label")
    full_benchmark.add_argument("--resume", help="Resume from a full-benchmark overnight_manifest.json")
    full_benchmark.add_argument(
        "--initial-model",
        help="Start with a run-local model-compare config limited to this text model id",
    )
    full_benchmark.set_defaults(func=cmd_optimizer_full_benchmark)

    dev_check = optimizer_sub.add_parser(
        "dev-check",
        help="Run one configured model on a deterministic DEV suite (or single benchmark) for development feedback",
    )
    dev_check.add_argument("--label", help="Run directory label under tools/optimizer/runs")
    dev_check.add_argument("--model", default="qwen/qwen3.8-27b", help="Model id to test (default: qwen/qwen3.8-27b)")
    dev_check.add_argument(
        "--suite",
        default="dev_fast_suite",
        help="Suite id from benchmark_suites.json (default: dev_fast_suite; also smoke_suite, dev_check_suite, dev_suite)",
    )
    dev_check.add_argument(
        "--benchmark-id",
        help="Optional single benchmark id override from benchmark_suites.json (e.g. genome_editing_tools_det)",
    )
    dev_check.add_argument(
        "--allow-holdout",
        action="store_true",
        help="Explicitly allow running a holdout benchmark or suite (blocked by default during dev checks)",
    )
    dev_check.set_defaults(func=cmd_optimizer_dev_check)

    diff_cmd = optimizer_sub.add_parser(
        "diff",
        help="Compare a baseline and candidate run cell-by-cell with guardrail checks",
    )
    diff_cmd.add_argument("--baseline", required=True, help="Baseline optimizer experiment or eval directory")
    diff_cmd.add_argument("--candidate", required=True, help="Candidate optimizer experiment or eval directory")
    diff_cmd.add_argument("--baseline-candidate", help="Candidate id in baseline experiment when multiple exist")
    diff_cmd.add_argument("--candidate-id", help="Candidate id in candidate experiment when multiple exist")
    diff_cmd.add_argument("--replicate", type=int, default=1, help="Replicate index to compare (default: 1)")
    diff_cmd.add_argument("--benchmarks", help="Optional comma-separated benchmark ids to include")
    diff_cmd.add_argument("--min-net-wins", type=int, default=1, help="Minimum net cell wins (wins - losses) to emit keep")
    diff_cmd.add_argument("--format", choices=("markdown", "json"), default="markdown", help="Output format")
    diff_cmd.add_argument("--out", help="Optional JSON output path")
    diff_cmd.add_argument("--markdown", help="Optional markdown summary output path")
    diff_cmd.set_defaults(func=cmd_optimizer_diff)

    docs = subparsers.add_parser("docs", help="Serve or build the MkDocs manual")
    docs_sub = docs.add_subparsers(dest="docs_command", required=True)

    docs_serve = docs_sub.add_parser("serve", help="Serve docs locally")
    docs_serve.add_argument("--host", default="127.0.0.1")
    docs_serve.add_argument("--port", type=int, default=8001)
    docs_serve.set_defaults(func=cmd_docs_serve)

    docs_build = docs_sub.add_parser("build", help="Build static docs")
    docs_build.add_argument("--strict", action="store_true")
    docs_build.set_defaults(func=cmd_docs_build)

    test_cmd = subparsers.add_parser(
        "test",
        help="Run test suites (backend, frontend, eval, optimizer, agent-kit, all)",
    )
    test_cmd.add_argument(
        "target",
        choices=("backend", "frontend", "eval", "optimizer", "agent-kit", "all"),
        help="Test suite to run",
    )
    test_cmd.add_argument(
        "extra_args",
        nargs=argparse.REMAINDER,
        help="Additional arguments forwarded to the underlying test runner",
    )
    test_cmd.set_defaults(func=cmd_test)

    dev_cmd = subparsers.add_parser(
        "dev",
        help="Run individual development servers or build the frontend",
    )
    dev_cmd.add_argument(
        "target",
        choices=("backend", "frontend", "build-frontend"),
        help="Development target to run",
    )
    dev_cmd.add_argument(
        "extra_args",
        nargs=argparse.REMAINDER,
        help="Additional arguments forwarded to the underlying command",
    )
    dev_cmd.set_defaults(func=cmd_dev)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "docs" and (REPO_ROOT / ".runtime/node.json").exists():
            managed = Environment(REPO_ROOT)
            if Path(sys.executable).absolute() != managed.python.absolute():
                return subprocess.call([str(managed.python), str(Path(__file__).resolve()), *(argv if argv is not None else sys.argv[1:])], env=managed.environment())
            os.environ.update(managed.environment())
        if args.command not in ("install", "update", "doctor", "exec", "docs"):
            managed = Environment(REPO_ROOT)
            managed.require_ready()
            if Path(sys.executable).absolute() != managed.python.absolute():
                return subprocess.call([str(managed.python), str(Path(__file__).resolve()), *(argv if argv is not None else sys.argv[1:])], env=managed.environment())
            os.environ.update(managed.environment())
        return int(args.func(args))
    except (SetupError, OSError, subprocess.SubprocessError) as exc:
        print(f"Setup/command failed: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
