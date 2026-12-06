"""Seed a small synthetic catalogue only inside the FINAL 06.5 dev stack."""

import json
import re
import subprocess
from hashlib import sha256

from collectors.common.collection import render_snapshot_sql
from scripts import local_supabase as local
from scripts.final065_supabase import environment, settings

CODES = (
    "ECO1003",
    "ECO1101",
    "ECO1103",
    "ECO1104",
    "ECO2101",
    "ECO2103",
    "ECO3104",
    "ECO4104",
)
TERMS = ("2026-1", "2026-2", "2027-1", "2027-2")
DAYS = "월화수목금"


def records():
    result = []
    for term in TERMS:
        for i, code in enumerate(CODES):
            for section_number in (1, 2):
                code_number = f"{section_number:02}"
                normalized = {
                    "term": term,
                    "campus": "sinchon",
                    "course_code": code,
                    "section_code": code_number,
                    "lab_code": "00",
                    "name": f"합성 경제학 {code}",
                    "credits": "3",
                    "status": "cancelled"
                    if code == "ECO4104" and section_number == 2
                    else "open",
                    "category": "전공선택",
                    "target_years": [],
                    "uic": [],
                    "year_policy": None,
                    "meetings": [
                        {
                            "day": DAYS[(i + section_number - 1) % 5],
                            "periods": [i // 5 + section_number + 2],
                        }
                    ],
                    "rooms": [],
                    "language": "한국어",
                    "delivery": "",
                    "grading": "",
                    "registration_state": "unverified",
                }
                checksum = sha256(
                    json.dumps(normalized, sort_keys=True, ensure_ascii=False).encode()
                ).hexdigest()
                result.append(
                    {
                        "resource_key": f"live:yonsei:{term}|sinchon|{code}-{code_number}-00",
                        "content_sha256": checksum,
                        "payload": {
                            "source": "yonsei_public_catalogue",
                            "source_sha256": checksum,
                            "scope": {
                                "department": "ECON",
                                "term": term,
                                "campus": "sinchon",
                            },
                            "observed_at": "2026-12-05T00:00:00+00:00",
                            "synthetic_fixture": True,
                            "normalized": normalized,
                        },
                    }
                )
    return result


def seed(*, kind="dev", suffix=None):
    observations = records()
    setup = """
insert into public.campuses (university_id,code,name)
select id,'sinchon','합성 신촌' from public.universities where code='YONSEI'
on conflict do nothing;
insert into public.departments (university_id,code,name)
select id,'ECON','합성 경제학부' from public.universities where code='YONSEI'
on conflict do nothing;
insert into public.terms (university_id,year,semester_code,status)
select id,year,half,'planned' from public.universities
cross join (values(2026,'1'),(2026,'2'),(2027,'1'),(2027,'2')) h(year,half) where code='YONSEI'
on conflict do nothing;
insert into private.academic_knowledge
(id,evidence_key,source_code,source_kind,title,locator,fact,source_sha256,text_sha256,metadata,status,model,embedding)
values
 (repeat('d',64),'final065-synthetic-minor','A13','rules','경제학부 부전공 합성 검증','합성 fixture',
  '경제학부 부전공 전공 합계 21학점 이상',repeat('d',64),repeat('d',64),
  '{"major":"economics","route":"minor","first":2025,"last":2026,"rule_id":"major","synthetic":true}',
  'ADOPTED','e5-small-614241f6-v1',array_fill(1::real,array[384])::extensions.vector)
on conflict do nothing;
"""
    with environment(kind, suffix=suffix) as (workdir, project):
        settings(workdir, project)
        local.require_local_docker()
        statement = (
            setup
            + render_snapshot_sql(observations)
            + f"\nselect private.project_yonsei_catalogue({len(observations)},null,'[]'::jsonb);\n"
        )
        candidates = subprocess.check_output(
            [
                "docker",
                "ps",
                "--filter",
                f"name=supabase-{project}-database-",
                "--format",
                "{{.Names}}",
            ],
            text=True,
        ).splitlines()
        (name,) = [
            name
            for name in candidates
            if re.fullmatch(rf"supabase-{re.escape(project)}-database-[a-f0-9]+", name)
        ]
        subprocess.run(
            [
                "docker",
                "exec",
                "-i",
                name,
                "psql",
                "-U",
                "postgres",
                "-X",
                "-v",
                "ON_ERROR_STOP=1",
                "-q",
            ],
            input=statement.encode(),
            check=True,
            timeout=30,
        )
    return len(observations)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kind", choices=("dev", "test"), default="dev")
    parser.add_argument("--stack-suffix")
    args = parser.parse_args()
    print(f"synthetic catalogue sections: {seed(kind=args.kind, suffix=args.stack_suffix)}")
