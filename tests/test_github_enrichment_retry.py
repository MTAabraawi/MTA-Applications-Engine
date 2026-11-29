from datetime import datetime, timedelta, timezone

from scripts.enrich_github_catalog import due


def _record(attempt=None, icon_url=None):
    metadata = {}
    if attempt:
        metadata["fedora_enrichment_last_attempt_at"] = attempt
    return {
        "icon_url": icon_url,
        "metadata_json": metadata,
    }


def test_due_respects_recent_retry_backoff():
    recent = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    assert due(_record(recent), "fedora", 7, ("icon_url",)) is False


def test_due_allows_explicit_retry_for_still_missing_fields():
    recent = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    assert due(
        _record(recent),
        "fedora",
        7,
        ("icon_url",),
        force_retry=True,
    ) is True


def test_due_does_not_retry_when_required_fields_are_complete():
    recent = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    assert due(
        _record(recent, icon_url="https://packages.fedoraproject.org/icon.png"),
        "fedora",
        7,
        ("icon_url",),
        force_retry=True,
    ) is False
