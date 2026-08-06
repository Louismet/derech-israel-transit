create extension if not exists postgis;
create extension if not exists pgcrypto;

create type public.transit_mode as enum ('bus', 'rail', 'light_rail');
create type public.evidence_status as enum (
  'live', 'confirmed', 'scheduled_only', 'higher_risk',
  'likely_not_arriving', 'data_unavailable', 'learning'
);
create type public.feed_health as enum (
  'healthy', 'delayed', 'outage', 'unsupported', 'unconfigured'
);
create type public.report_type as enum (
  'arrived', 'did_not_arrive', 'passed_without_stopping', 'completely_full',
  'wrong_prediction', 'wrong_stop_or_platform', 'route_changed', 'accessibility_problem'
);
create type public.resolved_outcome as enum (
  'operated', 'official_cancelled', 'likely_not_operated',
  'insufficient_evidence', 'conflicting'
);

create table public.feed_versions (
  id uuid primary key default gen_random_uuid(),
  source text not null,
  content_sha256 text not null,
  effective_from timestamptz not null,
  imported_at timestamptz not null default now(),
  record_counts jsonb not null default '{}'::jsonb,
  unique (source, content_sha256)
);

create table public.source_capabilities (
  source_id text primary key,
  label text not null,
  mode public.transit_mode not null,
  health public.feed_health not null default 'unsupported',
  schedules boolean not null default false,
  positions boolean not null default false,
  trip_updates boolean not null default false,
  cancellations boolean not null default false,
  platforms boolean not null default false,
  accessibility boolean not null default false,
  last_observed_at timestamptz,
  health_checked_at timestamptz not null default now(),
  note text
);

create table public.operators (
  id text primary key,
  name text not null,
  timezone text not null default 'Asia/Jerusalem',
  source_feed_version uuid references public.feed_versions(id)
);

create table public.routes (
  id text primary key,
  operator_id text not null references public.operators(id),
  short_name text not null,
  long_name text,
  mode public.transit_mode not null,
  color text,
  text_color text,
  source_feed_version uuid references public.feed_versions(id)
);

create table public.stops (
  id text primary key,
  code text,
  name text not null,
  parent_station_id text references public.stops(id),
  location geography(point, 4326) not null,
  wheelchair_boarding smallint,
  platform_code text,
  source_feed_version uuid references public.feed_versions(id)
);
create index stops_location_gix on public.stops using gist(location);

create table public.journey_instances (
  id uuid primary key default gen_random_uuid(),
  route_id text not null references public.routes(id),
  gtfs_trip_id text not null,
  service_date date not null,
  direction_id smallint,
  scheduled_start timestamptz not null,
  scheduled_end timestamptz,
  headsign text,
  source_feed_version uuid not null references public.feed_versions(id),
  unique (gtfs_trip_id, service_date, source_feed_version)
);
create index journey_instances_route_date_idx on public.journey_instances(route_id, service_date);

create table public.journey_point_instances (
  id uuid primary key default gen_random_uuid(),
  journey_instance_id uuid not null references public.journey_instances(id) on delete cascade,
  stop_id text not null references public.stops(id),
  stop_sequence integer not null,
  scheduled_arrival timestamptz,
  scheduled_departure timestamptz,
  pickup_type smallint,
  drop_off_type smallint,
  unique (journey_instance_id, stop_sequence)
);
create index journey_points_stop_time_idx on public.journey_point_instances(stop_id, scheduled_arrival);

create table public.official_observations (
  id bigint generated always as identity primary key,
  journey_instance_id uuid references public.journey_instances(id),
  journey_point_instance_id uuid references public.journey_point_instances(id),
  source_id text not null references public.source_capabilities(source_id),
  source_vehicle_ref text,
  source_recorded_at timestamptz not null,
  received_at timestamptz not null default now(),
  expected_arrival timestamptz,
  expected_departure timestamptz,
  vehicle_location geography(point, 4326),
  bearing real,
  velocity_mps real,
  cancellation boolean,
  platform text,
  payload_hash text not null,
  unique (source_id, payload_hash)
);
create index observations_journey_time_idx on public.official_observations(journey_instance_id, source_recorded_at desc);
create index observations_point_time_idx on public.official_observations(journey_point_instance_id, source_recorded_at desc);

create table public.contributor_profiles (
  user_id uuid primary key references auth.users(id) on delete cascade,
  resolved_reports integer not null default 0,
  confirmed_reports integer not null default 0,
  reliability_alpha numeric not null default 2,
  reliability_beta numeric not null default 2,
  updated_at timestamptz not null default now()
);

create table public.passenger_reports (
  id uuid primary key default gen_random_uuid(),
  journey_point_instance_id uuid not null references public.journey_point_instances(id),
  reporter_id uuid not null references auth.users(id),
  type public.report_type not null,
  occurred_at timestamptz not null,
  received_at timestamptz not null default now(),
  horizontal_accuracy_meters real not null check (horizontal_accuracy_meters > 0),
  proximity_bucket text not null check (proximity_bucket in ('0-50', '51-100', '101-250')),
  eligibility_strength text not null check (eligibility_strength in ('weak', 'eligible', 'strong')),
  expires_at timestamptz not null,
  device_attested boolean not null default false,
  superseded_at timestamptz,
  unique (journey_point_instance_id, reporter_id, type)
);
create index reports_point_time_idx on public.passenger_reports(journey_point_instance_id, occurred_at desc);

create table public.report_confirmations (
  id uuid primary key default gen_random_uuid(),
  report_id uuid not null references public.passenger_reports(id) on delete cascade,
  confirmer_id uuid not null references auth.users(id),
  agrees boolean not null,
  confirmed_at timestamptz not null default now(),
  proximity_bucket text not null check (proximity_bucket in ('0-50', '51-100', '101-250')),
  unique (report_id, confirmer_id)
);

create table public.status_events (
  id bigint generated always as identity primary key,
  journey_point_instance_id uuid not null references public.journey_point_instances(id),
  status public.evidence_status not null,
  reason_code text not null,
  evidence_summary jsonb not null,
  valid_from timestamptz not null default now(),
  valid_until timestamptz,
  created_by_model_version uuid
);
create index status_events_current_idx on public.status_events(journey_point_instance_id, valid_from desc);

create table public.journey_outcomes (
  journey_instance_id uuid primary key references public.journey_instances(id) on delete cascade,
  outcome public.resolved_outcome not null,
  confidence numeric not null check (confidence between 0 and 1),
  resolved_at timestamptz not null default now(),
  resolver_version text not null,
  evidence_summary jsonb not null
);

create table public.model_versions (
  id uuid primary key default gen_random_uuid(),
  model_name text not null,
  semantic_version text not null,
  target text not null,
  trained_from date,
  trained_through date,
  artifact_uri text,
  feature_schema jsonb not null,
  metrics jsonb not null,
  status text not null check (status in ('candidate', 'shadow', 'active', 'retired', 'rejected')),
  created_at timestamptz not null default now(),
  unique (model_name, semantic_version)
);

alter table public.status_events
  add constraint status_events_model_fk
  foreign key (created_by_model_version) references public.model_versions(id);

create table public.feature_snapshots (
  id bigint generated always as identity primary key,
  journey_instance_id uuid not null references public.journey_instances(id),
  target_time timestamptz not null,
  feature_schema_version text not null,
  features jsonb not null,
  source_cutoff_at timestamptz not null,
  unique (journey_instance_id, target_time, feature_schema_version)
);

create table public.predictions (
  id bigint generated always as identity primary key,
  journey_instance_id uuid not null references public.journey_instances(id),
  journey_point_instance_id uuid references public.journey_point_instances(id),
  model_version_id uuid not null references public.model_versions(id),
  feature_snapshot_id bigint not null references public.feature_snapshots(id),
  target text not null,
  probability numeric check (probability between 0 and 1),
  p50 timestamptz,
  p80_low timestamptz,
  p80_high timestamptz,
  p95_low timestamptz,
  p95_high timestamptz,
  prediction_status text not null check (prediction_status in ('shadow', 'eligible', 'abstained', 'published')),
  created_at timestamptz not null default now()
);
create index predictions_journey_created_idx on public.predictions(journey_instance_id, created_at desc);

create table public.reliability_daily (
  service_date date not null,
  route_id text not null references public.routes(id),
  hour smallint not null check (hour between 0 and 23),
  scheduled_count integer not null,
  resolved_count integer not null,
  observed_count integer not null,
  likely_not_operated_count integer not null,
  median_delay_seconds integer,
  p90_delay_seconds integer,
  full_report_count integer not null default 0,
  skipped_stop_report_count integer not null default 0,
  primary key (service_date, route_id, hour)
);

create table public.user_favorites (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  kind text not null check (kind in ('place', 'stop', 'station', 'route', 'journey')),
  target_id text not null,
  label text not null,
  created_at timestamptz not null default now(),
  unique (user_id, kind, target_id)
);

alter table public.feed_versions enable row level security;
alter table public.source_capabilities enable row level security;
alter table public.operators enable row level security;
alter table public.routes enable row level security;
alter table public.stops enable row level security;
alter table public.journey_instances enable row level security;
alter table public.journey_point_instances enable row level security;
alter table public.official_observations enable row level security;
alter table public.contributor_profiles enable row level security;
alter table public.passenger_reports enable row level security;
alter table public.report_confirmations enable row level security;
alter table public.status_events enable row level security;
alter table public.journey_outcomes enable row level security;
alter table public.model_versions enable row level security;
alter table public.feature_snapshots enable row level security;
alter table public.predictions enable row level security;
alter table public.reliability_daily enable row level security;
alter table public.user_favorites enable row level security;

create policy "public source capabilities" on public.source_capabilities for select using (true);
create policy "public operators" on public.operators for select using (true);
create policy "public routes" on public.routes for select using (true);
create policy "public stops" on public.stops for select using (true);
create policy "users read own contributor profile" on public.contributor_profiles
  for select using (auth.uid() = user_id);
create policy "users manage own favorites" on public.user_favorites
  for all using (auth.uid() = user_id) with check (auth.uid() = user_id);

comment on table public.passenger_reports is
  'Intentionally excludes exact latitude/longitude. Proximity is validated before insert.';
