-- The tables behind shared reports. Paste all of it into Supabase's SQL editor and run it once.
-- Only the API talks to these tables. The website uses Supabase for logging in and nothing else.

begin;

create table public.users (
  id uuid primary key, -- The same id as in Supabase's auth.users.
  created_at timestamptz not null default now()
);

create table public.tokens (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references public.users on delete cascade,
  name text not null check (char_length(name) between 1 and 100),
  hash bytea not null unique check (octet_length(hash) = 32), -- SHA-256. The token itself is never stored.
  created_at timestamptz not null default now()
);

create table public.projects (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references public.users on delete cascade,
  name text not null check (char_length(name) between 1 and 200),
  created_at timestamptz not null default now(),
  unique (user_id, name)
);

create table public.reports (
  id uuid primary key default gen_random_uuid(),
  project_id uuid not null references public.projects on delete cascade,
  link text not null unique check (char_length(link) >= 32),
  visibility text not null default 'unlisted' check (visibility in ('unlisted', 'private')),
  verdict text not null check (verdict in ('pass', 'block', 'unsure')),
  tested timestamptz not null,
  created_at timestamptz not null default now(),
  data jsonb not null
);

create index on public.tokens (user_id);
create index on public.reports (project_id);

-- On, with no policy: Supabase's public roles see no row and can change none.
alter table public.users enable row level security;
alter table public.tokens enable row level security;
alter table public.projects enable row level security;
alter table public.reports enable row level security;

-- Supabase may give these roles rights on every new table. Take them away as well.
do $$
declare
  each text;
begin
  foreach each in array array['anon', 'authenticated', 'service_role'] loop
    if exists (select from pg_roles where rolname = each) then
      execute format(
        'revoke all on public.users, public.tokens, public.projects, public.reports from %I', each
      );
    end if;
  end loop;
end $$;

commit;
