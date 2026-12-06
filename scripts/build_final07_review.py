"""Create deterministic FINAL 07 ZIPs from committed code and reviewed synthetic evidence."""

import argparse
import io
import json
import re
import subprocess
from hashlib import sha256
from pathlib import Path, PurePosixPath
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from scripts.local_supabase import ROOT

SCOPES = ("DOCUMENTATION", "EVALUATION", "MARKDOWN", "PORTABLE", "PYTHON", "SOURCE", "REPRODUCIBLE", "UI_UX")
CODE_ROOTS = ("apps", "collectors", "scripts", "supabase", "tests")
METADATA = (".env.example", "AGENTS.md", "README.md", "pyproject.toml", "uv.lock")
TEXT_TYPES = {".css", ".csv", ".html", ".js", ".json", ".jsonc", ".jsonl", ".lock", ".md", ".mjs", ".py", ".ps1",
              ".sh", ".sql", ".svg", ".toml", ".ts", ".tsx", ".txt", ".xml", ".yaml", ".yml"}
SECRET = re.compile(rb"(?:sk-(?:proj-|svcacct-)?[A-Za-z0-9_-]{24,}|sb_secret_[A-Za-z0-9_-]{18,}|"
                    rb"eyJ[A-Za-z0-9_-]{16,}\.[A-Za-z0-9_-]{24,}\.[A-Za-z0-9_-]{18,})")
EMAIL = re.compile(rb"[A-Za-z0-9._%+-]{2,}@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
ACADEMIC_ID = re.compile(rb"(?<![A-Za-z0-9])20(?:1[5-9]|2[0-9])\d{6}(?!\d)")
SAFE_DOMAINS = {b"example.com", b"example.net", b"example.org", b"example.invalid"}
REPRODUCTION_GUIDE = "docs/FINAL_07_19_REPRODUCTION_RELEASE_READINESS.md"


def git(*arguments):
    return subprocess.check_output(["git", *arguments], cwd=ROOT, timeout=120)


def check_payload(path, data):
    item = PurePosixPath(path)
    if item.is_absolute() or ".." in item.parts or "\\" in path or "\x00" in path:
        raise ValueError(f"Unsupported archive path {path}")
    if item.suffix == ".png":
        if not data.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError(f"Invalid image {path}")
        return
    data.decode("utf-8")
    if (SECRET.search(data) or any(match.rsplit(b"@", 1)[-1].lower() not in SAFE_DOMAINS for match in EMAIL.findall(data))
            or item.suffix in {".csv", ".jsonl"} and ACADEMIC_ID.search(data)):
        raise ValueError(f"Potential credential or personal data in {path}")


def committed_files(commit):
    listing = io.BytesIO(git("archive", "--format=zip", commit))
    files, omitted = {}, {}
    with ZipFile(listing) as inventory:
        for name in inventory.namelist():
            path = PurePosixPath(name)
            if name.endswith("/") or not path.parts:
                continue
            if (path.parts[0] not in {*CODE_ROOTS, "docs"} and name not in METADATA
                    or path.suffix not in TEXT_TYPES and name not in METADATA):
                continue
            if any(part in {".git", "node_modules", ".venv", "source_data", "artifacts", "raw", "private"}
                   or part.startswith(".env") and name != ".env.example" for part in path.parts):
                continue
            data = inventory.read(name)
            try:
                check_payload(name, data)
            except (ValueError, UnicodeDecodeError):
                if path.parts[0] != "docs":
                    raise
                omitted[name] = "Excluded by the text and credential review"
            else:
                files[name] = data
    for path in METADATA:
        if path not in files:
            raise ValueError(f"A required portable file is missing: {path}")
    return files, omitted


def evidence_files(directory, reviewed_index):
    index = json.loads(reviewed_index.read_bytes())
    files, images = {}, {}
    for row in index["shareable"]:
        source = (directory / row["path"]).resolve()
        if not source.is_relative_to(directory.resolve()) or source.suffix not in {".json", ".jsonl", ".md", ".xml", ".png"}:
            raise ValueError("Evidence must be a reviewed local synthetic artifact")
        if row.get("synthetic_verified") is not True:
            raise ValueError("Evidence is missing its synthetic source verification")
        data = source.read_bytes()
        path = "evaluation/" + source.relative_to(directory.resolve()).as_posix()
        if sha256(data).hexdigest() != row["sha256"]:
            raise ValueError(f"Evidence changed after review: {path}")
        check_payload(path, data)
        if source.suffix == ".png":
            if row.get("visually_reviewed") is not True:
                raise ValueError(f"Screenshot review missing: {path}")
            images[path] = data
        else:
            files[path] = data
    if not files or not images:
        raise ValueError("The final review requires both evidence and reviewed screenshots")
    return files, images


def archive(path, scope, files, commit, tree, omitted):
    manifest = {"scope": scope, "product_commit": commit, "app_tree": tree, "files": [
        {"path": name, "original_path": name.removeprefix("evaluation/") if name.startswith("evaluation/") else name,
         "size": len(data), "sha256": sha256(data).hexdigest()}
        for name, data in sorted(files.items())], "omitted": omitted}
    index = (f"# FINAL 07 {scope}\n\nProduct `{commit}`\n\nApplication tree `{tree}`\n\n"
             "The manifest lists the original paths and byte-level SHA-256 values. "
             "Read `docs/FINAL_07_19_REPRODUCTION_RELEASE_READINESS.md` for the execution contract.\n")
    payload = files | {"MANIFEST.json": (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode(),
                       "REVIEW_INDEX.md": index.encode()}
    with ZipFile(path, "x", compression=ZIP_DEFLATED, compresslevel=6) as package:
        for name, data in sorted(payload.items()):
            entry = ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            entry.compress_type = ZIP_DEFLATED
            package.writestr(entry, data)
    with ZipFile(path) as package:
        assert not package.testzip() and set(package.namelist()) == set(payload)
        for name, data in payload.items():
            assert sha256(package.read(name)).digest() == sha256(data).digest(), name
    return {"file": path.name, "bytes": path.stat().st_size, "files": len(payload), "sha256": sha256(path.read_bytes()).hexdigest()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("product_commit")
    parser.add_argument("evidence_root", type=Path)
    parser.add_argument("reviewed_index", type=Path)
    parser.add_argument("output_directory", type=Path)
    args = parser.parse_args()
    commit = git("rev-parse", "--verify", args.product_commit + "^{commit}").decode().strip()
    tree = git("rev-parse", commit + ":apps").decode().strip()
    tracked, omitted = committed_files(commit)
    evidence, screenshots = evidence_files(args.evidence_root, args.reviewed_index)
    docs = {name: data for name, data in tracked.items() if name.startswith("docs/") or name in {"AGENTS.md", "README.md"}}
    sources = {name: data for name, data in tracked.items() if not name.startswith("docs/")}
    evaluation = {name: data for name, data in docs.items() if name.startswith("docs/evaluation/")} | evidence
    guide = {REPRODUCTION_GUIDE: tracked[REPRODUCTION_GUIDE]}
    reproduction = tracked | evidence
    selection = {"DOCUMENTATION": docs, "EVALUATION": evaluation, "MARKDOWN": {n: d for n, d in docs.items() if n.endswith(".md")},
                 "PORTABLE": tracked, "PYTHON": {n: d for n, d in sources.items() if n.endswith(".py") or n in {"uv.lock", "pyproject.toml"}},
                 "SOURCE": sources, "REPRODUCIBLE": reproduction, "UI_UX": screenshots | {
                     n: d for n, d in docs.items() if "FINAL_07_03_" in n or "FINAL_07_15_" in n}}
    args.output_directory.mkdir(parents=True, exist_ok=True)
    if any((args.output_directory / f"REVIEW_FINAL_07_{scope}.zip").exists() for scope in SCOPES):
        raise SystemExit("Use a fresh output directory to preserve existing review packages")
    results = [archive(args.output_directory / f"REVIEW_FINAL_07_{scope}.zip", scope, selection[scope] | guide, commit, tree, omitted)
               for scope in SCOPES]
    with (args.output_directory / "review-packages.json").open("x", encoding="utf-8") as stream:
        json.dump({"product_commit": commit, "app_tree": tree, "archives": results}, stream, indent=2)
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
