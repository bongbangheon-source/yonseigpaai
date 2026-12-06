-- The existing private bucket, size limit, MIME allowlist and owner RLS still apply.
-- Staging writes are create-only. Owners can still read and delete their objects.
create policy student_import_staging_immutable on storage.objects
  as restrictive for update to authenticated
  using (
    bucket_id <> 'student-imports' or (storage.foldername(name))[2] is distinct from 'staging'
  )
  with check (
    bucket_id <> 'student-imports' or (storage.foldername(name))[2] is distinct from 'staging'
  );
