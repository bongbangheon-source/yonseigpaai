"""Create dedicated loopback Supabase stacks from the repository fixtures."""

import argparse
import json
import os
import re
import shutil
import socket
import subprocess
import tempfile
from contextlib import contextmanager
from secrets import randbelow
from urllib.parse import urlsplit

from scripts import local_supabase as local


@contextmanager
def environment(kind, suffix=None):
    suffix = suffix or os.getenv("FINAL065_STACK_SUFFIX", "local")
    if not re.fullmatch("[a-z0-9]{1,12}", suffix):
        raise ValueError("Invalid FINAL 06.5 stack suffix")
    project = f"yonsei_final065_{kind}_{suffix}"
    workdir = local.ROOT / ".local" / "final065" / project
    original = local.TEST_ID, local.TEST_DIR
    local.TEST_ID, local.TEST_DIR = project, workdir
    try:
        if not (workdir / "supabase/config.jsonc").is_file():
            destination = workdir / "supabase"
            if destination.resolve() != destination:
                raise ValueError("Refusing a redirected reproduction directory")
            config = json.loads((local.ROOT / "supabase/config.jsonc").read_bytes())
            config["project_id"] = project
            assigned = set()
            for section in ("api", "db"):
                for _ in range(30):
                    # The Supabase native runtime reserves public ports 10000–19999.
                    port = 30000 + randbelow(24000)
                    if port in assigned:
                        continue
                    try:
                        with socket.socket() as probe:
                            probe.bind(("127.0.0.1", port))
                    except OSError:
                        continue
                    config[section]["port"] = port
                    assigned.add(port)
                    break
                else:
                    raise RuntimeError("No eligible loopback port in the reproduction range")
            destination.mkdir(parents=True, exist_ok=True)
            (destination / "config.jsonc").write_text(
                json.dumps(config, indent=2) + "\n", encoding="utf-8"
            )
        local.prepare(workdir, project)
        if kind == "dev":
            shutil.copy2(
                local.ROOT / "supabase/development_seed.sql",
                workdir / "supabase/seed.sql",
            )
        yield workdir, project
    finally:
        local.TEST_ID, local.TEST_DIR = original


def settings(workdir, project):
    state = local.status(workdir, project)
    api = urlsplit(state["API_URL"])
    if (
        api.scheme != "http"
        or api.hostname != "127.0.0.1"
        or api.port in {54321, 55321}
    ):
        raise RuntimeError(
            "The isolated Supabase API must bind to its own loopback origin"
        )
    return state


def start(workdir, project):
    local.require_local_docker()
    network = project + "_loopback"
    inspect = subprocess.run(
        ["docker", "network", "inspect", network], capture_output=True, check=False
    )
    if inspect.returncode:
        subprocess.run(
            [
                "docker",
                "network",
                "create",
                "--driver",
                "bridge",
                "--opt",
                f"{local.DOCKER_BIND}=127.0.0.1",
                "--label",
                f"yonsei-planner={project}",
                network,
            ],
            capture_output=True,
            check=True,
            timeout=30,
        )
        inspect = subprocess.run(
            ["docker", "network", "inspect", network],
            capture_output=True,
            check=True,
            timeout=30,
        )
    (row,) = json.loads(inspect.stdout)
    if (
        row["Options"].get(local.DOCKER_BIND) != "127.0.0.1"
        or row["Labels"].get("yonsei-planner") != project
    ):
        raise RuntimeError("Unexpected Docker network ownership or bind address")
    local.cli(
        workdir,
        project,
        "start",
        "--runtime",
        "docker",
        "--eager",
        "--network-id",
        network,
    )
    return settings(workdir, project)


def seed_academic(workdir, project):
    from apps.api.a13_adopted import bundle
    from scripts.adopt_a13 import render_sql

    with tempfile.NamedTemporaryFile(
        suffix=".sql", dir=workdir, delete=False
    ) as handle:
        handle.write(render_sql(bundle()).encode("utf-8"))
    from pathlib import Path

    temporary = Path(handle.name)
    try:
        local.cli(workdir, project, "db", "query", "--file", str(temporary))
    finally:
        temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=("test", "dev"))
    parser.add_argument(
        "action", choices=("start", "status", "migrate", "seed", "test-db")
    )
    args = parser.parse_args()
    with environment(args.kind) as (workdir, project):
        if args.action == "start":
            start(workdir, project)
        elif args.action == "migrate":
            settings(workdir, project)
            local.cli(workdir, project, "migration", "up")
        elif args.action == "seed":
            settings(workdir, project)
            seed_academic(workdir, project)
        elif args.action == "test-db":
            print(local.cli(workdir, project, "test", "db"))
        else:
            settings(workdir, project)
        print(f"{args.action}: {project}")


if __name__ == "__main__":
    main()
