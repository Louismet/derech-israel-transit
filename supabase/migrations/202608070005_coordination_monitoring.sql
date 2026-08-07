create table public.coordination_monitoring_snapshots (
  window_start timestamptz primary key,
  window_end timestamptz not null,
  hour_of_week smallint not null check (hour_of_week between 0 and 167),
  report_count integer not null check (report_count >= 0),
  confirmation_count integer not null check (confirmation_count >= 0),
  actor_count integer not null check (actor_count >= 0),
  journey_point_count integer not null check (journey_point_count >= 0),
  attested_actor_count integer not null check (attested_actor_count >= 0),
  agreeing_confirmation_count integer not null check (agreeing_confirmation_count >= 0),
  disagreeing_confirmation_count integer not null check (disagreeing_confirmation_count >= 0),
  top_journey_actor_count integer not null check (top_journey_actor_count >= 0),
  top_journey_point_id text,
  repeated_pair_journey_max integer not null check (repeated_pair_journey_max >= 0),
  reciprocal_pair_count integer not null check (reciprocal_pair_count >= 0),
  official_known_events integer not null check (official_known_events >= 0),
  official_incorrect_events integer not null check (official_incorrect_events >= 0),
  official_incorrect_share numeric check (
    official_incorrect_share is null or official_incorrect_share between 0 and 1
  ),
  apple_risk_actor_count integer not null check (apple_risk_actor_count >= 0),
  apple_risk_p90 integer check (apple_risk_p90 is null or apple_risk_p90 >= 0),
  apple_risk_maximum integer check (apple_risk_maximum is null or apple_risk_maximum >= 0),
  baseline_samples integer not null check (baseline_samples >= 0),
  signals jsonb not null check (jsonb_typeof(signals) = 'array'),
  status text not null check (status in ('learning', 'normal', 'observe', 'review')),
  monitor_version text not null,
  evaluated_at timestamptz not null,
  exported_at timestamptz not null default now()
);
create index coordination_monitoring_review_idx
  on public.coordination_monitoring_snapshots(status, window_start desc);

alter table public.coordination_monitoring_snapshots enable row level security;
revoke all on table public.coordination_monitoring_snapshots from anon, authenticated;

comment on table public.coordination_monitoring_snapshots is
  'Private aggregate review signals only. No actor IDs, group fingerprint, IP address, or passenger coordinates.';
