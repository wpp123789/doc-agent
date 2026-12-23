-- Document storage for RAG. Run once in the Supabase SQL editor.

-- pgvector: adds the "vector" type and similarity operators.
create extension if not exists vector with schema extensions;

create table if not exists public.document_chunks (
  id         bigint generated always as identity primary key,
  content    text not null,
  metadata   jsonb not null default '{}',  -- {"source", "page", "chunk_index"}
  embedding  extensions.vector(768) not null,
  created_at timestamptz not null default now()
);

-- Fast approximate nearest-neighbour search using cosine distance.
create index if not exists document_chunks_embedding_idx
  on public.document_chunks
  using hnsw (embedding extensions.vector_cosine_ops);

-- Return the chunks most similar to the query.
-- "<=>" is cosine distance, so similarity = 1 - distance.
create or replace function public.match_document_chunks(
  query_embedding extensions.vector(768),
  match_count int default 4
)
returns table (id bigint, content text, metadata jsonb, similarity float)
language sql stable
set search_path = public, extensions
as $$
  select c.id, c.content, c.metadata,
         1 - (c.embedding <=> query_embedding) as similarity
  from document_chunks c
  order by c.embedding <=> query_embedding
  limit match_count;
$$;

-- Backend only: RLS with no policies blocks the public (anon) key,
-- while the service role bypasses RLS.
alter table public.document_chunks enable row level security;
revoke execute on function public.match_document_chunks from public, anon, authenticated;
grant select, insert, delete on public.document_chunks to service_role;
grant execute on function public.match_document_chunks to service_role;
