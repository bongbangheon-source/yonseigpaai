"""Manage the two local Yonsei stacks and connect the app to development."""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from functools import cache
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import monotonic, sleep
from urllib.parse import urlsplit

from scripts.check_phase03_http import PROFILES, LocalApi

ROOT = Path(__file__).resolve().parents[1]
DEV_DIR = ROOT / ".local/supabase-dev"
TEST_DIR = ROOT / ".venv/phase03-stack"
DEV_ID = "yonsei_planner_development"
TEST_ID = "yonsei_planner_phase03_stack"
DEV_API_PORT = 55321
DEV_DB_PORT = 55322
DEV_NETWORK = "yonsei_planner_dev_loopback"
DOCKER_BIND = "com.docker.network.bridge.host_binding_ipv4"
LOCAL_DOCKER_HOSTS = {"npipe:////./pipe/docker_engine", "npipe:////./pipe/dockerDesktopLinuxEngine",
                      "unix:///var/run/docker.sock"}
API_ORIGIN = "http://127.0.0.1:8000"
LLM_KEYS = ("LLM_MODE", "OPENAI_API_KEY", "OPENAI_MODEL", "OPENAI_BUDGET_SCOPE",
            "OPENAI_SYNTHETIC_ACCOUNT", "AI_LEDGER_SERVICE_KEY", "ENABLE_EXTERNAL_AI_PROCESSING")
APP_KEYS = ("STUDENT_SUPABASE_URL", "STUDENT_SUPABASE_PUBLISHABLE_KEY", "STUDENT_API_ORIGIN", *LLM_KEYS)
ASSIGNMENT = re.compile(r"^\s*(?:export\s+)?([A-Z_][A-Z0-9_]*)\s*=(.*)$")


def executable():
    bundled = ROOT / ".venv/supabase-cli/node_modules/@supabase/cli-windows-x64/bin/supabase.exe"
    path = str(bundled) if bundled.is_file() else shutil.which("supabase")
    if path is None:
        raise ValueError("Supabase CLI 3.4.0 is required")
    return path


def target(workdir, expected_id):
    if expected_id not in {DEV_ID, TEST_ID}:
        raise ValueError("Unknown local Supabase project")
    expected_dir = DEV_DIR if expected_id == DEV_ID else TEST_DIR
    if workdir.resolve() != expected_dir or expected_dir.resolve() != expected_dir:
        raise ValueError("Refusing a different Supabase workdir")
    supabase = workdir / "supabase"
    if ((supabase / ".temp/project-ref").exists() or (supabase / ".link.json").exists()
            or supabase.resolve() != supabase):
        raise ValueError("Refusing a linked or redirected Supabase workdir")
    settings = json.loads((supabase / "config.jsonc").read_text(encoding="utf-8"))
    if (settings.get("project_id") != expected_id
            or settings.get("experimental", {}).get("stack") is not (expected_id == TEST_ID)):
        raise ValueError("Supabase project ID or runtime does not match the requested environment")
    return supabase


def prepare(workdir, project_id):
    source = ROOT / "supabase"
    destination = workdir / "supabase"
    if workdir.resolve() != workdir or destination.resolve() != destination:
        raise ValueError("Refusing a redirected Supabase workdir")
    if (destination / "config.jsonc").exists():
        target(workdir, project_id)
    else:
        config = json.loads((source / "config.jsonc").read_text(encoding="utf-8"))
        if project_id == DEV_ID:
            config["project_id"] = DEV_ID
            config["api"]["port"] = DEV_API_PORT
            config["db"]["port"] = DEV_DB_PORT
            config["experimental"]["stack"] = False
        destination.mkdir(parents=True, exist_ok=True)
        (destination / "config.jsonc").write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    target(workdir, project_id)
    for path in ("migrations", "tests"):
        shutil.copytree(source / path, destination / path, dirs_exist_ok=True)
    seed = source / ("development_seed.sql" if project_id == DEV_ID else "seed.sql")
    shutil.copy2(seed, destination / "seed.sql")
    if not (destination / "supabase.lock").exists():
        shutil.copy2(source / "supabase.lock", destination / "supabase.lock")


def cli_environment():
    env = {name: value for name, value in os.environ.items()
           if not name.upper().startswith(("SUPABASE_", "DATABASE_", "NEXT_PUBLIC_"))}
    cli_home = ROOT / ".local/supabase-cli"
    cli_home.mkdir(parents=True, exist_ok=True)
    env.update(SUPABASE_TELEMETRY_DISABLED="1", DO_NOT_TRACK="1", SUPABASE_HOME=str(cli_home))
    return env


def require_local_docker():
    context = subprocess.run(["docker", "context", "inspect", "--format", "{{json .Endpoints.docker.Host}}"],
                             capture_output=True, check=True, text=True, timeout=15)
    host = json.loads(context.stdout)
    if host not in LOCAL_DOCKER_HOSTS or os.getenv("DOCKER_HOST", host) != host:
        raise ValueError("Only the selected local Docker engine may be used")


def ensure_development_network():
    require_local_docker()
    def docker(*args):
        return subprocess.run(["docker", "network", *args], capture_output=True, check=False, timeout=30)

    result = docker("inspect", DEV_NETWORK)
    if result.returncode:
        created = docker("create", "--driver", "bridge", "--opt", f"{DOCKER_BIND}=127.0.0.1",
                         "--label", f"yonsei-planner={DEV_ID}", DEV_NETWORK)
        if created.returncode:
            raise RuntimeError("Could not create the dedicated loopback Docker network")
        result = docker("inspect", DEV_NETWORK)
    if result.returncode:
        raise RuntimeError("Could not inspect the dedicated Docker network")
    (network,) = json.loads(result.stdout)
    if (network["Driver"] != "bridge" or network["Options"].get(DOCKER_BIND) != "127.0.0.1"
            or network["Labels"].get("yonsei-planner") != DEV_ID):
        raise ValueError("Development Docker network ownership or loopback binding is invalid")


def verify_development_listeners():
    if os.name != "nt":
        return
    result = subprocess.run(["netstat", "-ano"], capture_output=True, check=True, text=True)
    addresses = {port: [] for port in (DEV_API_PORT, DEV_DB_PORT)}
    for line in result.stdout.splitlines():
        fields = line.split()
        if len(fields) == 5 and fields[3] == "LISTENING":
            host, _, port = fields[1].rpartition(":")
            if port.isdecimal() and int(port) in addresses:
                addresses[int(port)].append(host)
    if any(not hosts or not set(hosts) <= {"127.0.0.1", "[::1]"} for hosts in addresses.values()):
        raise ValueError("Development Supabase host listeners are not loopback-only")


def cli(workdir, project_id, *args):
    target(workdir, project_id)
    if args[:2] == ("db", "reset") and project_id != TEST_ID:
        raise ValueError("Database reset is reserved for the isolated test stack")
    forbidden = {"--remote", "--linked", "--db-url", "--stack", "--all", "--workdir", "--no-backup"}
    if any(arg.partition("=")[0] in forbidden for arg in args):
        raise ValueError("Only the selected local stack may be targeted")
    require_local_docker()
    result = subprocess.run(
        [executable(), *args, "--workdir", str(workdir), "--output-format", "json"],
        check=False, cwd=workdir, env=cli_environment(), capture_output=True, text=True, encoding="utf-8", timeout=240,
    )
    if result.returncode:
        raise RuntimeError(f"Supabase {' '.join(args[:2])} failed (exit {result.returncode})")
    return result.stdout


def status(workdir, project_id):
    response = json.loads(cli(workdir, project_id, "status"))
    settings = response.get("env", response)
    api = LocalApi(settings)
    if project_id == DEV_ID:
        if (api.host, api.port) != ("127.0.0.1", DEV_API_PORT):
            raise ValueError("Development Supabase API did not use its configured loopback endpoint")
        verify_development_listeners()
    if project_id == TEST_ID and api.port == DEV_API_PORT:
        raise ValueError("Test stack resolved to the development endpoint")
    return settings


def configured_values(path=None):
    path = path or ROOT / ".env"
    values = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            match = ASSIGNMENT.match(line)
            if match and match[1] in APP_KEYS:
                values[match[1]] = match[2].strip().strip("\"'")
    values.setdefault("STUDENT_API_ORIGIN", API_ORIGIN)
    return values


def connect(path, settings):
    api = LocalApi(settings)
    if not api.key.startswith("sb_publishable_"):
        raise ValueError("Development Auth requires a publishable key")
    api.request("GET", "/auth/v1/settings", (200,))
    api.request("GET", f"{PROFILES}?select=id&limit=0", (401, 403))
    original = path.read_bytes()
    newline = "\r\n" if b"\r\n" in original else "\n"
    lines = original.decode("utf-8-sig").splitlines(keepends=True)
    updates = {"STUDENT_SUPABASE_URL": settings["API_URL"], "STUDENT_SUPABASE_PUBLISHABLE_KEY": api.key}
    if all(configured_values(path).get(key) == value for key, value in updates.items()):
        return
    backup = path.with_name(".env.01-final-before-development")
    if not backup.exists():
        with backup.open("xb") as stream:
            stream.write(original)
    kept = [line for line in lines if not ((match := ASSIGNMENT.match(line)) and match[1] in updates)]
    preserved = "".join(kept)
    if preserved and not preserved.endswith(("\r", "\n")):
        preserved += newline
    if original.startswith(b"\xef\xbb\xbf"):
        preserved = "\ufeff" + preserved
    with NamedTemporaryFile(dir=path.parent, prefix=".env.", delete=False) as staged:
        temporary = Path(staged.name)
        staged.write((preserved + "".join(f"{key}={value}{newline}" for key, value in updates.items())).encode("utf-8"))
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


ROADMAP_SECRET = "STUDENT_ROADMAP_SERVICE_KEY"


@cache
def dev_roadmap_key(origin):
    if origin != f"http://127.0.0.1:{DEV_API_PORT}":
        return None
    settings = status(DEV_DIR, DEV_ID)
    if settings["API_URL"] == origin:
        return settings["SERVICE_ROLE_KEY"]
    return None


def app_environment(*, include_roadmap_secret=True):
    values = configured_values()
    origin = urlsplit(values["STUDENT_API_ORIGIN"])
    if (origin.scheme != "http" or origin.hostname != "127.0.0.1" or not origin.port
            or origin.path or origin.query or origin.fragment or origin.username or origin.password):
        raise ValueError("STUDENT_API_ORIGIN must be an HTTP loopback origin with a port")
    env = {name: value for name, value in os.environ.items()
           if not name.upper().startswith(("SUPABASE_", "NEXT_PUBLIC_SUPABASE_", "DATABASE_"))}
    env.update(values, NEXT_TELEMETRY_DISABLED="1")
    env.update({key: os.environ[key] for key in LLM_KEYS if key in os.environ})
    credential = env.pop(ROADMAP_SECRET, None)
    if include_roadmap_secret:
        credential = credential or dev_roadmap_key(env["STUDENT_SUPABASE_URL"].rstrip("/"))
        if credential:
            env[ROADMAP_SECRET] = credential
    return env


def seed_academic_rules():
    from apps.api.a13_adopted import bundle
    from scripts.adopt_a13 import render_sql

    with NamedTemporaryFile(dir=DEV_DIR, prefix="a13-", suffix=".sql", delete=False) as script:
        path = Path(script.name)
        script.write(render_sql(bundle()).encode("utf-8"))
    try:
        cli(DEV_DIR, DEV_ID, "db", "query", "--file", str(path))
    finally:
        path.unlink(missing_ok=True)


def development_containers(action):
    target(DEV_DIR, DEV_ID)
    result = subprocess.run(
        ["node", str(ROOT / "scripts/local_supabase_docker.mjs"), action, str(DEV_DIR)],
        cwd=ROOT, capture_output=True, check=False, text=True, encoding="utf-8", timeout=240,
    )
    if result.returncode not in (0, 3, 4):
        raise RuntimeError(result.stderr.strip() or f"Development Docker action failed ({action})")
    return result.returncode


def start(workdir, project_id):
    if project_id == TEST_ID:
        cli(workdir, project_id, "start", "--runtime", "docker", "--eager")
        return status(workdir, project_id)
    ensure_development_network()
    try:
        container_state = development_containers("start")
        if container_state == 3:
            cli(workdir, project_id, "start", "--network-id", DEV_NETWORK)
        if container_state:
            development_containers("stop")
            development_containers("bind")
            if development_containers("start") != 0:
                raise RuntimeError("Development containers did not retain their explicit loopback bindings")
        settings = status(workdir, project_id)
        api = LocalApi(settings)
        deadline = monotonic() + 40
        while True:
            try:
                api.request("GET", "/auth/v1/settings", (200,))
                api.request("GET", f"{PROFILES}?select=id&limit=0", (401, 403))
                api.request("GET", "/storage/v1/status", (200,))
                return settings
            except (OSError, AssertionError):
                if monotonic() >= deadline:
                    raise RuntimeError("Development Auth, Data API or Storage did not become ready") from None
                sleep(0.5)
    except (OSError, ValueError, RuntimeError, KeyError, subprocess.TimeoutExpired):
        development_containers("stop")
        raise


def stop(workdir, project_id):
    target(workdir, project_id)
    if project_id == DEV_ID:
        development_containers("stop")
    else:
        cli(workdir, project_id, "stop")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("start-dev", "stop-dev", "connect-dev", "migrate-dev", "seed-dev",
                                           "start-test", "stop-test", "migrate-test", "test-db", "serve-api", "serve-web"))
    action = parser.parse_args().action
    if action in {"serve-api", "serve-web"}:
        env = app_environment(include_roadmap_secret=action == "serve-api")
        if action == "serve-api":
            port = str(urlsplit(env["STUDENT_API_ORIGIN"]).port)
            return subprocess.call([sys.executable, "-m", "uvicorn", "apps.api.main:app", "--host", "127.0.0.1",
                                    "--port", port], cwd=ROOT, env=env)
        for key in {*APP_KEYS[:2], *LLM_KEYS, *(name for name in env if name.upper().startswith("OPENAI_"))}:
            env.pop(key, None)
        return subprocess.call(["node", "node_modules/next/dist/bin/next", "dev", "--hostname", "127.0.0.1"],
                               cwd=ROOT / "apps/web", env=env)
    workdir, project_id = (TEST_DIR, TEST_ID) if action.endswith("-test") or action == "test-db" else (DEV_DIR, DEV_ID)
    if action.startswith(("start-", "migrate-")):
        prepare(workdir, project_id)
    if action.startswith("start-"):
        start(workdir, project_id)
    elif action.startswith("stop-"):
        stop(workdir, project_id)
    elif action == "connect-dev":
        connect(ROOT / ".env", status(workdir, project_id))
    elif action.startswith("migrate-"):
        status(workdir, project_id)
        cli(workdir, project_id, "migration", "up")
    elif action == "seed-dev":
        seed_academic_rules()
    else:
        print(cli(workdir, project_id, "test", "db"))
    print(f"{action}: {project_id}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, RuntimeError, KeyError, AssertionError, subprocess.TimeoutExpired) as exc:
        sys.exit(str(exc) if isinstance(exc, (ValueError, RuntimeError)) else type(exc).__name__)
