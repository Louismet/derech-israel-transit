alter table public.accountability_issue_patterns
  add column scheduled_stop_calls integer check (scheduled_stop_calls >= 0),
  add column scheduled_stop_calls_source text
    check (scheduled_stop_calls_source in ('current_gtfs_reconstruction')),
  add column participating_stop_calls integer check (participating_stop_calls >= 0),
  add column participation_coverage_percent numeric(5,1)
    check (participation_coverage_percent between 0 and 100),
  add column corroborated_incident_percent_of_participating_calls numeric(5,1)
    check (corroborated_incident_percent_of_participating_calls between 0 and 100),
  add column rate_measurement_status text
    check (rate_measurement_status in ('unavailable', 'learning', 'eligible'));

comment on column public.accountability_issue_patterns.scheduled_stop_calls is
  'Official GTFS calls for the exact route, stop and direction during the snapshot period.';

comment on column public.accountability_issue_patterns.scheduled_stop_calls_source is
  'Discloses that the historical denominator was reconstructed from the currently active official GTFS snapshot, not a versioned archive.';

comment on column public.accountability_issue_patterns.participating_stop_calls is
  'Distinct official journey-points with at least one eligible passenger report of any type.';

comment on column public.accountability_issue_patterns.participation_coverage_percent is
  'Participating stop calls divided by scheduled GTFS stop calls; not a service failure rate.';

comment on column public.accountability_issue_patterns.corroborated_incident_percent_of_participating_calls is
  'Corroborated incidents divided only by participating stop calls; published after the evidence gate and never as a whole-service failure rate.';

comment on column public.accountability_issue_patterns.rate_measurement_status is
  'Availability gate for the participation-scoped incident percentage.';
