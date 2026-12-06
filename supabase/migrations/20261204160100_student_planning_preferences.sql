-- Extend owned profiles without requiring a matching official offering for a future goal.
alter table public.student_profiles
  add column admission_semester smallint check (admission_semester in (1, 2)),
  add column target_term text check (target_term ~ '^20[0-9]{2}-[12]$'
    and target_term >= (admission_year::text || '-' || coalesce(admission_semester, 1)::text)),
  add column preferred_credits numeric(4,2) check (preferred_credits between 0 and 30),
  add column preferred_campus text check (preferred_campus in ('sinchon', 'international')),
  add column default_free_days smallint[] not null default '{}' check (
    cardinality(default_free_days) <= 7 and array_position(default_free_days, null) is null
    and default_free_days <@ array[0,1,2,3,4,5,6]::smallint[]),
  add column default_preferred_free_days smallint[] not null default '{}' check (
    cardinality(default_preferred_free_days) <= 7 and array_position(default_preferred_free_days, null) is null
    and default_preferred_free_days <@ array[0,1,2,3,4,5,6]::smallint[]),
  add column default_avoid_morning boolean not null default false,
  add constraint distinct_planning_days check (not (default_free_days && default_preferred_free_days));

update public.student_profiles as profile
set target_term = term.year::text || '-' || term.semester_code
from public.terms as term
where term.id = profile.target_graduation_term_id and term.university_id = profile.university_id
  and term.year between greatest(profile.admission_year, 2000) and 2099 and term.semester_code in ('1','2');
