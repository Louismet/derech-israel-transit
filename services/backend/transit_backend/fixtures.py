from datetime import UTC, datetime, timedelta


def _iso(minutes: int = 0) -> str:
    return (datetime.now(UTC).replace(second=0, microsecond=0) + timedelta(minutes=minutes)).isoformat()


_ROUTES = [
    {
        "routeId": "route-480",
        "lineLabel": "480",
        "longName": "תל אביב–יפו — ירושלים",
        "operatorId": "egged",
        "operatorName": "אגד",
        "mode": "bus",
        "destinations": ["ירושלים — התחנה המרכזית", "תל אביב — מסוף ארלוזורוב"],
        "color": "#2878C8",
    },
    {
        "routeId": "route-rail-haifa",
        "lineLabel": "רכבת",
        "longName": "מודיעין מרכז — נהריה",
        "operatorId": "israel-railways",
        "operatorName": "רכבת ישראל",
        "mode": "rail",
        "destinations": ["נהריה", "מודיעין מרכז"],
        "color": "#6D3FD1",
    },
    {
        "routeId": "route-red-line",
        "lineLabel": "R1",
        "longName": "הקו האדום — בת ים עד פתח תקווה",
        "operatorId": "tevel",
        "operatorName": "תבל מטרו",
        "mode": "light_rail",
        "destinations": ["בת ים", "פתח תקווה מרכז"],
        "color": "#D32F2F",
    },
]


def route_search(query: str) -> list[dict]:
    terms = " ".join(query.strip().split()).split(" ")
    if not terms or not terms[0]:
        return []
    return [
        route
        for route in _ROUTES
        if all(
            term in " ".join(
                (
                    route["lineLabel"],
                    route.get("longName", ""),
                    route["operatorName"],
                    *route["destinations"],
                )
            )
            for term in terms
        )
    ]


def route_detail(route_id: str) -> dict | None:
    return next((route for route in _ROUTES if route["routeId"] == route_id), None)


def stop_search(query: str) -> list[dict]:
    terms = " ".join(query.strip().split()).split(" ")
    if not terms or not terms[0]:
        return []
    return [
        {
            key: point[key]
            for key in ("id", "name", "secondaryName", "coordinate", "kind", "modes")
            if key in point
        }
        for point in nearby_points()
        if all(
            term in " ".join((point["id"], point["name"], point.get("secondaryName", "")))
            for term in terms
        )
    ]


def nearby_points() -> list[dict]:
    return [
        {
            "id": "stop-arlozorov-terminal",
            "name": "מסוף ארלוזורוב",
            "secondaryName": "תל אביב–יפו",
            "coordinate": {"latitude": 32.0838, "longitude": 34.7967},
            "kind": "stop",
            "distanceMeters": 180,
            "modes": ["bus"],
            "arrivals": [
                {
                    "id": "arrival-480",
                    "journeyPointId": "jp-480-01",
                    "mode": "bus",
                    "line": "480",
                    "destination": "ירושלים — התחנה המרכזית",
                    "scheduledAt": _iso(4),
                    "expectedAt": _iso(6),
                    "minutes": 6,
                    "status": "live",
                    "feedHealth": "healthy",
                    "sourceLabel": "מיקום רכב ממשרד התחבורה",
                    "observedAt": _iso(0),
                    "crowding": "standing",
                    "confidence": 0.94,
                    "communityEvidence": [
                        {
                            "type": "completely_full",
                            "reportCount": 1,
                            "supporterCount": 3,
                            "disagreementCount": 0,
                            "agreementStatus": "supported",
                            "occurredAt": _iso(-1),
                            "expiresAt": _iso(19),
                        }
                    ],
                },
                {
                    "id": "arrival-66",
                    "journeyPointId": "jp-66-02",
                    "mode": "bus",
                    "line": "66",
                    "destination": "פתח תקווה",
                    "scheduledAt": _iso(12),
                    "expectedAt": _iso(12),
                    "minutes": 12,
                    "status": "scheduled_only",
                    "feedHealth": "healthy",
                    "sourceLabel": "לוח זמנים — אין אות חי",
                    "crowding": "unknown",
                    "communityEvidence": [
                        {
                            "type": "wrong_prediction",
                            "reportCount": 1,
                            "supporterCount": 1,
                            "disagreementCount": 0,
                            "agreementStatus": "awaiting",
                            "occurredAt": _iso(7),
                            "expiresAt": _iso(37),
                        }
                    ],
                },
            ],
        },
        {
            "id": "station-savidor-center",
            "name": "תל אביב סבידור מרכז",
            "secondaryName": "רכבת ישראל",
            "coordinate": {"latitude": 32.0834, "longitude": 34.7982},
            "kind": "station",
            "distanceMeters": 320,
            "modes": ["rail"],
            "arrivals": [
                {
                    "id": "arrival-rail-haifa",
                    "journeyPointId": "jp-rail-31",
                    "mode": "rail",
                    "line": "רכבת",
                    "destination": "נהריה",
                    "scheduledAt": _iso(9),
                    "expectedAt": _iso(11),
                    "minutes": 11,
                    "status": "live",
                    "feedHealth": "healthy",
                    "sourceLabel": "עדכון רכבת ישראל",
                    "observedAt": _iso(-1),
                    "platform": "2",
                    "confidence": 0.97,
                }
            ],
        },
        {
            "id": "station-yehudit-red",
            "name": "יהודית",
            "secondaryName": "הקו האדום",
            "coordinate": {"latitude": 32.0829, "longitude": 34.7957},
            "kind": "station",
            "distanceMeters": 390,
            "modes": ["light_rail"],
            "arrivals": [
                {
                    "id": "arrival-red-upcoming",
                    "journeyPointId": "jp-red-upcoming",
                    "mode": "light_rail",
                    "line": "R1",
                    "destination": "פתח תקווה מרכז",
                    "scheduledAt": _iso(18),
                    "expectedAt": _iso(18),
                    "minutes": 18,
                    "status": "data_unavailable",
                    "feedHealth": "unsupported",
                    "sourceLabel": "לוח זמנים — מקור חי אינו זמין",
                }
            ],
        },
    ]


def journey_point_detail(journey_point_id: str) -> dict | None:
    if journey_point_id != "jp-red-11":
        return None
    return {
        "point": {
            "id": "station-yehudit-red",
            "name": "יהודית",
            "secondaryName": "הקו האדום",
            "coordinate": {"latitude": 32.0829, "longitude": 34.7957},
            "kind": "station",
        },
        "arrival": {
            "id": "arrival-red-active",
            "journeyPointId": journey_point_id,
            "mode": "light_rail",
            "line": "R1",
            "destination": "בת ים",
            "scheduledAt": _iso(11),
            "expectedAt": _iso(11),
            "minutes": 11,
            "status": "data_unavailable",
            "feedHealth": "unsupported",
            "sourceLabel": "לוח זמנים — מקור חי אינו זמין",
            "communityEvidence": [
                {
                    "type": "accessibility_problem",
                    "reportCount": 1,
                    "supporterCount": 3,
                    "disagreementCount": 0,
                    "agreementStatus": "supported",
                    "occurredAt": _iso(-1),
                    "expiresAt": _iso(29),
                }
            ],
        },
    }


def navigation_plan() -> dict:
    return {
        "generatedAt": _iso(),
        "sourceHealth": "healthy",
        "itineraries": [
            {
                "id": "route-recommended",
                "label": "recommended",
                "departureAt": _iso(3),
                "arrivalAt": _iso(34),
                "durationMinutes": 31,
                "walkingMinutes": 7,
                "transfers": 1,
                "reliabilityScore": 91,
                "transferRisk": "medium",
                "minimumTransferSlackMinutes": 3,
                "transferMargins": [
                    {
                        "fromLegId": "leg-red-1",
                        "toLegId": "leg-bus-1",
                        "availableMinutes": 6,
                        "walkingMinutes": 0,
                        "safetyBufferMinutes": 3,
                        "slackMinutes": 3,
                        "risk": "medium",
                    }
                ],
                "reason": "האיזון הטוב ביותר בין זמן, הליכה ואמינות",
                "legs": [
                    {
                        "id": "leg-walk-1",
                        "mode": "walk",
                        "from": "המיקום שלך",
                        "to": "תחנת יהודית",
                        "departureAt": _iso(3),
                        "arrivalAt": _iso(9),
                        "durationMinutes": 6,
                        "walkingMeters": 430,
                        "status": "live",
                        "instruction": "לכו 430 מטר לכניסה B של תחנת יהודית",
                    },
                    {
                        "id": "leg-red-1",
                        "journeyPointId": "jp-red-11",
                        "mode": "light_rail",
                        "line": "R1",
                        "color": "#D32F2F",
                        "from": "יהודית",
                        "to": "אליפלט",
                        "direction": "בת ים",
                        "departureAt": _iso(11),
                        "arrivalAt": _iso(23),
                        "durationMinutes": 12,
                        "status": "scheduled_only",
                        "instruction": "עלו על הקו האדום לכיוון בת ים",
                    },
                    {
                        "id": "leg-bus-1",
                        "mode": "bus",
                        "line": "44",
                        "color": "#2878C8",
                        "from": "אליפלט",
                        "to": "יפו העתיקה",
                        "direction": "מסוף כרמלית",
                        "departureAt": _iso(29),
                        "arrivalAt": _iso(34),
                        "durationMinutes": 5,
                        "status": "live",
                        "instruction": "עלו על קו 44 ורדו אחרי 4 תחנות",
                    },
                ],
            },
            {
                "id": "route-fewer-transfers",
                "label": "fewest_transfers",
                "departureAt": _iso(7),
                "arrivalAt": _iso(42),
                "durationMinutes": 35,
                "walkingMinutes": 9,
                "transfers": 0,
                "reliabilityScore": 86,
                "transferRisk": "low",
                "reason": "קו אחד בלבד — פחות סיכון להחמצת החלפה",
                "legs": [
                    {
                        "id": "leg-walk-2",
                        "mode": "walk",
                        "from": "המיקום שלך",
                        "to": "דרך בגין / החשמונאים",
                        "departureAt": _iso(7),
                        "arrivalAt": _iso(16),
                        "durationMinutes": 9,
                        "walkingMeters": 650,
                        "status": "live",
                        "instruction": "לכו 650 מטר לתחנה בדרך בגין",
                    },
                    {
                        "id": "leg-bus-2",
                        "mode": "bus",
                        "line": "18",
                        "color": "#2878C8",
                        "from": "דרך בגין / החשמונאים",
                        "to": "יפו העתיקה",
                        "direction": "מסוף וולפסון",
                        "departureAt": _iso(18),
                        "arrivalAt": _iso(42),
                        "durationMinutes": 24,
                        "status": "confirmed",
                        "instruction": "עלו על קו 18; נוסעים אישרו שהגיע",
                    },
                ],
            },
        ],
    }


def reliability(line_id: str, *, direction_id: int | None = None) -> dict:
    directions = [
        {"directionId": 0, "label": "ירושלים — התחנה המרכזית"},
        {"directionId": 1, "label": "תל אביב — מסוף ארלוזורוב"},
    ]
    payload = {
        "lineId": line_id,
        "lineLabel": "480",
        "operator": "אגד",
        "mode": "bus",
        "periodLabel": "28 הימים האחרונים",
        "comparisonPeriodLabel": "לעומת 28 הימים שקדמו להם",
        "sampleSize": 1248,
        "coveragePercent": 96.4,
        "metrics": [
            {
                "label": "נסיעות שנצפו",
                "value": 94.1,
                "unit": "percent",
                "trend": 1.2,
                "trendDirection": "higher_is_better",
            },
            {
                "label": "איחור חציוני",
                "value": 4.2,
                "unit": "minutes",
                "trend": 0.6,
                "trendDirection": "lower_is_better",
            },
            {"label": "מועמדות לרפאים", "value": 17, "unit": "count"},
            {"label": "דיווחי עומס מלא", "value": 23, "unit": "count"},
        ],
        "delayDistribution": {
            "sampleSize": 1104,
            "measurementStatus": "eligible",
            "definition": (
                "חלוקה תיאורית של דרך, לא תקן רשמי. מבוססת רק על תצפיות רשמיות "
                "שבהן הרכב זוהה בתחנה."
            ),
            "buckets": [
                {"id": "early", "label": "הקדימה ביותר מדקה", "count": 62, "percent": 5.6},
                {"id": "near_schedule", "label": "מדקה לפני עד 2 דקות אחרי", "count": 376, "percent": 34.1},
                {"id": "delay_2_5", "label": "2–5 דקות אחרי", "count": 304, "percent": 27.5},
                {"id": "delay_5_10", "label": "5–10 דקות אחרי", "count": 224, "percent": 20.3},
                {"id": "delay_10_20", "label": "10–20 דקות אחרי", "count": 104, "percent": 9.4},
                {"id": "delay_over_20", "label": "יותר מ־20 דקות אחרי", "count": 34, "percent": 3.1},
            ],
        },
        "byHour": [
            {"hour": 7, "observedPercent": 96, "medianDelayMinutes": 3.1},
            {"hour": 8, "observedPercent": 91, "medianDelayMinutes": 6.8},
            {"hour": 9, "observedPercent": 93, "medianDelayMinutes": 5.4},
            {"hour": 16, "observedPercent": 95, "medianDelayMinutes": 4.6},
            {"hour": 17, "observedPercent": 89, "medianDelayMinutes": 8.2},
            {"hour": 18, "observedPercent": 90, "medianDelayMinutes": 7.7},
        ],
        "byWeekday": [
            {"weekday": 0, "observedPercent": 95.4, "medianDelayMinutes": 3.8, "coveragePercent": 97.4, "sampleSize": 196, "measurementStatus": "eligible"},
            {"weekday": 1, "observedPercent": 94.8, "medianDelayMinutes": 4.1, "coveragePercent": 96.5, "sampleSize": 202, "measurementStatus": "eligible"},
            {"weekday": 2, "observedPercent": 93.2, "medianDelayMinutes": 5.3, "coveragePercent": 96.1, "sampleSize": 204, "measurementStatus": "eligible"},
            {"weekday": 3, "observedPercent": 91.7, "medianDelayMinutes": 6.2, "coveragePercent": 95.5, "sampleSize": 202, "measurementStatus": "eligible"},
            {"weekday": 4, "observedPercent": 94.6, "medianDelayMinutes": 4.7, "coveragePercent": 96.9, "sampleSize": 196, "measurementStatus": "eligible"},
            {"weekday": 5, "observedPercent": 96.1, "medianDelayMinutes": 3.2, "coveragePercent": 97.2, "sampleSize": 176, "measurementStatus": "eligible"},
            {"weekday": 6, "observedPercent": 97.3, "medianDelayMinutes": 2.4, "coveragePercent": 94.4, "sampleSize": 72, "measurementStatus": "eligible"},
        ],
        "availableDirections": directions,
        "selectedDirectionId": direction_id,
    }
    if direction_id is None:
        return payload
    selected = next(
        (item for item in directions if item["directionId"] == direction_id),
        None,
    )
    if selected is None:
        return payload
    profiles = {
        0: {
            "sampleSize": 632,
            "coveragePercent": 97.1,
            "operation": 96.2,
            "delay": 3.4,
            "ghosts": 7,
            "full": 10,
            "delayCounts": (30, 235, 160, 88, 35, 12),
            "hours": ((7, 97, 2.7), (8, 95, 4.1), (9, 96, 3.5), (16, 97, 3.2), (17, 93, 5.1), (18, 94, 4.8)),
            "weekdays": (
                (0, 97.0, 3.0, 98.0, 100),
                (1, 96.2, 3.3, 97.1, 104),
                (2, 95.4, 4.0, 96.9, 103),
                (3, 94.8, 4.6, 96.1, 102),
                (4, 96.0, 3.5, 97.0, 100),
                (5, 97.2, 2.8, 98.0, 88),
                (6, 98.0, 2.1, 94.3, 35),
            ),
        },
        1: {
            "sampleSize": 616,
            "coveragePercent": 95.6,
            "operation": 91.9,
            "delay": 5.3,
            "ghosts": 10,
            "full": 13,
            "delayCounts": (32, 141, 144, 136, 69, 22),
            "hours": ((7, 94, 3.8), (8, 87, 8.1), (9, 90, 6.7), (16, 93, 5.9), (17, 85, 10.4), (18, 86, 9.8)),
            "weekdays": (
                (0, 93.8, 4.7, 96.9, 96),
                (1, 93.2, 5.0, 95.9, 98),
                (2, 90.9, 6.6, 95.0, 101),
                (3, 88.5, 7.8, 95.0, 100),
                (4, 93.1, 5.9, 96.9, 96),
                (5, 95.0, 3.6, 96.6, 88),
                (6, 96.6, 2.7, 94.6, 37),
            ),
        },
    }
    profile = profiles[direction_id]
    delay_count = sum(profile["delayCounts"])
    bucket_labels = (
        ("early", "הקדימה ביותר מדקה"),
        ("near_schedule", "מדקה לפני עד 2 דקות אחרי"),
        ("delay_2_5", "2–5 דקות אחרי"),
        ("delay_5_10", "5–10 דקות אחרי"),
        ("delay_10_20", "10–20 דקות אחרי"),
        ("delay_over_20", "יותר מ־20 דקות אחרי"),
    )
    return {
        **payload,
        "sampleSize": profile["sampleSize"],
        "coveragePercent": profile["coveragePercent"],
        "selectedDirectionLabel": selected["label"],
        "metrics": [
            {"label": "נסיעות שנצפו", "value": profile["operation"], "unit": "percent", "trend": 1.2, "trendDirection": "higher_is_better"},
            {"label": "איחור חציוני", "value": profile["delay"], "unit": "minutes", "trend": 0.6, "trendDirection": "lower_is_better"},
            {"label": "מועמדות לרפאים", "value": profile["ghosts"], "unit": "count"},
            {"label": "דיווחי עומס מלא", "value": profile["full"], "unit": "count"},
        ],
        "delayDistribution": {
            **payload["delayDistribution"],
            "sampleSize": delay_count,
            "buckets": [
                {
                    "id": bucket_id,
                    "label": label,
                    "count": count,
                    "percent": round(count / delay_count * 100, 1),
                }
                for (bucket_id, label), count in zip(
                    bucket_labels,
                    profile["delayCounts"],
                    strict=True,
                )
            ],
        },
        "byHour": [
            {"hour": hour, "observedPercent": observed, "medianDelayMinutes": delay}
            for hour, observed, delay in profile["hours"]
        ],
        "byWeekday": [
            {
                "weekday": weekday,
                "observedPercent": observed,
                "medianDelayMinutes": delay,
                "coveragePercent": coverage,
                "sampleSize": sample_size,
                "measurementStatus": "eligible",
            }
            for weekday, observed, delay, coverage, sample_size in profile["weekdays"]
        ],
    }


def capabilities() -> list[dict]:
    return [
        {
            "sourceId": "mot-bus",
            "label": "משרד התחבורה — אוטובוסים",
            "mode": "bus",
            "feedHealth": "healthy",
            "schedules": True,
            "positions": True,
            "tripUpdates": True,
            "cancellations": False,
            "platforms": False,
            "accessibility": True,
        },
        {
            "sourceId": "israel-rail",
            "label": "רכבת ישראל דרך משרד התחבורה",
            "mode": "rail",
            "feedHealth": "healthy",
            "schedules": True,
            "positions": True,
            "tripUpdates": True,
            "cancellations": True,
            "platforms": True,
            "accessibility": True,
        },
        {
            "sourceId": "jerusalem-lrt",
            "label": "הרכבת הקלה ירושלים",
            "mode": "light_rail",
            "feedHealth": "unsupported",
            "schedules": True,
            "positions": False,
            "tripUpdates": False,
            "cancellations": False,
            "platforms": False,
            "accessibility": True,
            "note": "מקור זמן אמת אינו זמין בממשק המפתחים של משרד התחבורה",
        },
        {
            "sourceId": "tel-aviv-lrt",
            "label": "הרכבת הקלה תל אביב — הקו האדום",
            "mode": "light_rail",
            "feedHealth": "unsupported",
            "schedules": True,
            "positions": False,
            "tripUpdates": False,
            "cancellations": False,
            "platforms": False,
            "accessibility": True,
            "note": "מקור זמן אמת אינו זמין בממשק המפתחים של משרד התחבורה",
        },
    ]
