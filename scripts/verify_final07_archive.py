"""Verify an extracted FINAL 07 package against its embedded manifest."""

import argparse
import json
from hashlib import sha256
from pathlib import Path, PurePosixPath

PACKAGE_METADATA = {"MANIFEST.json", "REVIEW_INDEX.md"}


def verify(root):
    root = root.resolve(strict=True)
    manifest = json.loads((root / "MANIFEST.json").read_text(encoding="utf-8"))
    paths = set()
    for file in manifest["files"]:
        name = file["path"]
        archive_path = PurePosixPath(name)
        if (archive_path.is_absolute() or ".." in archive_path.parts or "\\" in name
                or name in paths or name in PACKAGE_METADATA):
            raise ValueError(f"Invalid or duplicate manifest entry: {name}")
        path = root.joinpath(*archive_path.parts)
        if not path.resolve(strict=True).is_relative_to(root):
            raise ValueError(f"Manifest entry escapes the package: {name}")
        data = path.read_bytes()
        if len(data) != file["size"] or sha256(data).hexdigest() != file["sha256"]:
            raise ValueError(f"Manifest mismatch: {name}")
        if archive_path.suffix in {".json", ".jsonl", ".md"}:
            data.decode("utf-8")
        paths.add(name)
    actual = {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}
    if actual != paths | PACKAGE_METADATA:
        raise ValueError("Unlisted or missing files in the extracted package")
    return {"scope": manifest["scope"], "product_commit": manifest["product_commit"],
            "app_tree": manifest["app_tree"], "files_verified": len(paths) + len(PACKAGE_METADATA)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    print(json.dumps(verify(args.directory)))


if __name__ == "__main__":
    main()
