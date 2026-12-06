-- A scoped reference validates revisions without evaluating a table's RLS inside its own policy.
alter table public.student_timetables
  add unique (id,profile_id,user_id),
  add foreign key (supersedes_id,profile_id,user_id)
    references public.student_timetables(id,profile_id,user_id) on delete set null (supersedes_id);

alter policy owner_timetable_create on public.student_timetables
  with check ((select auth.uid()) = user_id and exists (
    select 1 from public.student_profiles p where p.id = profile_id and p.user_id = (select auth.uid())
  ) and (source_roadmap_id is null or exists (
    select 1 from public.student_roadmaps r
    where r.id = source_roadmap_id and r.profile_id = student_timetables.profile_id and r.user_id = (select auth.uid())
  )));
