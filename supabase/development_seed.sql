-- Reference rows for local academic imports. Course observations are loaded separately.
insert into public.universities (code, name, country, timezone)
values ('YONSEI', '연세대학교', 'KR', 'Asia/Seoul')
on conflict (code) do nothing;

insert into public.terms (university_id, year, semester_code, status)
select u.id, y, semester, 'planned'
from public.universities u
cross join generate_series(2023, 2026) y
cross join (values ('1'), ('2'), ('3'), ('4')) term(semester)
where u.code = 'YONSEI'
on conflict (university_id, year, semester_code) do nothing;
