"""Apply independent source-worker JSONL patches with shard-cached reads."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from github_catalog_store import GitHubCatalogueStore, _has_value


def _merge_missing(existing, incoming):
    """Fill absent values from a patch without replacing newer/authoritative data."""
    if isinstance(existing, dict) and isinstance(incoming, dict):
        merged = dict(existing)
        for key, value in incoming.items():
            if key not in merged or not _has_value(merged.get(key)):
                if _has_value(value):
                    merged[key] = value
            elif isinstance(merged.get(key), dict) and isinstance(value, dict):
                merged[key] = _merge_missing(merged[key], value)
            elif isinstance(merged.get(key), list) and not merged[key] and isinstance(value, list) and value:
                merged[key] = value
        return merged
    if not _has_value(existing) and _has_value(incoming):
        return incoming
    return existing


def _coerce_current_record(current, key):
    """Normalize legacy shard values while preserving non-object payloads."""
    if current is None:
        return None
    original = current
    # Older catalogue snapshots may contain JSON-encoded objects. Decode a
    # bounded number of layers, but do not abort the entire enrichment batch
    # when a legacy scalar (for example a plain package identifier) is found.
    for _ in range(3):
        if not isinstance(current, str):
            break
        try:
            current = json.loads(current)
        except (TypeError, ValueError):
            # Keep the original value below as opaque legacy data.
            current = original
            break
    if isinstance(current, dict):
        return current
    if current is None:
        return None
    # Preserve the exact legacy payload instead of discarding it or treating
    # it as a mapping. The incoming verified patch will supply the canonical
    # record fields; this marker retains the old value for later inspection.
    return {"metadata_json": {"legacy_scalar_record": original}}


def _merge_patch_with_current(store_or_current, patch):
    # Keep the original store-based helper contract for existing callers/tests;
    # the collector passes a cached record to avoid repeated shard reads.
    if hasattr(store_or_current, "get"):
        current = store_or_current.get(patch["source_key"], patch["external_id"])
    else:
        current = store_or_current
    current = _coerce_current_record(
        current, f"{patch.get('source_key', '')}:{patch.get('external_id', '')}"
    )
    if not current:
        return patch
    merged = dict(current)
    for key, value in patch.items():
        if key == "metadata_json":
            merged[key] = _merge_missing(current.get(key) or {}, value or {})
        elif key in {"source_key", "external_id", "name", "source_url"}:
            continue
        elif not _has_value(merged.get(key)) and _has_value(value):
            merged[key] = value
    return merged


def main() -> dict:
    output_dir = Path(os.getenv("SOURCE_BATCH_OUTPUT_DIR", "catalogue_data/enrichment-batch-output"))
    patches = []
    source_summaries = []
    for path in sorted(output_dir.glob("*.jsonl")):
        with path.open("r", encoding="utf-8") as stream:
            for line in stream:
                if line.strip():
                    patches.append(json.loads(line))
    for path in sorted(output_dir.glob("*.summary.json")):
        source_summaries.append(json.loads(path.read_text(encoding="utf-8")))

    store = GitHubCatalogueStore(os.getenv("GITHUB_CATALOGUE_DIR", "catalogue_data"))

    # A patch set may contain tens of thousands of rows. Calling store.get()
    # for every row repeatedly parses the same JSON shard, creating an O(N)
    # full-shard-read bottleneck. Cache each touched shard exactly once.
    shard_cache = {}
    merged_patches = []
    for patch in patches:
        source = str(patch.get("source_key") or "").strip()
        external = str(patch.get("external_id") or "").strip()
        if not source or not external:
            merged_patches.append(patch)
            continue
        key = f"{source}:{external}"
        shard_number = store._shard_number(key)
        if shard_number not in shard_cache:
            shard_cache[shard_number] = store._read_shard(shard_number)
        current = shard_cache[shard_number].get(key)
        merged_patches.append(_merge_patch_with_current(current, patch))

    result = store.upsert_many(merged_patches, rebuild_indexes=False) if merged_patches else {
        "inserted": 0, "updated": 0, "unchanged": 0, "skipped": 0
    }
    if output_dir.exists():
        import shutil
        shutil.rmtree(output_dir)

    summary = {
        "patch_records": len(patches),
        "cached_shards": len(shard_cache),
        "store_write": result,
        "source_jobs": len(source_summaries),
        "sources": source_summaries,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return summary


if __name__ == "__main__":
    main()
