"""Tests for D30 offline global places catalog and operational reminder task."""

import importlib
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from app.storefront.reading_inputs import ALIASES, PLACES, Birth, place_results


def test_global_places_integrity_and_iana_timezones():
    assert len(PLACES) >= 150
    for legacy_key in (
        "us-new-york",
        "us-los-angeles",
        "us-los-angeles-downtown",
        "gb-london",
        "hk-hong-kong",
        "cn-beijing",
        "cn-beijing-dongcheng",
    ):
        assert legacy_key in PLACES

    for key, (country, label, zone, lat, lon, parent, bounds) in PLACES.items():
        assert len(country) == 2 and country.isupper()
        assert label.strip() == label and len(label) >= 2
        assert ZoneInfo(zone) is not None, f"Invalid IANA timezone {zone} for {key}"
        assert -90.0 <= lat <= 90.0, f"Invalid latitude {lat} for {key}"
        assert -180.0 <= lon <= 180.0, f"Invalid longitude {lon} for {key}"
        if parent is not None:
            assert parent in PLACES, f"Missing parent {parent} for {key}"
        if bounds is not None:
            west, east = bounds
            assert west < east and west <= lon <= east, f"Invalid bounds for {key}"

    for alias_key in ALIASES:
        assert alias_key in PLACES


def test_global_places_search_ranking_and_multilingual_aliases():
    la_hits = place_results("LA", "US", None)
    assert la_hits[0]["id"] == "us-los-angeles"
    assert la_hits[0]["district_available"] is True

    sf_hits = place_results("旧金山", None, None)
    assert sf_hits[0]["id"] == "us-san-francisco"

    sh_hits = place_results("上海", "CN", None)
    assert sh_hits[0]["id"] == "cn-shanghai"
    assert sh_hits[0]["district_available"] is True

    sh_districts = place_results("", "CN", "cn-shanghai")
    assert {d["id"] for d in sh_districts} >= {
        "cn-shanghai-pudong",
        "cn-shanghai-jingan",
    }

    ny_districts = place_results("", "US", "us-new-york")
    assert {d["id"] for d in ny_districts} >= {
        "us-new-york-manhattan",
        "us-new-york-brooklyn",
    }

    birth = Birth(
        year=1994,
        month=8,
        day=15,
        time_precision="exact",
        hour=14,
        minute=30,
        place_id="au-sydney",
        gender="female",
    )
    payload = birth.engine_input(datetime(2026, 12, 7, 12, 0, tzinfo=UTC))
    assert payload["timezone"] == "Australia/Sydney"
    assert payload["latitude"] == -33.8688
    assert payload["longitude"] == 151.2093


def test_operational_reminders_beat_registered_and_deduplicates(monkeypatch):
    monkeypatch.setenv("ORFATE_CELERY_BROKER_URL", "redis://127.0.0.1:6379/0")
    tasks_mod = importlib.import_module("app.tasks")
    assert "operational-reminders" in tasks_mod.app.conf.beat_schedule

    class FakeResult:
        def __init__(self, rows):
            self._rows = rows

        def all(self):
            return self._rows

        def first(self):
            return self._rows[0] if self._rows else None

    class FakeConn:
        def __init__(self, settings_rows):
            self.settings_rows = settings_rows
            self.open_alerts = set()
            self.inserted = []

        def execute(self, stmt, params=None):
            sql = str(stmt)
            if "FROM settings" in sql:
                return FakeResult(self.settings_rows)
            if "FROM alerts" in sql:
                t = params["t"]
                return FakeResult([(1,)] if t in self.open_alerts else [])
            if "INSERT INTO alerts" in sql:
                self.open_alerts.add(params["t"])
                self.inserted.append(params)
                return FakeResult([])
            raise AssertionError(sql)

    now = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
    conn = FakeConn(
        [
            (
                "backup_status",
                {"completed_at": (now - timedelta(hours=40)).isoformat()},
            ),
            (
                "media_backup_status",
                {"completed_at": (now - timedelta(hours=10)).isoformat()},
            ),
            (
                "recovery_drill_last_at",
                {"completed_at": (now - timedelta(days=95)).isoformat()},
            ),
        ]
    )
    first_run = tasks_mod._evaluate_operational_reminders(conn, now)
    assert set(first_run) == {"overdue_backup_status", "recovery_drill_due"}
    second_run = tasks_mod._evaluate_operational_reminders(conn, now)
    assert second_run == []
