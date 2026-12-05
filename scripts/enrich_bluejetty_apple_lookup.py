"""Enrich Blue Jetty iOS records from Apple's exact-ID public lookup API.

Only official App Store numeric listing IDs are used. Results are applied to
matching Blue Jetty records; no fuzzy name matching or guessed icon URLs.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

import httpx

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from github_catalog_store import GitHubCatalogueStore

USER_AGENT = "MTA-Applications-Engine/1.0 (+https://github.com/MTAabraawi/MTA-Applications-Engine)"
FILL_FIELDS = ("developer", "summary", "description", "category", "app_url", "icon_url")
APPLE_ID_RE = re.compile(r"/id(\d+)(?:/|$)", re.I)


def metadata_object(value):
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except (TypeError, ValueError):
            return {}
    return value if isinstance(value, dict) else {}


def apple_listing_ids(record: dict, default_country: str = "us") -> set[tuple[str, str]]:
    """Return exact (country, numeric App Store ID) pairs from explicit URLs."""
    if record.get("platform") != "ios":
        return set()
    metadata = metadata_object(record.get("metadata_json"))
    urls = [record.get("source_url"), record.get("app_url")]

    def walk(value, depth=0):
        if depth > 10:
            return
        if isinstance(value, dict):
            for child in value.values():
                yield from walk(child, depth + 1)
        elif isinstance(value, list):
            for child in value:
                yield from walk(child, depth + 1)
        elif isinstance(value, str) and value.startswith("https://"):
            yield value

    urls.extend(walk(metadata))
    found = set()
    for value in urls:
        if not isinstance(value, str):
            continue
        try:
            parsed = urlsplit(value)
        except ValueError:
            continue
        if parsed.scheme != "https" or parsed.hostname not in {"apps.apple.com", "itunes.apple.com"}:
            continue
        match = APPLE_ID_RE.search(parsed.path)
        if not match:
            continue
        parts = [part.lower() for part in parsed.path.split("/") if part]
        country = parts[0] if parts and re.fullmatch(r"[a-z]{2}", parts[0]) else default_country.lower()
        found.add((country, match.group(1)))
    return found


def lookup_values(result: dict) -> dict:
    """Map only fields explicitly returned by Apple's lookup response."""
    description = result.get("description")
    short = result.get("shortDescription")
    return {
        "developer": result.get("artistName") or result.get("sellerName"),
        "summary": short or (description[:240] if isinstance(description, str) and description else None),
        "description": description,
        "category": result.get("primaryGenreName"),
        "app_url": result.get("trackViewUrl"),
        "icon_url": result.get("artworkUrl512") or result.get("artworkUrl100"),
        "social_proof": {
            "rating": result.get("averageUserRating"),
            "rating_count": result.get("userRatingCount"),
            "current_version_rating": result.get("averageUserRatingForCurrentVersion"),
            "current_version_rating_count": result.get("userRatingCountForCurrentVersion"),
            "content_rating": result.get("contentAdvisoryRating"),
            "version": result.get("version"),
            "release_date": result.get("releaseDate"),
            "price": result.get("price"),
            "currency": result.get("currency"),
            "genres": result.get("genres") if isinstance(result.get("genres"), list) else [],
            "seller_url": result.get("sellerUrl"),
        },
    }


def retry_due(metadata: dict, now: datetime) -> bool:
    attempt = metadata.get("apple_lookup_last_attempt_at")
    if not attempt:
        return True
    try:
        previous = datetime.fromisoformat(str(attempt).replace("Z", "+00:00"))
        if previous.tzinfo is None:
            previous = previous.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return True
    delay = timedelta(hours=12) if metadata.get("apple_lookup_status") == "retryable" else timedelta(days=30)
    return previous <= now - delay


async def fetch_batch(client: httpx.AsyncClient, country: str, ids: list[str]) -> dict[str, dict]:
    url = "https://itunes.apple.com/lookup"
    last_error = None
    for attempt in range(4):
        try:
            response = await client.get(
                url,
                params={"id": ",".join(ids), "entity": "software", "country": country},
                timeout=httpx.Timeout(30.0, connect=10.0),
            )
            if response.status_code == 429 or response.status_code >= 500:
                response.raise_for_status()
            response.raise_for_status()
            payload = response.json()
            results = payload.get("results", []) if isinstance(payload, dict) else []
            mapped = {}
            for item in results if isinstance(results, list) else []:
                if not isinstance(item, dict):
                    continue
                track_id = str(item.get("trackId") or "")
                if track_id in ids:
                    mapped[track_id] = item
            return mapped
        except (httpx.HTTPError, ValueError) as exc:
            last_error = exc
            if attempt == 3:
                break
            await asyncio.sleep(min(2 ** attempt, 15))
    raise last_error or RuntimeError("Apple lookup failed")


async def run() -> dict:
    store = GitHubCatalogueStore(os.getenv("GITHUB_CATALOGUE_DIR", "catalogue_data"))
    now = datetime.now(timezone.utc)
    default_country = os.getenv("APPLE_LOOKUP_COUNTRY", "us").lower()
    rows = list(store.iter_records())
    grouped: dict[tuple[str, str], list[dict]] = {}
    missing_ids = 0
    for row in rows:
        if row.get("source_key") != "bluejetty" or row.get("platform") != "ios":
            continue
        metadata = metadata_object(row.get("metadata_json"))
        social = metadata.get("apple_listing_social_proof")
        has_rating = isinstance(social, dict) and social.get("rating") is not None
        missing_core_fields = any(not row.get(field) for field in FILL_FIELDS)
        if not missing_core_fields and has_rating:
            continue
        if not retry_due(metadata, now):
            continue
        ids = apple_listing_ids(row, default_country)
        if not ids:
            missing_ids += 1
            continue
        for country, track_id in ids:
            grouped.setdefault((country, track_id), []).append(row)

    batch_size = max(10, min(int(os.getenv("APPLE_LOOKUP_BATCH_SIZE", "100")), 200))
    concurrency = max(1, min(int(os.getenv("APPLE_LOOKUP_CONCURRENCY", "3")), 5))
    runtime_minutes = max(5, min(int(os.getenv("APPLE_LOOKUP_MAX_RUNTIME_MINUTES", "300")), 320))
    deadline = time.monotonic() + runtime_minutes * 60
    work = []
    by_country: dict[str, list[str]] = {}
    for country, track_id in grouped:
        by_country.setdefault(country, []).append(track_id)
    for country, ids in sorted(by_country.items()):
        ids = sorted(set(ids))
        for offset in range(0, len(ids), batch_size):
            work.append((country, ids[offset:offset + batch_size]))

    totals = {
        "bluejetty_ios_records": sum(len(v) for v in grouped.values()),
        "unique_store_ids": len(grouped),
        "batches": 0, "checked_ids": 0, "matched_ids": 0,
        "records_updated": 0, "fields_filled": {},
        "retryable_batches": 0, "not_found_ids": 0, "missing_exact_store_id": missing_ids,
        "remaining_batches": 0,
    }
    semaphore = asyncio.Semaphore(concurrency)
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    async with httpx.AsyncClient(headers=headers, follow_redirects=True) as client:
        for offset in range(0, len(work), concurrency):
            if time.monotonic() >= deadline:
                break
            chunk = work[offset:offset + concurrency]

            async def guarded(country, ids):
                async with semaphore:
                    return country, ids, await fetch_batch(client, country, ids)

            results = await asyncio.gather(
                *(guarded(country, ids) for country, ids in chunk),
                return_exceptions=True,
            )
            updates = []
            for item in results:
                if isinstance(item, BaseException):
                    totals["retryable_batches"] += 1
                    continue
                country, ids, found = item
                timestamp = datetime.now(timezone.utc).isoformat()
                totals["batches"] += 1
                totals["checked_ids"] += len(ids)
                totals["matched_ids"] += len(found)
                totals["not_found_ids"] += len(ids) - len(found)
                for track_id in ids:
                    matched = found.get(track_id)
                    for row in grouped.get((country, track_id), []):
                        updated = dict(row)
                        metadata = metadata_object(updated.get("metadata_json"))
                        metadata["apple_lookup_last_attempt_at"] = timestamp
                        metadata["apple_lookup_status"] = "matched" if matched else "not_found"
                        metadata["apple_lookup_country"] = country
                        metadata["apple_lookup_track_id"] = track_id
                        if matched:
                            values = lookup_values(matched)
                            filled = 0
                            for field, value in values.items():
                                if not updated.get(field) and isinstance(value, str) and value.strip():
                                    if field.endswith("_url") and not value.startswith("https://"):
                                        continue
                                    updated[field] = value.strip()
                                    totals["fields_filled"][field] = totals["fields_filled"].get(field, 0) + 1
                                    filled += 1
                            if filled:
                                totals["records_updated"] += 1
                            metadata["apple_lookup_source_url"] = (
                                f"https://itunes.apple.com/lookup?id={track_id}&entity=software&country={country}"
                            )
                            social = values.get("social_proof") or {}
                            if any(value is not None and value != [] for value in social.values()):
                                metadata["apple_listing_social_proof"] = {
                                    key: value for key, value in social.items()
                                    if value is not None and value != []
                                }
                                if social.get("rating") is not None:
                                    metadata["structured_social_proof"] = {
                                        "rating": {
                                            "value": social.get("rating"),
                                            "count": social.get("rating_count"),
                                            "source": "Apple App Store public lookup API",
                                        },
                                        "reviews": [],
                                        "source_url": metadata["apple_lookup_source_url"],
                                    }
                        updated["metadata_json"] = metadata
                        updates.append(updated)
            if updates:
                store.upsert_many(updates, rebuild_indexes=False)
            if totals["batches"] and totals["batches"] % 10 == 0:
                store.checkpoint_git(f"Checkpoint Blue Jetty exact Apple lookup ({totals['batches']} batches)")
            await asyncio.sleep(0.2)

    completed_batches = totals["batches"] + totals["retryable_batches"]
    totals["remaining_batches"] = max(len(work) - completed_batches, 0)
    store.rebuild_indexes()
    store.checkpoint_git("Checkpoint Blue Jetty exact Apple listing metadata enrichment")
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "catalogue_records": len(rows),
        **totals,
    }
    Path("run-reports").mkdir(exist_ok=True)
    Path("run-reports/bluejetty-apple-lookup.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return report


if __name__ == "__main__":
    asyncio.run(run())
