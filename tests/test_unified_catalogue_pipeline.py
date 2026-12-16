import asyncio
import json

import scripts.run_unified_catalogue as pipeline
from scripts.run_unified_catalogue import build_source_quality


def test_unified_quality_report_covers_each_source_and_required_fields():
    rows = [
        {
            "source_key": "fdroid",
            "external_id": "one",
            "icon_url": "https://cdn.example/icon.png",
            "app_url": "https://example.org/app",
            "description": "A verified description",
            "source_url": "https://f-droid.org/packages/one",
        },
        {
            "source_key": "fdroid",
            "external_id": "two",
            "icon_url": None,
            "app_url": None,
            "description": None,
            "source_url": "https://f-droid.org/packages/two",
        },
        {
            "source_key": "flathub",
            "external_id": "three",
            "icon_url": "http://invalid.example/icon.png",
            "source_url": "https://flathub.org/apps/three",
        },
    ]
    report = build_source_quality(rows)
    assert set(report) == {"fdroid", "flathub"}
    assert report["fdroid"]["records"] == 2
    assert report["fdroid"]["fields"]["icon_url"] == {
        "present": 1, "missing": 1, "percent": 50.0
    }
    assert report["fdroid"]["fields"]["app_url"]["missing"] == 1
    assert report["flathub"]["fields"]["icon_url"]["present"] == 0
    assert report["flathub"]["fields"]["source_url"]["present"] == 1



def test_metadata_values_only_uses_explicit_source_fields_and_https_urls():
    from scripts.run_unified_catalogue import _metadata_values

    result = _metadata_values({
        "publisher": {"name": "Verified Publisher"},
        "short_description": "Official short summary",
        "categories": ["Utilities", "Security"],
        "homepage": "https://publisher.example/app",
        "icon": "http://insecure.example/icon.png",
        "license": "MIT",
    })
    assert result["developer"] == "Verified Publisher"
    assert result["summary"] == "Official short summary"
    assert result["category"] == "Utilities, Security"
    assert result["app_url"] == "https://publisher.example/app"
    assert result["license"] == "MIT"
    assert "icon_url" not in result


def test_metadata_values_rejects_unverified_guesses():
    from scripts.run_unified_catalogue import _metadata_values

    assert _metadata_values({"name": "Example App", "stars": 5, "reviews": ["great"]}) == {}



def test_official_page_parser_uses_explicit_meta_and_schema_org_only():
    from scripts.enrich_catalogue_official_pages import parse_official_metadata

    html = """
    <html><head>
      <meta name="description" content="Official application description">
      <meta name="author" content="Publisher Ltd">
      <link rel="icon" href="https://cdn.example/app.png">
      <script type="application/ld+json">
      {"@context":"https://schema.org","@type":"SoftwareApplication",
       "name":"Example","applicationCategory":"Utilities","license":"MIT",
       "url":"https://publisher.example/product",
       "aggregateRating":{"ratingValue":"4.7","ratingCount":"125"}}
      </script>
    </head></html>
    """
    result = parse_official_metadata(html, "https://store.example/apps/example")
    assert result["description"] == "Official application description"
    assert result["developer"] == "Publisher Ltd"
    assert result["icon_url"] == "https://cdn.example/app.png"
    assert result["app_url"] == "https://publisher.example/product"
    assert result["category"] == "Utilities"
    assert result["_rating"] == {"value": "4.7", "count": "125"}


def test_official_page_parser_accepts_only_google_play_app_artwork_as_icon():
    from scripts.enrich_catalogue_official_pages import parse_official_metadata

    play_result = parse_official_metadata(
        '<meta property="og:image" content="https://play-lh.googleusercontent.com/app-icon=s0">'
        '<meta property="og:title" content="Example App">',
        "https://play.google.com/store/apps/details?id=org.example.app",
    )
    assert play_result["icon_url"] == "https://play-lh.googleusercontent.com/app-icon=s0"

    unrelated_result = parse_official_metadata(
        '<meta property="og:image" content="https://play-lh.googleusercontent.com/app-icon=s0">',
        "https://publisher.example/app",
    )
    assert "icon_url" not in unrelated_result

    wrong_cdn_result = parse_official_metadata(
        '<meta property="og:image" content="https://cdn.example/banner.png">',
        "https://play.google.com/store/apps/details?id=org.example.app",
    )
    assert "icon_url" not in wrong_cdn_result


def test_official_page_parser_rejects_social_preview_as_app_icon_and_copyright_as_license():
    from scripts.enrich_catalogue_official_pages import parse_official_metadata

    result = parse_official_metadata(
        '<meta property="og:image" content="https://cdn.example/banner.png">'
        '<meta name="copyright" content="Copyright Example Ltd">',
        "https://store.example/app",
    )
    assert "icon_url" not in result
    assert "license" not in result


def test_official_page_parser_does_not_accept_http_images_or_guess_reviews():
    from scripts.enrich_catalogue_official_pages import parse_official_metadata

    result = parse_official_metadata(
        '<meta property="og:image" content="http://bad.example/icon.png">',
        "https://store.example/app",
    )
    assert "icon_url" not in result
    assert "_rating" not in result
    assert "_reviews" not in result



def test_detail_enrichment_is_awaited(monkeypatch):
    called = []

    async def fake_detail_main():
        called.append("completed")

    monkeypatch.setattr(pipeline.detail_enrichment, "main", fake_detail_main)
    result = asyncio.run(pipeline.run_detail_enrichment())

    assert called == ["completed"]
    assert result == {
        "status": "executed",
        "adapters": ["bluejetty", "fedora-packages"],
    }

def test_official_page_parser_prefers_explicit_icon_and_reads_canonical_and_publisher():
    from scripts.enrich_catalogue_official_pages import parse_official_metadata

    html = """
    <html><head>
      <link rel="icon" href="/assets/app-icon.png">
      <link rel="canonical" href="https://publisher.example/apps/example">
      <script type="application/ld+json">
      {"@context":"https://schema.org","@type":"SoftwareApplication",
       "publisher":{"@type":"Organization","name":"Verified Publisher"},
       "applicationCategory":["Utilities","Productivity"],
       "image":{"url":"https://cdn.example/schema-icon.png"}}
      </script>
    </head></html>
    """
    result = parse_official_metadata(html, "https://store.example/listing/example")
    assert result["icon_url"] == "https://store.example/assets/app-icon.png"
    assert result["app_url"] == "https://publisher.example/apps/example"
    assert result["developer"] == "Verified Publisher"
    assert result["category"] == "Utilities, Productivity"



def test_source_batch_candidate_selection_is_scoped_and_resumable():
    from datetime import datetime, timedelta, timezone
    from scripts.enrich_catalogue_batch import candidates_for_source

    now = datetime.now(timezone.utc)
    due = {
        "source_key": "flathub", "external_id": "due", "source_url": "https://flathub.org/apps/due",
        "metadata_json": {"generic_detail_last_attempt_at": (now - timedelta(days=8)).isoformat()},
    }
    recent = {
        "source_key": "flathub", "external_id": "recent", "source_url": "https://flathub.org/apps/recent",
        "metadata_json": {"generic_detail_last_attempt_at": (now - timedelta(days=1)).isoformat(),
                          "generic_detail_status": "checked_no_new_fields"},
    }
    other = {"source_key": "fdroid", "external_id": "other", "source_url": "https://f-droid.org/packages/other"}
    invalid = {"source_key": "flathub", "external_id": "bad", "source_url": "http://flathub.org/apps/bad"}

    selected = candidates_for_source([due, recent, other, invalid], "flathub", now)
    assert [row["external_id"] for row in selected] == ["due"]


def test_official_page_parser_extracts_verified_ratings_and_review_comments():
    from scripts.enrich_catalogue_official_pages import parse_official_metadata

    html = """
    <script type="application/ld+json">
    {
      "@context":"https://schema.org",
      "@graph":[
        {"@type":"SoftwareApplication","name":"Example",
         "aggregateRating":{"ratingValue":"4.6","ratingCount":"84"}},
        {"@type":"Review","reviewBody":"Stable and useful",
         "author":{"@type":"Person","name":"Reviewer"},
         "reviewRating":{"ratingValue":"5"}}
      ]
    }
    </script>
    """
    result = parse_official_metadata(html, "https://store.example/app")
    assert result["_rating"] == {"value": "4.6", "count": "84"}
    assert result["_reviews"][0]["text"] == "Stable and useful"
    assert result["_reviews"][0]["author"] == "Reviewer"


def test_social_proof_missing_records_are_candidates_even_when_core_fields_exist():
    from scripts.enrich_catalogue_official_pages import _needs_social_proof

    assert _needs_social_proof({}) is True
    assert _needs_social_proof({"structured_social_proof": {
        "rating": {"value": "4.5", "count": 10},
        "reviews": [{"text": "Useful"}],
    }}) is False


def test_parallel_patch_merge_preserves_existing_verified_values():
    from scripts.apply_catalogue_enrichment_batches import _merge_patch_with_current

    class Store:
        def get(self, source_key, external_id):
            return {
                "source_key": source_key,
                "external_id": external_id,
                "icon_url": "https://official.example/icon.png",
                "developer": "Verified Publisher",
                "metadata_json": {
                    "structured_social_proof": {
                        "rating": {"value": 4.8, "count": 40, "source": "Apple"},
                        "reviews": [],
                    },
                    "apple_lookup_status": "matched",
                },
            }

    merged = _merge_patch_with_current(Store(), {
        "source_key": "bluejetty",
        "external_id": "app-1",
        "icon_url": "https://generic.example/favicon.png",
        "developer": "Unverified Page Author",
        "description": "Official description",
        "metadata_json": {
            "structured_social_proof": {
                "rating": {"value": 3.2, "count": 2, "source": "generic page"},
                "reviews": [{"text": "Verified review"}],
            },
            "generic_detail_status": "enriched",
        },
    })
    assert merged["icon_url"] == "https://official.example/icon.png"
    assert merged["developer"] == "Verified Publisher"
    assert merged["description"] == "Official description"
    proof = merged["metadata_json"]["structured_social_proof"]
    assert proof["rating"]["value"] == 4.8
    assert proof["rating"]["count"] == 40
    assert proof["reviews"] == [{"text": "Verified review"}]
    assert merged["metadata_json"]["apple_lookup_status"] == "matched"


def test_catalogue_quality_counts_ratings_and_reviews_from_structured_social_proof(tmp_path):
    from github_catalog_store import GitHubCatalogueStore, _quality_snapshot

    store = GitHubCatalogueStore(tmp_path / "catalogue")
    store.upsert_many([
        {
            "source_key": "sample", "external_id": "one", "name": "One",
            "source_url": "https://example.org/one",
            "metadata_json": {"structured_social_proof": {
                "rating": {"value": "4.8", "count": 20},
                "reviews": [{"text": "Useful", "source": "https://example.org/one"}],
            }},
        },
        {
            "source_key": "sample", "external_id": "two", "name": "Two",
            "source_url": "https://example.org/two",
            "metadata_json": {"structured_social_proof": {"reviews": []}},
        },
    ])
    stats = _quality_snapshot(list(store.iter_records()))
    source_fields = stats["sample"]["fields"]
    assert source_fields["rating"]["present"] == 1
    assert source_fields["reviews"]["present"] == 1


def test_unified_quality_report_counts_verified_ratings_and_review_comments_per_store():
    rows = [
        {
            "source_key": "bluejetty", "external_id": "one",
            "metadata_json": {"structured_social_proof": {
                "rating": {"value": "4.7", "count": 90},
                "reviews": [{"text": "Reliable app", "author": "User"}],
            }},
        },
        {
            "source_key": "bluejetty", "external_id": "two",
            "metadata_json": {"structured_social_proof": {"reviews": []}},
        },
        {
            "source_key": "fdroid", "external_id": "three",
            "metadata_json": {},
        },
    ]
    report = build_source_quality(rows)
    assert report["bluejetty"]["fields"]["rating"]["present"] == 1
    assert report["bluejetty"]["fields"]["rating"]["missing"] == 1
    assert report["bluejetty"]["fields"]["reviews"]["present"] == 1
    assert report["bluejetty"]["fields"]["reviews"]["missing"] == 1
    assert report["fdroid"]["fields"]["rating"]["missing"] == 1
    assert report["fdroid"]["fields"]["reviews"]["missing"] == 1



def test_patch_merge_preserves_legacy_plain_string_record_without_aborting():
    from scripts.apply_catalogue_enrichment_batches import _merge_patch_with_current

    merged = _merge_patch_with_current("community/kcalutils-dev", {
        "source_key": "alpine-linux",
        "external_id": "community/kcalutils-dev",
        "name": "kcalutils-dev",
        "source_url": "https://pkgs.alpinelinux.org/package/edge/community/x86_64/kcalutils-dev",
        "description": "Verified package description",
        "metadata_json": {"version": "26.08.3-r0"},
    })

    assert merged["name"] == "kcalutils-dev"
    assert merged["source_url"].startswith("https://")
    assert merged["description"] == "Verified package description"
    assert merged["metadata_json"]["legacy_scalar_record"] == "community/kcalutils-dev"
    assert merged["metadata_json"]["version"] == "26.08.3-r0"


def test_patch_merge_decodes_json_encoded_legacy_object():
    import json
    from scripts.apply_catalogue_enrichment_batches import _merge_patch_with_current

    current = {
        "source_key": "sample",
        "external_id": "app-1",
        "name": "Existing app",
        "source_url": "https://example.org/app",
        "metadata_json": {"verified": True},
    }
    merged = _merge_patch_with_current(json.dumps(json.dumps(current)), {
        "source_key": "sample",
        "external_id": "app-1",
        "description": "New official description",
        "metadata_json": {"new_field": "value"},
    })

    assert merged["name"] == "Existing app"
    assert merged["description"] == "New official description"
    assert merged["metadata_json"]["verified"] is True
    assert merged["metadata_json"]["new_field"] == "value"
