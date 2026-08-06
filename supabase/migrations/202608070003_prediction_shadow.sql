alter table public.accountability_outcome_revisions
  add column direction_id smallint;

create table public.operation_model_backtests (
  id uuid primary key default gen_random_uuid(),
  model_name text not null,
  model_version text not null,
  feature_schema_version text not null,
  model_config jsonb not null,
  training_start timestamptz,
  training_end timestamptz,
  test_start timestamptz,
  test_end timestamptz,
  scheduled_count integer not null,
  labeled_count integer not null,
  metrics jsonb not null,
  quality_gates jsonb not null,
  folds jsonb not null,
  status text not null check (status in ('insufficient_data', 'rejected', 'shadow_candidate')),
  created_at timestamptz not null default now()
);
create index operation_model_backtests_created_idx
  on public.operation_model_backtests(created_at desc);

create table public.operation_shadow_predictions (
  id bigint generated always as identity primary key,
  journey_key text not null,
  scheduled_at timestamptz not null,
  route_id text not null,
  route_label text not null,
  operator_id text not null,
  operator_name text not null,
  mode public.transit_mode not null,
  direction_id smallint,
  probability_not_operated numeric not null check (probability_not_operated between 0 and 1),
  uncertainty numeric not null check (uncertainty >= 0),
  evidence_status text not null check (evidence_status in ('learning', 'eligible')),
  exact_evidence_count integer not null,
  route_evidence_count integer not null,
  features jsonb not null,
  model_version text not null,
  source_cutoff_at timestamptz not null,
  created_at timestamptz not null,
  unique (journey_key, model_version, source_cutoff_at)
);
create index operation_shadow_predictions_route_time_idx
  on public.operation_shadow_predictions(route_id, scheduled_at);

alter table public.operation_model_backtests enable row level security;
alter table public.operation_shadow_predictions enable row level security;

comment on table public.operation_model_backtests is
  'Time-split audit results for historical operation-risk models. Service-role access only; predictions never create cancellation outcomes.';
comment on table public.operation_shadow_predictions is
  'Non-public shadow predictions and feature snapshots. They cannot overwrite official or resolved journey status.';
