-- Ties every user to a Supabase login. Run it once in Supabase's SQL editor, after 001_start.sql.
-- When a login is deleted, by the API or in Supabase, everything of that user goes with it.

begin;

do $$
begin
  if not has_table_privilege('auth.sessions', 'select')
    or not has_table_privilege('auth.users', 'delete')
    or row_security_active('auth.sessions') or row_security_active('auth.users') then
    raise exception 'This database user may not check or delete logins. Nothing was changed.';
  end if;
end $$;

alter table public.users
  add constraint users_login foreign key (id) references auth.users (id) on delete cascade;

commit;
