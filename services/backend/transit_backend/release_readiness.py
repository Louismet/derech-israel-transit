import argparse
import json
import os
import re
import sys
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from cryptography.fernet import Fernet

from .config import Settings
from .feed_sync import (
    CURRENT_ARCHIVE,
    TRIP_ID_ARCHIVE,
    TRIP_ID_METADATA_FILE,
    read_trip_id_metadata,
)
from .gtfs_normalize import OTP_ARCHIVE, REPORT_FILE
from .release_contracts import (
    GOOGLE_KEY_API_TARGETS,
    GOOGLE_KEY_APPLICATION_ID,
    GOOGLE_KEY_RESTRICTION_KINDS,
    GOOGLE_KEY_SMOKE_VERSION,
    OFFICIAL_DATA_ENVIRONMENT,
    OTP_ROUTE_PROBE_RESULTS,
    PRODUCTION_SMOKE_VERSION,
)
from .schedule_index import INDEX_FILE, INDEX_METADATA_FILE, read_schedule_index_metadata
from .supabase_contract import (
    SUPABASE_SMOKE_VERSION,
    SUPABASE_TABLE_CONTRACT,
    supabase_project_ref_hash,
    supabase_schema_contract_hash,
)

CheckStatus = Literal["pass", "fail", "manual"]

MOBILE_VARIABLES = frozenset(
    {
        "APP_ATTEST_ENVIRONMENT",
        "EAS_BUILD_PROJECT_ID",
        "EXPO_PUBLIC_API_URL",
        "EXPO_PUBLIC_APP_ATTEST_ENABLED",
        "EXPO_PUBLIC_EAS_PROJECT_ID",
        "EXPO_PUBLIC_GOOGLE_CLOUD_PROJECT_NUMBER",
        "GOOGLE_MAPS_ANDROID_API_KEY",
        "GOOGLE_MAPS_IOS_API_KEY",
    }
)
BACKEND_PATH_FIELDS = (
    "gtfs_data_dir",
    "osm_data_dir",
    "siri_audit_path",
    "service_alerts_store_path",
    "report_store_path",
    "device_integrity_store_path",
    "google_application_credentials",
    "apple_app_attest_root_certificate_path",
    "apple_app_attest_receipt_root_certificate_path",
    "apple_app_attest_private_key_path",
    "coordination_monitoring_path",
    "outcome_store_path",
    "prediction_audit_path",
    "alert_store_path",
    "google_place_search_cache_path",
)
EVIDENCE_GATES = {
    "siri_authorized_live": (
        "חיבור SIRI המורשה נבדק מול נתוני אמת",
        "צרפו מזהה לריצת smoke test מהשרת בעל ה-IP הקבוע.",
        7,
    ),
    "service_alerts_authorized_feed": (
        "חבילת התראות השירות הרשמית נבדקה מול נתוני אמת",
        "צרפו קבלה מריצת smoke שאימתה חבילת FULL_DATASET טרייה ממשרד התחבורה.",
        7,
    ),
    "supabase_migrations_applied": (
        "המיגרציות והייצוא ל-Supabase אומתו",
        "צרפו מזהה לפריסה ולריצת ייצוא שקראה בחזרה את הרשומות.",
        30,
    ),
    "otp_national_graph": (
        "גרף OTP הארצי נבנה ונבדק",
        "צרפו מזהה לבנייה ולמסלולי בדיקה באוטובוס, רכבת ורכבת קלה.",
        30,
    ),
    "google_key_restrictions": (
        "שלושת מפתחות Google מוגבלים כראוי",
        "הריצו קבלת smoke שקוראת מ-Google Cloud את הגבלות IP, Android ו-iOS בפועל.",
        30,
    ),
    "android_device_qa": (
        "בדיקת Android ממסלול Play הושלמה",
        "בדקו מפה, ניווט, התראות, Play Integrity, RTL וטקסט מוגדל.",
        30,
    ),
    "ios_device_qa": (
        "בדיקת iPhone דרך TestFlight הושלמה",
        "בדקו מפה, ניווט, התראות, App Attest, RTL וטקסט מוגדל.",
        30,
    ),
    "privacy_legal_review": (
        "סקירת פרטיות ומשפט הושלמה",
        "צרפו מזהה לאישור מדיניות המיקום, הדיווחים, השמירה והמחיקה.",
        365,
    ),
}
PRODUCTION_SMOKE_GATE_CODES = frozenset(
    {"siri_authorized_live", "service_alerts_authorized_feed", "otp_national_graph"}
)


@dataclass(frozen=True)
class ReadinessCheck:
    code: str
    status: CheckStatus
    title: str
    action: str


@dataclass(frozen=True)
class ReleaseReadiness:
    profile: str
    generated_at: datetime
    checks: tuple[ReadinessCheck, ...]

    @property
    def configuration_ready(self) -> bool:
        return not any(check.status == "fail" for check in self.checks)

    @property
    def deployment_ready(self) -> bool:
        return all(check.status == "pass" for check in self.checks)

    def to_payload(self) -> dict[str, object]:
        return {
            "schemaVersion": 1,
            "profile": self.profile,
            "generatedAt": self.generated_at.isoformat(),
            "configurationReady": self.configuration_ready,
            "deploymentReady": self.deployment_ready,
            "summary": {
                status: sum(check.status == status for check in self.checks)
                for status in ("pass", "fail", "manual")
            },
            "checks": [asdict(check) for check in self.checks],
        }


def evaluate_beta_readiness(
    settings: Settings,
    *,
    mobile_environment: Mapping[str, str] | None = None,
    evidence_path: str | Path | None = None,
    now: datetime | None = None,
) -> ReleaseReadiness:
    instant = _aware_utc(now or datetime.now(UTC))
    mobile = mobile_environment or {}
    checks: list[ReadinessCheck] = []

    _check(
        checks,
        code="production_environment",
        passed=settings.environment.strip().lower() == "production",
        title="השרת מוגדר לסביבת production",
        action="הגדירו ENVIRONMENT=production בפריסת הבטא.",
    )
    safe_origins = bool(settings.allowed_origins) and all(
        _is_safe_origin(origin) for origin in settings.allowed_origins
    )
    _check(
        checks,
        code="secure_allowed_origins",
        passed=safe_origins,
        title="מקורות הדפדפן מוגבלים ל-HTTPS",
        action="הסירו localhost, wildcard ו-HTTP מ-API_ALLOWED_ORIGINS.",
    )

    data_artifacts = (
        settings.gtfs_data_dir / CURRENT_ARCHIVE,
        settings.gtfs_data_dir / TRIP_ID_ARCHIVE,
        settings.gtfs_data_dir / TRIP_ID_METADATA_FILE,
        settings.gtfs_data_dir / OTP_ARCHIVE,
        settings.gtfs_data_dir / REPORT_FILE,
        settings.gtfs_data_dir / INDEX_FILE,
        settings.gtfs_data_dir / INDEX_METADATA_FILE,
    )
    _check(
        checks,
        code="national_data_artifacts",
        passed=all(_nonempty_file(path) for path in data_artifacts)
        and _trip_id_index_ready(settings.gtfs_data_dir),
        title="קובצי GTFS, מיפוי SIRI והאינדקס הארצי מוכנים",
        action="הריצו sync, normalize ו-build-schedule-index על נתוני המשרד העדכניים, כולל TripIdToDate.",
    )
    _check(
        checks,
        code="routing_enabled",
        passed=settings.otp_enabled and settings.schedule_index_enabled,
        title="OTP ואינדקס לוחות הזמנים פעילים",
        action="הפעילו OTP_ENABLED ו-SCHEDULE_INDEX_ENABLED רק לאחר בניית הנתונים.",
    )
    _check(
        checks,
        code="siri_configured",
        passed=settings.siri_enabled
        and settings.siri_configured
        and _valid_fernet_key(settings.siri_raw_encryption_key),
        title="SIRI מוגדר עם שמירת raw מוצפנת",
        action="הגדירו endpoint, הרשאה ומפתח Fernet נפרד ל-SIRI.",
    )
    _check(
        checks,
        code="service_alerts_configured",
        passed=settings.service_alerts_configured
        and _nonempty_file(settings.service_alerts_store_path),
        title="התראות השירות הרשמיות מחוברות ונשמרו",
        action="בקשו ממשרד התחבורה את כתובת ההזנה, הפעילו את העובד ואמתו שנוצר snapshot מלא.",
    )
    _check(
        checks,
        code="passenger_reporting",
        passed=settings.reports_configured and _nonempty_file(settings.report_store_path),
        title="דיווחי נוסעים והמאגר הפעיל מוכנים",
        action="הפעילו דיווחים, הגדירו מפתח HMAC ואתחלו את מאגר הדיווחים.",
    )
    _check(
        checks,
        code="cross_platform_integrity",
        passed=settings.device_integrity_mode == "shadow"
        and settings.google_play_integrity_configured
        and settings.apple_app_attest_configured
        and settings.apple_app_attest_environment == "production",
        title="Play Integrity ו-App Attest פעילים במצב shadow",
        action="חברו את שתי הפלטפורמות והשאירו DEVICE_INTEGRITY_MODE=shadow בבטא.",
    )
    _check(
        checks,
        code="apple_risk_monitoring",
        passed=settings.apple_app_attest_risk_configured,
        title="ניטור סיכון App Attest מוגדר",
        action="הגדירו Team ID, Key ID וקובץ DeviceCheck פרטי בצד השרת בלבד.",
    )
    _check(
        checks,
        code="coordination_monitoring",
        passed=settings.coordination_monitoring_configured,
        title="ניטור דיווחים מתואמים פעיל",
        action="הפעילו את העובד לאחר אתחול מאגר הדיווחים ושמרו את המפתח בשרת.",
    )
    _check(
        checks,
        code="accountability_pipeline",
        passed=settings.accountability_enabled
        and _nonempty_file(settings.outcome_store_path)
        and settings.supabase_export_configured,
        title="צינור האחריות והייצוא הפרטי פעילים",
        action="אתחלו outcomes והגדירו Supabase URL ומפתח service-role בצד השרת.",
    )
    _check(
        checks,
        code="journey_alerts",
        passed=settings.alerts_configured
        and _valid_fernet_key(settings.push_token_encryption_key),
        title="התראות מסע מוגדרות עם הצפנת token",
        action="הגדירו מפתח HMAC נפרד ומפתח Fernet נפרד להתראות.",
    )
    _check(
        checks,
        code="google_places_server",
        passed=settings.google_place_search_configured,
        title="חיפוש Google Places בשרת מוגדר",
        action="הפעילו חיפוש עם מפתח שרת מוגבל ל-IP ול-Places API בלבד.",
    )
    _check(
        checks,
        code="secret_separation",
        passed=_secrets_are_distinct(settings),
        title="מפתחות ההצפנה וה-HMAC אינם ממוחזרים",
        action="צרו ערך אקראי נפרד לכל שימוש; אין לשתף מפתח בין מאגרים.",
    )
    _check(
        checks,
        code="prediction_activation_off",
        passed=not settings.prediction_activation_enabled,
        title="אזהרות חיזוי נשארות כבויות בבטא הראשונית",
        action="השאירו PREDICTION_ACTIVATION_ENABLED=false עד שיעברו שערי עתיד אמיתיים.",
    )

    _mobile_checks(checks, mobile)
    evidence, evidence_error = _load_evidence(evidence_path)
    production_smoke_pair_valid = _production_smoke_pair_valid(evidence)
    supabase_smoke_receipt_valid = _valid_supabase_smoke_receipt(
        evidence.get("supabase_migrations_applied"),
        expected_project_ref_hash=(
            supabase_project_ref_hash(settings.supabase_url)
            if settings.supabase_url
            else None
        ),
    )
    google_key_smoke_receipt_valid = _valid_google_key_smoke_receipt(
        evidence.get("google_key_restrictions")
    )
    if evidence_error:
        checks.append(
            ReadinessCheck(
                code="evidence_manifest",
                status="fail",
                title="קובץ קבלות האימות אינו תקין",
                action="השתמשו ב-schemaVersion 1 ואל תכניסו סודות ל-evidenceRef.",
            )
        )
    for code, (title, action, maximum_age_days) in EVIDENCE_GATES.items():
        checks.append(
            ReadinessCheck(
                code=code,
                status=_evidence_status(
                    evidence.get(code),
                    now=instant,
                    maximum_age=timedelta(days=maximum_age_days),
                    production_smoke_required=code in PRODUCTION_SMOKE_GATE_CODES,
                    production_smoke_pair_valid=production_smoke_pair_valid,
                    supabase_smoke_required=code == "supabase_migrations_applied",
                    supabase_smoke_receipt_valid=supabase_smoke_receipt_valid,
                    google_key_smoke_required=code == "google_key_restrictions",
                    google_key_smoke_receipt_valid=google_key_smoke_receipt_valid,
                ),
                title=title,
                action=action,
            )
        )

    return ReleaseReadiness(
        profile="hebrew-beta",
        generated_at=instant,
        checks=tuple(checks),
    )


def _trip_id_index_ready(data_dir: Path) -> bool:
    trip_id_metadata = read_trip_id_metadata(data_dir)
    index_metadata = read_schedule_index_metadata(data_dir)
    trip_id_sha = trip_id_metadata.get("sha256")
    records = trip_id_metadata.get("records")
    mappings = index_metadata.get("siriTripMappings")
    return bool(
        isinstance(trip_id_sha, str)
        and re.fullmatch(r"[0-9a-f]{64}", trip_id_sha)
        and isinstance(records, int)
        and not isinstance(records, bool)
        and records > 0
        and isinstance(mappings, int)
        and not isinstance(mappings, bool)
        and mappings > 0
        and index_metadata.get("tripIdSourceSha256") == trip_id_sha
    )


def load_mobile_environment(path: str | Path) -> dict[str, str]:
    source = Path(path)
    if not source.is_file():
        raise ValueError("Mobile environment file does not exist")
    values: dict[str, str] = {}
    for line in source.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("export "):
            stripped = stripped[7:].lstrip()
        key, separator, value = stripped.partition("=")
        key = key.strip()
        if separator and key in MOBILE_VARIABLES:
            values[key] = _unquote(value.strip())
    return values


def load_backend_settings(path: str | Path) -> Settings:
    source = Path(path).resolve()
    settings = Settings(_env_file=source)
    for field in BACKEND_PATH_FIELDS:
        value = getattr(settings, field)
        if isinstance(value, Path) and not value.is_absolute():
            setattr(settings, field, (source.parent / value).resolve())
    return settings


def render_text(result: ReleaseReadiness) -> str:
    symbols = {"pass": "✓", "fail": "✗", "manual": "?"}
    lines = ["בדיקת מוכנות לבטא העברית", ""]
    for check in result.checks:
        lines.append(f"[{symbols[check.status]}] {check.title}")
        if check.status != "pass":
            lines.append(f"    {check.action}")
    payload = result.to_payload()
    summary = payload["summary"]
    assert isinstance(summary, dict)
    lines.extend(
        [
            "",
            f"תקין: {summary['pass']} | חסר: {summary['fail']} | אימות חיצוני: {summary['manual']}",
            (
                "הבטא מוכנה לפריסה."
                if result.deployment_ready
                else "הבטא עדיין אינה מוכנה לפריסה."
            ),
        ]
    )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    configure_utf8_console()
    parser = argparse.ArgumentParser(
        description="בדיקת מוכנות בטא שאינה מדפיסה ערכי סודות",
    )
    parser.add_argument("--backend-env-file", type=Path)
    parser.add_argument("--mobile-env-file", type=Path)
    parser.add_argument("--evidence", type=Path)
    parser.add_argument("--json", action="store_true", dest="as_json")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="נכשל גם כאשר נשארו בדיקות חיצוניות ללא קבלה תקפה",
    )
    args = parser.parse_args(argv)

    settings = load_backend_settings(args.backend_env_file) if args.backend_env_file else Settings()
    mobile = {key: value for key, value in os.environ.items() if key in MOBILE_VARIABLES}
    if args.mobile_env_file:
        mobile.update(load_mobile_environment(args.mobile_env_file))
    result = evaluate_beta_readiness(
        settings,
        mobile_environment=mobile,
        evidence_path=args.evidence,
    )
    if args.as_json:
        print(json.dumps(result.to_payload(), ensure_ascii=False, indent=2))
    else:
        print(render_text(result))
    if not result.configuration_ready or (args.strict and not result.deployment_ready):
        return 1
    return 0


def _mobile_checks(checks: list[ReadinessCheck], environment: Mapping[str, str]) -> None:
    api_url = environment.get("EXPO_PUBLIC_API_URL", "").strip()
    _check(
        checks,
        code="mobile_https_api",
        passed=_is_https_url(api_url),
        title="האפליקציה מצביעה ל-API מאובטח",
        action="הגדירו EXPO_PUBLIC_API_URL לכתובת HTTPS של שרת הייצור.",
    )
    _check(
        checks,
        code="native_google_maps",
        passed=all(
            len(environment.get(name, "").strip()) >= 20
            for name in ("GOOGLE_MAPS_ANDROID_API_KEY", "GOOGLE_MAPS_IOS_API_KEY")
        ),
        title="מפתחות Google Maps לשתי הפלטפורמות קיימים",
        action="הגדירו מפתח Android ומפתח iOS נפרדים בסביבת EAS.",
    )
    project_number = environment.get("EXPO_PUBLIC_GOOGLE_CLOUD_PROJECT_NUMBER", "").strip()
    _check(
        checks,
        code="play_project_number",
        passed=bool(re.fullmatch(r"\d{6,20}", project_number)),
        title="מספר פרויקט Play Integrity תקין",
        action="הגדירו את מספר הפרויקט הציבורי, לא service-account או מפתח סודי.",
    )
    project_id = (
        environment.get("EXPO_PUBLIC_EAS_PROJECT_ID", "").strip()
        or environment.get("EAS_BUILD_PROJECT_ID", "").strip()
    )
    _check(
        checks,
        code="eas_project",
        passed=bool(
            re.fullmatch(
                r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[1-5][0-9a-fA-F]{3}-"
                r"[89abAB][0-9a-fA-F]{3}-[0-9a-fA-F]{12}",
                project_id,
            )
        ),
        title="האפליקציה מקושרת לפרויקט EAS",
        action="הריצו eas init והגדירו את מזהה הפרויקט הציבורי לפיתוח מקומי.",
    )
    _check(
        checks,
        code="mobile_app_attest_production",
        passed=environment.get("EXPO_PUBLIC_APP_ATTEST_ENABLED") == "true"
        and environment.get("APP_ATTEST_ENVIRONMENT") == "production",
        title="App Attest באפליקציית production פעיל",
        action="הפעילו App Attest והשתמשו ב-production עבור TestFlight/App Store.",
    )


def _check(
    checks: list[ReadinessCheck],
    *,
    code: str,
    passed: bool,
    title: str,
    action: str,
) -> None:
    checks.append(
        ReadinessCheck(
            code=code,
            status="pass" if passed else "fail",
            title=title,
            action=action,
        )
    )


def _load_evidence(path: str | Path | None) -> tuple[dict[str, object], bool]:
    if path is None:
        return {}, False
    source = Path(path)
    try:
        payload = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return {}, True
    if not isinstance(payload, dict) or payload.get("schemaVersion") != 1:
        return {}, True
    checks = payload.get("checks")
    if not isinstance(checks, dict):
        return {}, True
    return {str(key): value for key, value in checks.items()}, False


def _evidence_status(
    value: object,
    *,
    now: datetime,
    maximum_age: timedelta,
    production_smoke_required: bool = False,
    production_smoke_pair_valid: bool = False,
    supabase_smoke_required: bool = False,
    supabase_smoke_receipt_valid: bool = False,
    google_key_smoke_required: bool = False,
    google_key_smoke_receipt_valid: bool = False,
) -> CheckStatus:
    if not isinstance(value, dict) or value.get("status") != "passed":
        return "manual"
    verified_at = _parse_timestamp(value.get("verifiedAt"))
    expires_at = _parse_timestamp(value.get("expiresAt"))
    reference = value.get("evidenceRef")
    if verified_at is None or not _safe_evidence_reference(reference):
        return "manual"
    if verified_at > now + timedelta(minutes=5) or now - verified_at > maximum_age:
        return "manual"
    if expires_at is not None and (expires_at < verified_at or now > expires_at):
        return "manual"
    if production_smoke_required and not production_smoke_pair_valid:
        return "manual"
    if supabase_smoke_required and not supabase_smoke_receipt_valid:
        return "manual"
    if google_key_smoke_required and not google_key_smoke_receipt_valid:
        return "manual"
    return "pass"


def _production_smoke_pair_valid(evidence: Mapping[str, object]) -> bool:
    siri = evidence.get("siri_authorized_live")
    alerts = evidence.get("service_alerts_authorized_feed")
    otp = evidence.get("otp_national_graph")
    if (
        not isinstance(siri, dict)
        or not isinstance(alerts, dict)
        or not isinstance(otp, dict)
    ):
        return False
    siri_verified = _parse_timestamp(siri.get("verifiedAt"))
    alerts_verified = _parse_timestamp(alerts.get("verifiedAt"))
    otp_verified = _parse_timestamp(otp.get("verifiedAt"))
    siri_expires = _parse_timestamp(siri.get("expiresAt"))
    alerts_expires = _parse_timestamp(alerts.get("expiresAt"))
    otp_expires = _parse_timestamp(otp.get("expiresAt"))
    siri_reference = siri.get("evidenceRef")
    alerts_reference = alerts.get("evidenceRef")
    otp_reference = otp.get("evidenceRef")
    if (
        siri_verified is None
        or siri_verified != alerts_verified
        or siri_verified != otp_verified
        or siri_expires is None
        or siri_expires != alerts_expires
        or siri_expires != otp_expires
        or siri_expires - siri_verified != timedelta(days=7)
        or not isinstance(siri_reference, str)
        or not isinstance(alerts_reference, str)
        or not isinstance(otp_reference, str)
        or not siri_reference.startswith("smoke/siri/")
        or not alerts_reference.startswith("smoke/service-alerts/")
        or not otp_reference.startswith("smoke/otp/")
        or siri_reference.removeprefix("smoke/siri/")
        != alerts_reference.removeprefix("smoke/service-alerts/")
        or siri_reference.removeprefix("smoke/siri/")
        != otp_reference.removeprefix("smoke/otp/")
    ):
        return False
    siri_details = siri.get("details")
    return (
        _valid_siri_smoke_details(siri_details, verified_at=siri_verified)
        and isinstance(siri_details, dict)
        and _valid_service_alert_smoke_details(
            alerts.get("details"), verified_at=siri_verified
        )
        and _valid_otp_smoke_details(
            otp.get("details"),
            verified_at=siri_verified,
            expected_gtfs_sha256=siri_details.get("gtfsSha256"),
            expected_trip_id_map_sha256=siri_details.get("tripIdMapSha256"),
        )
    )


def _valid_siri_smoke_details(value: object, *, verified_at: datetime) -> bool:
    if not _valid_common_smoke_details(value) or not isinstance(value, dict):
        return False
    checked_at = _parse_timestamp(value.get("siriCheckedAt"))
    live_counts = value.get("liveModeCounts")
    return bool(
        _valid_sha256(value.get("gtfsSha256"))
        and _valid_sha256(value.get("tripIdMapSha256"))
        and checked_at is not None
        and abs(verified_at - checked_at) <= timedelta(minutes=5)
        and _is_int_between(value.get("probeCount"), minimum=1, maximum=20)
        and isinstance(live_counts, dict)
        and _is_int_between(live_counts.get("bus"), minimum=1)
        and _is_int_between(live_counts.get("rail"), minimum=1)
    )


def _valid_service_alert_smoke_details(value: object, *, verified_at: datetime) -> bool:
    if not _valid_common_smoke_details(value) or not isinstance(value, dict):
        return False
    checked_at = _parse_timestamp(value.get("checkedAt"))
    feed_timestamp = _parse_timestamp(value.get("feedTimestamp"))
    return bool(
        checked_at is not None
        and abs(verified_at - checked_at) <= timedelta(minutes=5)
        and feed_timestamp is not None
        and feed_timestamp <= verified_at + timedelta(minutes=5)
        and verified_at - feed_timestamp <= timedelta(minutes=30)
        and _valid_sha256(value.get("payloadHash"))
        and _is_int_between(value.get("currentAlerts"), minimum=0)
    )


def _valid_otp_smoke_details(
    value: object,
    *,
    verified_at: datetime,
    expected_gtfs_sha256: object,
    expected_trip_id_map_sha256: object,
) -> bool:
    if not _valid_common_smoke_details(value) or not isinstance(value, dict):
        return False
    route_probe_at = _parse_timestamp(value.get("routeProbeAt"))
    return bool(
        value.get("gtfsSha256") == expected_gtfs_sha256
        and _valid_sha256(value.get("gtfsSha256"))
        and value.get("tripIdMapSha256") == expected_trip_id_map_sha256
        and _valid_sha256(value.get("tripIdMapSha256"))
        and route_probe_at is not None
        and verified_at - timedelta(minutes=5)
        <= route_probe_at
        <= verified_at + timedelta(days=7)
        and value.get("routeProbeResults") == OTP_ROUTE_PROBE_RESULTS
    )


def _valid_common_smoke_details(value: object) -> bool:
    return bool(
        isinstance(value, dict)
        and value.get("smokeVersion") == PRODUCTION_SMOKE_VERSION
        and value.get("dataEnvironment") == OFFICIAL_DATA_ENVIRONMENT
    )


def _valid_supabase_smoke_receipt(
    value: object,
    *,
    expected_project_ref_hash: str | None,
) -> bool:
    if not isinstance(value, dict) or expected_project_ref_hash is None:
        return False
    verified_at = _parse_timestamp(value.get("verifiedAt"))
    expires_at = _parse_timestamp(value.get("expiresAt"))
    reference = value.get("evidenceRef")
    details = value.get("details")
    return bool(
        value.get("status") == "passed"
        and verified_at is not None
        and expires_at is not None
        and expires_at - verified_at == timedelta(days=30)
        and isinstance(reference, str)
        and reference.startswith("smoke/supabase/")
        and isinstance(details, dict)
        and details.get("smokeVersion") == SUPABASE_SMOKE_VERSION
        and details.get("schemaContractHash") == supabase_schema_contract_hash()
        and details.get("projectRefHash") == expected_project_ref_hash
        and _valid_sha256(details.get("writeReceiptHash"))
        and details.get("tableCount") == len(SUPABASE_TABLE_CONTRACT)
        and details.get("writeVerified") is True
    )


def _valid_google_key_smoke_receipt(value: object) -> bool:
    if not isinstance(value, dict):
        return False
    verified_at = _parse_timestamp(value.get("verifiedAt"))
    expires_at = _parse_timestamp(value.get("expiresAt"))
    reference = value.get("evidenceRef")
    details = value.get("details")
    if not isinstance(details, dict):
        return False
    resource_hashes = details.get("keyResourceHashes")
    restriction_hashes = details.get("restrictionHashes")
    return bool(
        value.get("status") == "passed"
        and verified_at is not None
        and expires_at is not None
        and expires_at - verified_at == timedelta(days=30)
        and isinstance(reference, str)
        and reference.startswith("smoke/google-api-keys/")
        and details.get("smokeVersion") == GOOGLE_KEY_SMOKE_VERSION
        and details.get("verifiedKeyCount") == 3
        and details.get("distinctKeys") is True
        and details.get("applicationId") == GOOGLE_KEY_APPLICATION_ID
        and _valid_sha256(details.get("projectNumberHash"))
        and _valid_role_hashes(resource_hashes)
        and len(set(resource_hashes.values())) == 3
        and _valid_role_hashes(restriction_hashes)
        and _valid_sha256(details.get("androidCertificateHash"))
        and _valid_sha256(details.get("serverIpHash"))
        and details.get("apiTargets") == GOOGLE_KEY_API_TARGETS
        and details.get("restrictionKinds") == GOOGLE_KEY_RESTRICTION_KINDS
    )


def _valid_role_hashes(value: object) -> bool:
    return bool(
        isinstance(value, dict)
        and set(value) == {"android", "ios", "server"}
        and all(_valid_sha256(item) for item in value.values())
    )


def _valid_sha256(value: object) -> bool:
    return isinstance(value, str) and bool(re.fullmatch(r"[0-9a-f]{64}", value))


def _is_int_between(value: object, *, minimum: int, maximum: int | None = None) -> bool:
    return bool(
        isinstance(value, int)
        and not isinstance(value, bool)
        and value >= minimum
        and (maximum is None or value <= maximum)
    )


def _parse_timestamp(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(UTC)


def _safe_evidence_reference(value: object) -> bool:
    if not isinstance(value, str) or not 3 <= len(value) <= 240:
        return False
    lowered = value.lower()
    if any(token in lowered for token in ("secret=", "token=", "key=", "bearer ")):
        return False
    parsed = urlparse(value)
    return not parsed.query and not parsed.fragment and "@" not in value


def _secrets_are_distinct(settings: Settings) -> bool:
    values = [
        settings.report_actor_hash_key,
        settings.alert_actor_hash_key,
        settings.siri_raw_encryption_key,
        settings.push_token_encryption_key,
        settings.supabase_service_role_key,
        settings.google_maps_server_api_key,
    ]
    present = [value.strip() for value in values if value and value.strip()]
    return len(present) == len(set(present))


def _valid_fernet_key(value: str | None) -> bool:
    if not value:
        return False
    try:
        Fernet(value.encode())
    except (TypeError, ValueError):
        return False
    return True


def _is_safe_origin(value: str) -> bool:
    parsed = urlparse(value)
    return (
        parsed.scheme == "https"
        and bool(parsed.netloc)
        and parsed.hostname not in {"localhost", "127.0.0.1", "::1"}
        and "*" not in value
        and not parsed.username
        and not parsed.password
    )


def _is_https_url(value: str) -> bool:
    parsed = urlparse(value)
    return parsed.scheme == "https" and bool(parsed.netloc) and not parsed.username


def _nonempty_file(path: Path) -> bool:
    try:
        return path.is_file() and path.stat().st_size > 0
    except OSError:
        return False


def _unquote(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {'"', "'"}:
        return value[1:-1]
    return value


def _aware_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise ValueError("Timestamp must include a timezone")
    return value.astimezone(UTC)


def configure_utf8_console() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            reconfigure(encoding="utf-8", errors="replace")


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
