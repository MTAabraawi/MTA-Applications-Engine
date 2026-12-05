from scripts.enrich_bluejetty_apple_lookup import apple_listing_ids, lookup_values, retry_due
from datetime import datetime, timedelta, timezone


def test_extracts_only_exact_apple_listing_ids_and_country():
    row = {
        "platform": "ios",
        "source_url": "https://apps.apple.com/gb/app/example/id123456789",
        "app_url": "https://example.com/",
        "metadata_json": {
            "store_destinations": [
                {"platform": "ios", "url": "https://apps.apple.com/us/app/other/id987654321"}
            ],
            "untrusted": "https://not-app-store.example/id111111111",
        },
    }
    assert apple_listing_ids(row) == {("gb", "123456789"), ("us", "987654321")}


def test_ignores_non_ios_and_non_exact_urls():
    assert apple_listing_ids({"platform": "android", "source_url": "https://apps.apple.com/us/app/x/id123456789"}) == set()
    assert apple_listing_ids({"platform": "ios", "source_url": "https://apps.apple.com/us/app/x"}) == set()


def test_maps_only_explicit_apple_metadata():
    result = lookup_values({
        "artistName": "Example Studio",
        "description": "A verified description",
        "primaryGenreName": "Utilities",
        "trackViewUrl": "https://apps.apple.com/us/app/example/id123456789",
        "artworkUrl512": "https://is1-ssl.mzstatic.com/image.png",
    })
    assert result["developer"] == "Example Studio"
    assert result["summary"] == "A verified description"
    assert result["category"] == "Utilities"
    assert result["icon_url"].endswith("image.png")
    assert "license" not in result


def test_retry_policy_separates_transient_failures():
    now = datetime.now(timezone.utc)
    assert retry_due({}, now)
    assert retry_due({"apple_lookup_last_attempt_at": (now - timedelta(hours=13)).isoformat(),
                      "apple_lookup_status": "retryable"}, now)
    assert not retry_due({"apple_lookup_last_attempt_at": (now - timedelta(days=2)).isoformat(),
                          "apple_lookup_status": "not_found"}, now)



def test_lookup_values_preserves_official_ratings_and_release_metadata():
    result = lookup_values({
        "averageUserRating": 4.7,
        "userRatingCount": 12345,
        "averageUserRatingForCurrentVersion": 4.8,
        "userRatingCountForCurrentVersion": 321,
        "contentAdvisoryRating": "12+",
        "version": "5.2.1",
        "releaseDate": "2026-11-01T00:00:00Z",
        "price": 0,
        "currency": "USD",
        "genres": ["Utilities", "Productivity"],
        "sellerUrl": "https://example.com/developer",
    })
    assert result["social_proof"]["rating"] == 4.7
    assert result["social_proof"]["rating_count"] == 12345
    assert result["social_proof"]["content_rating"] == "12+"
    assert result["social_proof"]["version"] == "5.2.1"
    assert result["social_proof"]["price"] == 0
    assert result["social_proof"]["genres"] == ["Utilities", "Productivity"]
