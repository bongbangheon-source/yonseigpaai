"""Reconcile local protected inputs and release only verification states."""

import json
import sys
from hashlib import file_digest
from pathlib import Path

from openpyxl import load_workbook

from apps.api.a13_adopted import bundle
from scripts.adopt_a13 import run as inspect_a13
from scripts.phase00_inventory import source_root
from scripts.verify_official_inputs import unique_source, verify_academics
from scripts.verify_remediation16_academics import run as independent_gpa


def recheck():
    root = source_root(None, Path(".env"))
    a13 = unique_source(root, "A13")
    normalized = inspect_a13(a13)
    with a13.open("rb") as stream:
        source_hash = file_digest(stream, "sha256").hexdigest()
    protected = verify_academics(root, 2025)
    independent = independent_gpa()
    workbook = load_workbook(a13, read_only=True, data_only=True, keep_links=False)
    try:
        versions = [
            {"sheet": index, "nonempty_rows": sum(any(cell is not None for cell in row)
                                                  for row in sheet.iter_rows(values_only=True)),
             "fingerprint": version["fingerprint"]}
            for index, (sheet, version) in enumerate(zip(workbook.worksheets, normalized["versions"], strict=True), 1)
        ]
    finally:
        workbook.close()
    output = {
        "a13": {"sha256": source_hash, "runtime_matches_regeneration": bundle() == normalized,
                "matches_archived_publication": independent["a13_official_hash_match"], "sheets": versions,
                "revision_families": normalized["families"], "packs": [
                    {key: value for key, value in pack.items() if key not in {"rules", "root"}}
                    | {"numeric_rules": [
                        {"id": rule["id"], "target": rule.get("target"), "source": rule["source"]}
                        for rule in pack["rules"] if rule.get("target") is not None
                    ]}
                    for pack in normalized["packs"]
                ]},
        "b01": {"comparison": protected["completion_comparison"], "print_relation": protected["generation_relation"],
                "cutoff_confirmed": protected["independent_cutoff_verified"], "items": protected["completion_areas"]},
        "b02": {"record_count": protected["history_rows"], "terms": protected["reported_terms"],
                "current_by_term": protected["history_comparison"], "current_cumulative": protected["history_cumulative_comparison"],
                "independent_by_term": independent["b02_independent_matches"],
                "independent_cumulative": independent["b02_independent_cumulative"],
                "gpa_input_rows": independent["b02_parsed_status_counts"]},
        "inventory_hash_matches": independent["inventory_hash_matches"],
    }
    assert output["a13"]["runtime_matches_regeneration"]
    assert output["a13"]["matches_archived_publication"]
    return output


if __name__ == "__main__":
    rendered = json.dumps(recheck(), ensure_ascii=True, indent=2) + "\n"
    if len(sys.argv) == 2:
        Path(sys.argv[1]).write_text(rendered, encoding="utf-8")
    else:
        print(rendered, end="")
