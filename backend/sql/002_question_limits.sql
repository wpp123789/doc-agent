-- Daily question limits for the public demo. Run once in the Supabase SQL editor.

create table if not exists public.question_counts (
  day        date not null,              -- in UTC
  visitor    text not null,              -- salted hash of the IP address, or 'all' for everyone
  questions  int  not null default 0,
  primary key (day, visitor)
);

-- Count one question, unless a limit is reached: returns 'ok', 'visitor_limit' or 'total_limit'.
create or replace function public.count_question(
  p_visitor text,
  p_limit_total int,
  p_limit_per_visitor int
)
returns text
language plpgsql
set search_path = ''
as $$
declare
  v_today   date := (now() at time zone 'utc')::date;
  v_total   int;
  v_visitor int;
begin
  -- Lock today's 'all' row until the end, so that questions are counted one after another.
  insert into public.question_counts (day, visitor) values (v_today, 'all')
    on conflict do nothing;
  select questions into v_total from public.question_counts
    where day = v_today and visitor = 'all' for update;
  select questions into v_visitor from public.question_counts
    where day = v_today and visitor = p_visitor;

  if coalesce(v_visitor, 0) >= p_limit_per_visitor then
    return 'visitor_limit';
  end if;
  if v_total >= p_limit_total then
    return 'total_limit';
  end if;

  update public.question_counts set questions = questions + 1
    where day = v_today and visitor = 'all';
  insert into public.question_counts as c (day, visitor, questions) values (v_today, p_visitor, 1)
    on conflict (day, visitor) do update set questions = c.questions + 1;

  -- Old hashes aren't needed anymore.
  delete from public.question_counts where day < v_today - 7;
  return 'ok';
end;
$$;

-- Backend only, like in 001_documents.sql.
alter table public.question_counts enable row level security;
revoke all on public.question_counts from anon, authenticated;
revoke execute on function public.count_question from public, anon, authenticated;
grant select, insert, update, delete on public.question_counts to service_role;
grant execute on function public.count_question to service_role;
