alter table public.accountability_issue_patterns
  add column direction_id smallint check (direction_id in (0, 1)),
  add column direction_label text;

create index accountability_issue_patterns_direction_idx
  on public.accountability_issue_patterns(
    snapshot_date desc,
    route_id,
    direction_id,
    report_type,
    measurement_status
  );

comment on column public.accountability_issue_patterns.direction_id is
  'Official GTFS direction_id for stop-scoped patterns; null for area aggregates or legacy evidence.';

comment on column public.accountability_issue_patterns.direction_label is
  'Public GTFS headsign captured with the journey context; never passenger-provided location data.';
