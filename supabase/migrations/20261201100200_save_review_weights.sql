create function public.save_student_review_weights(target_profile uuid, rating_weight numeric,
  grade_weight numeric, teamwork_weight numeric, assignment_weight numeric)
returns jsonb language sql security invoker set search_path = '' as $$
  insert into public.student_review_preferences (profile_id,rating,grade,teamwork,assignment)
  values (target_profile,rating_weight,grade_weight,teamwork_weight,assignment_weight)
  on conflict (profile_id) do update set rating=excluded.rating,grade=excluded.grade,
    teamwork=excluded.teamwork,assignment=excluded.assignment
  returning pg_catalog.jsonb_build_object('rating',rating,'grade',grade,'teamwork',teamwork,'assignment',assignment)
$$;
revoke all on function public.save_student_review_weights(uuid,numeric,numeric,numeric,numeric)
  from public,anon,authenticated,service_role;
grant execute on function public.save_student_review_weights(uuid,numeric,numeric,numeric,numeric) to authenticated;
