create table public.accountability_outcome_revisions (
  id bigint generated always as identity primary key,
  journey_key text not null,
  scheduled_at timestamptz not null,
  service_date date not null,
  route_id text not null,
  route_label text not null,
  operator_id text not null,
  operator_name text not null,
  mode public.transit_mode not null,
  outcome public.resolved_outcome not null,
  confidence numeric not null check (confidence between 0 and 1),
  actual_delay_seconds integer,
  reason_code text not null,
  evidence_summary jsonb not null,
  evidence_references jsonb not null,
  evidence_hash text not null,
  resolver_version text not null,
  resolved_at timestamptz not null,
  exported_at timestamptz not null default now(),
  unique (journey_key, evidence_hash, resolver_version)
);
create index accountability_revisions_route_time_idx
  on public.accountability_outcome_revisions(route_id, scheduled_at);
create index accountability_revisions_journey_idx
  on public.accountability_outcome_revisions(journey_key, resolved_at desc);

create table public.accountability_route_hourly (
  service_date date not null,
  route_id text not null,
  route_label text not null,
  operator_id text not null,
  operator_name text not null,
  mode public.transit_mode not null,
  hour smallint not null check (hour between 0 and 23),
  scheduled_count integer not null,
  resolved_count integer not null,
  unknown_count integer not null,
  conflicting_count integer not null,
  operated_count integer not null,
  official_cancelled_count integer not null,
  likely_not_operated_count integer not null,
  evidence_coverage_percent numeric not null,
  observed_operation_percent numeric,
  median_actual_delay_seconds integer,
  delay_sample_count integer not null,
  measurement_status text not null check (measurement_status in ('learning', 'eligible')),
  source_max_revision_id bigint not null,
  exported_at timestamptz not null default now(),
  primary key (service_date, route_id, hour)
);

create table public.accountability_issue_patterns (
  snapshot_date date not null,
  period_start timestamptz not null,
  period_end timestamptz not null,
  scope text not null check (scope in ('stop', 'area')),
  pattern_id text not null,
  report_type public.report_type not null,
  route_id text,
  route_label text,
  operator_id text,
  operator_name text,
  mode public.transit_mode,
  stop_id text,
  stop_name text,
  latitude double precision not null,
  longitude double precision not null,
  stop_count integer,
  route_count integer,
  report_count integer not null,
  affected_journeys integer not null,
  corroborated_incidents integer not null,
  independent_confirmations integer,
  peak_hour smallint check (peak_hour between 0 and 23),
  measurement_status text not null check (measurement_status in ('learning', 'eligible')),
  exported_at timestamptz not null default now(),
  primary key (snapshot_date, scope, pattern_id)
);
create index accountability_issue_patterns_lookup_idx
  on public.accountability_issue_patterns(snapshot_date desc, report_type, measurement_status);

alter table public.accountability_outcome_revisions enable row level security;
alter table public.accountability_route_hourly enable row level security;
alter table public.accountability_issue_patterns enable row level security;

comment on table public.accountability_outcome_revisions is
  'Immutable evidence revisions exported by the backend. Service-role access only.';
comment on table public.accountability_issue_patterns is
  'Privacy-safe aggregate snapshots. Contains public stop coordinates, never passenger coordinates or actor identifiers.';
