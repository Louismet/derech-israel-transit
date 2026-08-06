from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import uuid4

from .models import ReportReceipt, ReportSubmission, ReportType


@dataclass(frozen=True)
class ReportEligibilityPolicy:
    maximum_proximity_meters: float = 250
    maximum_accuracy_meters: float = 100
    early_window_minutes: int = 10
    late_window_minutes: int = 15
    non_arrival_start_minutes: int = 5
    non_arrival_end_minutes: int = 20
    expiry_minutes: int = 30


POLICY = ReportEligibilityPolicy()


def evaluate_report(submission: ReportSubmission, now: datetime | None = None) -> ReportReceipt:
    now = now or datetime.now(submission.occurredAt.tzinfo)
    if submission.horizontalAccuracyMeters > POLICY.maximum_accuracy_meters:
        return _rejected("דיוק המיקום אינו מספיק כדי לאמת את הדיווח")
    if submission.proximityMeters > POLICY.maximum_proximity_meters:
        return _rejected("אפשר לדווח רק כשנמצאים ליד התחנה")

    if submission.expectedAt is not None:
        delta_minutes = (submission.occurredAt - submission.expectedAt).total_seconds() / 60
        if submission.type == ReportType.DID_NOT_ARRIVE:
            eligible = POLICY.non_arrival_start_minutes <= delta_minutes <= POLICY.non_arrival_end_minutes
        else:
            eligible = -POLICY.early_window_minutes <= delta_minutes <= POLICY.late_window_minutes
        if not eligible:
            return _rejected("הדיווח מחוץ לחלון הזמן של הנסיעה")

    return ReportReceipt(
        id=str(uuid4()),
        accepted=True,
        strength="eligible",
        message="הדיווח נקלט ויתחזק אם נוסעים נוספים יאשרו אותו",
        expiresAt=now + timedelta(minutes=POLICY.expiry_minutes),
    )


def _rejected(message: str) -> ReportReceipt:
    return ReportReceipt(
        id=str(uuid4()), accepted=False, strength="rejected", message=message
    )

