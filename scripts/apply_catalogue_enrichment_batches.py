"""Apply independent source-worker JSONL patches in one serial collector."""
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


def _merge_patch_with_current(store, patch):
    current = store.get(patch["source_key"], patch["external_id"])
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
    merged_patches = [_merge_patch_with_current(store, patch) for patch in patches]
    result = store.upsert_many(merged_patches, rebuild_indexes=False) if merged_patches else {
        "inserted": 0, "updated": 0, "unchanged": 0, "skipped": 0
    }
    if output_dir.exists():
        import shutil
        shutil.rmtree(output_dir)

    summary = {
        "patch_records": len(patches),
        "store_write": result,
        "source_jobs": len(source_summaries),
        "sources": source_summaries,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return summary


if __name__ == "__main__":
    main()
