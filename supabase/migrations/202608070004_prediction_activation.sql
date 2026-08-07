alter table public.operation_shadow_predictions
  add column base_risk numeric not null default 0.02
  check (base_risk between 0 and 1);

create table public.operation_model_activations (
  id uuid primary key,
  audit_id uuid not null references public.operation_model_backtests(id),
  route_id text not null,
  mode public.transit_mode not null,
  model_version text not null,
  risk_threshold numeric not null check (risk_threshold > 0 and risk_threshold < 1),
  policy jsonb not null,
  activation_metrics jsonb not null,
  state text not null check (state in ('active', 'rolled_back', 'retired')),
  reason_code text not null,
  activated_at timestamptz not null,
  deactivated_at timestamptz
);
create unique index one_active_model_per_route_mode
  on public.operation_model_activations(route_id, mode)
  where state = 'active';

create table public.operation_prediction_decisions (
  id bigint generated always as identity primary key,
  activation_id uuid not null references public.operation_model_activations(id),
  journey_key text not null,
  journey_point_id text not null,
  route_id text not null,
  mode public.transit_mode not null,
  scheduled_at timestamptz not null,
  probability_not_operated numeric not null check (probability_not_operated between 0 and 1),
  base_risk numeric not null check (base_risk between 0 and 1),
  uncertainty numeric not null check (uncertainty >= 0),
  model_signal boolean not null,
  warning_issued boolean not null,
  channel text not null check (channel in ('api', 'nearby', 'push')),
  reason_code text not null,
  model_version text not null,
  source_cutoff_at timestamptz not null,
  decided_at timestamptz not null,
  unique (activation_id, journey_key, channel, source_cutoff_at)
);
create index operation_prediction_decisions_review_idx
  on public.operation_prediction_decisions(activation_id, scheduled_at);

create table public.operation_activation_reviews (
  id uuid primary key,
  activation_id uuid not null references public.operation_model_activations(id),
  metrics jsonb not null,
  quality_gates jsonb not null,
  status text not null check (status in ('insufficient_data', 'healthy', 'rolled_back')),
  reason_code text not null,
  reviewed_at timestamptz not null
);
create index operation_activation_reviews_time_idx
  on public.operation_activation_reviews(activation_id, reviewed_at desc);

alter table public.operation_model_activations enable row level security;
alter table public.operation_prediction_decisions enable row level security;
alter table public.operation_activation_reviews enable row level security;

comment on table public.operation_model_activations is
  'Service-role-only route and mode activation ledger. An activation may publish only a separate higher-risk advisory.';
comment on table public.operation_prediction_decisions is
  'Auditable model signals and advisory publication decisions. No passenger coordinates or identifiers are stored.';
comment on table public.operation_activation_reviews is
  'Recurring post-activation quality reviews and automatic rollback evidence.';
