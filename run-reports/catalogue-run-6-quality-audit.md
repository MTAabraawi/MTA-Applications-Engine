# MTA Catalogue Quality Audit — Run #6

Date: 2026-11-29
Workflow: MTA Parallel Catalogue Completion
Run: https://github.com/MTAabraawi/MTA-Applications-Engine/actions/runs/46263505783
Branch: `work/catalogue-quality-completion-2026-11-29`

## Execution result

All 26 jobs completed successfully: preflight, Blue Jetty/Fedora detail stage, 23 source-isolated metadata workers, and the serial collector/audit job. This confirms execution success, not full catalogue completeness.

## Snapshot metrics

- Records: 366,751
- Registered stores: 53
- Stores with records: 25
- Sources represented in quality report: 25

| Field | Present | Missing | Coverage |
|---|---:|---:|---:|
| Icon URL | 81,242 | 285,509 | 22.15% |
| Description | 366,098 | 653 | 99.82% |
| Summary | 363,074 | 3,677 | 99.00% |
| Developer | 257,755 | 108,996 | 70.28% |
| Category | 318,868 | 47,883 | 86.94% |
| License | 54,226 | 312,525 | 14.79% |
| App URL | 336,695 | 30,056 | 91.80% |
| Source URL | 366,751 | 0 | 100% |

## Highest-impact source gaps

| Source | Records | Icon coverage | Developer coverage | Category coverage | License coverage |
|---|---:|---:|---:|---:|---:|
| Fedora packages | 83,561 | 0% | 0% | 100% | 0% |
| Blue Jetty | 200,056 | 1.56% | 95.96% | 100% | 0% |
| Debian packages | 25 | 0% | 100% | 0% | 0% |
| WinGet community | 974 | 4.11% | 100% | 0% | 100% |
| Arch Linux | 1,450 | 53.03% | 100% | 17.79% | 100% |
| Scoop | 5,276 | 53.47% | 0% | 100% | 83.66% |

## Source-specific stage findings

The run log reports Blue Jetty: 97,052 detail records checked, 61,922 enriched, 0 failed; fields filled were developer 59,341, summary 61,814, description 61,814, category 61,919. Fedora had 0 eligible candidates in this attempt. Exact official-store icon cross-match scanned 196,942 rows and matched 0.

These findings show that the current Blue Jetty detail parser improved text metadata but did not solve its icon deficit. Fedora's zero-candidate result must not be interpreted as complete: the quality snapshot still shows 83,561 Fedora records with no icon, developer, or license values.

## Next work — targeted remediation

1. Investigate and test source-native icon fields for Blue Jetty and Fedora; do not substitute website logos or social banners as app icons.
2. Review Fedora retry eligibility and enrich only fields explicitly present in Fedora package pages or trusted upstream metadata.
3. Add source-specific metadata adapters for high-volume sources where generic HTML metadata is inadequate.
4. Improve coverage for licenses only from authoritative manifests/package metadata; preserve unknown values as unknown.
5. Run before/after source-level comparisons and representative record/page checks.

## Release gate

Do not merge or publish from this branch until source-level audits, link checks, UI samples, and final regression tests pass, and the user explicitly approves merge/publish.
