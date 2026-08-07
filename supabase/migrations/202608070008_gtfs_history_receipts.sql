alter table public.accountability_issue_patterns
  drop constraint if exists accountability_issue_patterns_scheduled_stop_calls_source_check;

alter table public.accountability_issue_patterns
  add constraint accountability_issue_patterns_scheduled_stop_calls_source_check
    check (scheduled_stop_calls_source in (
      'current_gtfs_reconstruction',
      'versioned_gtfs_archive'
    )),
  add column schedule_history_covered_days integer
    check (schedule_history_covered_days >= 0),
  add column schedule_history_total_days integer
    check (schedule_history_total_days between 0 and 90),
  add column schedule_history_coverage_percent numeric(5,1)
    check (schedule_history_coverage_percent between 0 and 100),
  add column schedule_history_version_count integer
    check (schedule_history_version_count >= 0);

comment on column public.accountability_issue_patterns.schedule_history_covered_days is
  'Completed Israel service days materialized from the official GTFS version observed on each date.';

comment on column public.accountability_issue_patterns.schedule_history_total_days is
  'Completed Israel service days requested by the issue-pattern snapshot.';

comment on column public.accountability_issue_patterns.schedule_history_coverage_percent is
  'Historical GTFS materialization coverage; 100 percent is required before publishing an incident share.';

comment on column public.accountability_issue_patterns.schedule_history_version_count is
  'Distinct official GTFS hashes used by the materialized daily denominator.';
