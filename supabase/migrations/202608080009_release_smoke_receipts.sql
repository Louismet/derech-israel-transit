create table public.release_smoke_receipts (
  id uuid primary key,
  smoke_version text not null,
  schema_contract_hash text not null
    check (schema_contract_hash ~ '^[0-9a-f]{64}$'),
  project_ref_hash text not null
    check (project_ref_hash ~ '^[0-9a-f]{64}$'),
  verified_at timestamptz not null,
  expires_at timestamptz not null check (expires_at > verified_at),
  created_at timestamptz not null default now()
);

create index release_smoke_receipts_expiry_idx
  on public.release_smoke_receipts(expires_at desc);

alter table public.release_smoke_receipts enable row level security;
revoke all on table public.release_smoke_receipts from anon, authenticated;

comment on table public.release_smoke_receipts is
  'Private non-personal proof that the backend service role can read the required export schema and write an auditable release receipt.';
