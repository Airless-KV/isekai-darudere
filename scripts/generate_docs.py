#!/usr/bin/env python3
"""Generate master README.md index, STATS.md overview, and archives-manifest.json."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

import generate_anime_db as gen  # noqa: E402
import offline_db  # noqa: E402

AUTO_INDEX_START = "<!-- AUTO_INDEX:START -->"
AUTO_INDEX_END = "<!-- AUTO_INDEX:END -->"

_SEASON_RANK = {"FALL": 0, "SUMMER": 1, "SPRING": 2, "WINTER": 3, "ALL": 4}
_TYPE_DISPLAY = {
    "standard": "Standard",
    "reverse": "Reverse Isekai",
    "vrmmo_trapped": "VRMMO",
}


def _is_ignored_dir(name: str) -> bool:
    lower = name.lower()
    return lower in {"release", "smoke-test"} or lower.startswith("test-")


def _infer_entry_year(entry: dict[str, Any], fallback_year: int | None = None) -> int | None:
    y = entry.get("year")
    if isinstance(y, int) and y > 0:
        return y
    prem = str(entry.get("premiered_on") or "")
    if len(prem) >= 4 and prem[:4].isdigit():
        return int(prem[:4])
    return fallback_year


def _is_sequel_entry(entry: dict[str, Any]) -> bool:
    rels = entry.get("relations") or []
    if any(r.get("relation_type") in gen.DERIVATIVE_RELATION_TYPES for r in rels):
        return True
    return bool(entry.get("is_sequel"))


def discover_archives(
    dist_dir: Path,
    *,
    tag_slug: str = "isekai",
    repo_root: Path | None = None,
) -> list[dict[str, Any]]:
    """Discover seasonal and yearly <tag_slug>-*.json archives under dist_dir."""
    if not dist_dir.exists():
        return []

    root = repo_root or dist_dir.parent
    pattern = re.compile(rf"^{re.escape(tag_slug)}-(?:(winter|spring|summer|fall)-)?(\d{{4}})\.json$")
    archives: list[dict[str, Any]] = []
    seen_paths: set[Path] = set()

    for json_path in sorted(dist_dir.rglob(f"{tag_slug}-*.json")):
        rel_parts = json_path.relative_to(dist_dir).parts
        if any(_is_ignored_dir(part) for part in rel_parts[:-1]):
            continue
        match = pattern.match(json_path.name)
        if not match:
            continue
        resolved = json_path.resolve()
        if resolved in seen_paths:
            continue
        seen_paths.add(resolved)

        try:
            data = json.loads(json_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(data, dict) or not isinstance(data.get("entries"), list):
            continue

        year = int(data.get("year") or match.group(2))
        season = str(data.get("season") or (match.group(1) or "ALL")).upper()
        slug = str(data.get("slug") or json_path.stem.removeprefix(f"{tag_slug}-"))
        md_path = json_path.with_suffix(".md")

        try:
            json_rel = json_path.relative_to(root).as_posix()
        except ValueError:
            json_rel = json_path.as_posix()
        try:
            md_rel = md_path.relative_to(root).as_posix() if md_path.exists() else None
        except ValueError:
            md_rel = md_path.as_posix() if md_path.exists() else None

        entries = data["entries"]
        sequel_count = sum(1 for e in entries if _is_sequel_entry(e))
        new_count = len(entries) - sequel_count
        reverse_count = sum(1 for e in entries if (e.get("isekai_type") or "standard") == "reverse")
        vrmmo_count = sum(1 for e in entries if (e.get("isekai_type") or "standard") == "vrmmo_trapped")

        archives.append(
            {
                "tag": data.get("tag") or tag_slug.title(),
                "tag_slug": data.get("tag_slug") or tag_slug,
                "year": year,
                "season": season,
                "slug": slug,
                "generated_at": data.get("generated_at") or "",
                "sources": list(data.get("sources") or []),
                "count": len(entries),
                "new_count": new_count,
                "sequel_count": sequel_count,
                "reverse_count": reverse_count,
                "vrmmo_count": vrmmo_count,
                "entries": entries,
                "json_path": json_path,
                "md_path": md_path if md_path.exists() else None,
                "json_rel": json_rel,
                "md_rel": md_rel,
                "dataset": data,
            }
        )

    archives.sort(key=lambda a: (-a["year"], _SEASON_RANK.get(a["season"], 99), a["slug"]))
    return archives


def aggregate_unique_entries(
    archives: list[dict[str, Any]],
    master_db: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Combine and deduplicate entries across all JSON archives and master_db."""
    merged_records: list[dict[str, Any]] = []
    key_index: dict[tuple[Any, ...], int] = {}

    def _add_batch(entries: list[dict[str, Any]], fallback_year: int | None, fallback_season: str | None) -> None:
        for raw in entries:
            rec = dict(raw)
            yr = _infer_entry_year(rec, fallback_year)
            if yr is not None:
                rec["year"] = yr
            if not rec.get("season") and fallback_season and fallback_season != "ALL":
                rec["season"] = fallback_season

            keys: list[tuple[Any, ...]] = []
            if isinstance(rec.get("mal_id"), int) and rec["mal_id"] > 0:
                keys.append(("mal", rec["mal_id"]))
            if isinstance(rec.get("anilist_id"), int) and rec["anilist_id"] > 0:
                keys.append(("al", rec["anilist_id"]))
            tkey = offline_db._title_key(rec.get("title") or rec.get("title_english"))
            if tkey and yr is not None:
                keys.append(("title_year", tkey, yr))
            if not keys and rec.get("id"):
                keys.append(("id", str(rec["id"])))

            matched_idx = next((key_index[k] for k in keys if k in key_index), None)
            if matched_idx is None:
                matched_idx = len(merged_records)
                merged_records.append(rec)
            else:
                existing = merged_records[matched_idx]
                for field in (
                    "mal_id",
                    "anilist_id",
                    "title",
                    "title_english",
                    "title_native",
                    "format",
                    "status",
                    "episodes",
                    "score",
                    "studio",
                    "source",
                    "genres",
                    "origin",
                    "premiered_on",
                    "isekai_type",
                    "mal_url",
                    "anilist_url",
                    "year",
                    "season",
                ):
                    if existing.get(field) in (None, "", "UNKNOWN") and rec.get(field) not in (None, "", "UNKNOWN"):
                        existing[field] = rec[field]
                if not existing.get("relations") and rec.get("relations"):
                    existing["relations"] = rec["relations"]
                existing["is_sequel"] = bool(existing.get("is_sequel") or rec.get("is_sequel"))

            for k in keys:
                key_index[k] = matched_idx

    # Prefer seasonal archives first, then yearly compilations, then master_db
    seasonal = [a for a in archives if a["season"] != "ALL"]
    yearly = [a for a in archives if a["season"] == "ALL"]
    for arc in seasonal + yearly:
        _add_batch(arc["entries"], arc["year"], arc["season"])

    if master_db:
        _add_batch(master_db.get("entries") or [], None, None)

    merged_records.sort(
        key=lambda e: (e.get("premiered_on") or "9999-99-99", (e.get("title") or "").lower(), str(e.get("id") or ""))
    )
    return merged_records


def _pick_pinned_archive(
    archives: list[dict[str, Any]],
    *,
    today: dt.date | None = None,
) -> dict[str, Any] | None:
    if not archives:
        return None
    cur_season, cur_year = gen.resolve_season(today=today)
    for arc in archives:
        if arc["year"] == cur_year and arc["season"] == cur_season:
            return arc
    seasonal = [a for a in archives if a["season"] != "ALL"]
    return seasonal[0] if seasonal else archives[0]


def render_readme_index(
    archives: list[dict[str, Any]],
    *,
    master_db: dict[str, Any] | None = None,
    today: dt.date | None = None,
    tag_name: str = "Isekai",
) -> str:
    """Render the pinned current season + year-by-year archive index block for README.md."""
    ref_today = today or dt.date.today()
    current_year = ref_today.year
    pinned = _pick_pinned_archive(archives, today=ref_today)
    show_type = tag_name.strip().lower() == "isekai"

    lines: list[str] = [
        "## Quick Navigation",
        "",
        "- **[Current Season Lineup](#current-season-lineup)**",
        "- **[Year-by-Year Archive Index](#year-by-year-index)**",
        "- **[Statistics & Boom Trends](STATS.md)**",
        "- **[Interactive Web Viewer](index.html)** *(search, sort, filter by Origin/Type, hide sequels)*",
        "",
    ]

    if master_db and master_db.get("count"):
        covered = master_db.get("seasons_covered") or []
        span = f"{covered[0]} – {covered[-1]}" if covered else "—"
        lines.append(
            f"> **Master Offline DB:** `{master_db['count']}` cumulative entries across `{len(covered)}` seasons ({span})."
        )
        lines.append("")

    lines.append("## Current Season Lineup")
    lines.append("")
    if pinned is not None:
        season_label = "Full Year" if pinned["season"] == "ALL" else pinned["season"].title()
        links: list[str] = []
        if pinned["md_rel"]:
            links.append(f"[Full Markdown]({pinned['md_rel']})")
        if pinned["json_rel"]:
            links.append(f"[JSON]({pinned['json_rel']})")
        links_str = " · ".join(links)
        lines.append(
            f"### Pinned: {season_label} {pinned['year']} ({pinned['count']} entries"
            + (f" — {links_str}" if links_str else "")
            + ")"
        )
        lines.append("")
        md_table = gen.render_markdown(
            pinned["dataset"],
            include_type_column=show_type,
            current_year=current_year,
        )
        table_lines = [ln for ln in md_table.splitlines() if ln.startswith("| ")]
        if table_lines:
            formatted = offline_db._format_release_table_badges("\n".join(table_lines))
            lines.append(formatted)
            lines.append("")
        else:
            lines.append(f"_No entries in {season_label} {pinned['year']}._")
            lines.append("")
    else:
        lines.append("_No seasonal archives generated yet. Run `python3 scripts/generate_anime_db.py` to generate one._")
        lines.append("")

    lines.append("## Year-by-Year Index")
    lines.append("")
    if archives:
        lines.append("| Year | Season | Total | New | Reverse | VRMMO | Files |")
        lines.append("| --- | --- | ---: | ---: | ---: | ---: | --- |")
        for arc in archives:
            season_display = "All Year" if arc["season"] == "ALL" else arc["season"].title()
            file_links: list[str] = []
            if arc["md_rel"]:
                file_links.append(f"[Markdown]({arc['md_rel']})")
            if arc["json_rel"]:
                file_links.append(f"[JSON]({arc['json_rel']})")
            files_cell = " · ".join(file_links) if file_links else "—"
            lines.append(
                f"| {arc['year']} | {season_display} | {arc['count']} | {arc['new_count']} | "
                f"{arc['reverse_count']} | {arc['vrmmo_count']} | {files_cell} |"
            )
        lines.append("")
    else:
        lines.append("_No seasonal or yearly JSON/Markdown archives found under `dist/`._")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def merge_readme_index(existing_readme: str, index_block: str) -> str:
    """Insert or replace the auto-generated index block inside README.md."""
    wrapped = f"{AUTO_INDEX_START}\n{index_block.rstrip()}\n{AUTO_INDEX_END}"
    if AUTO_INDEX_START in existing_readme and AUTO_INDEX_END in existing_readme:
        pattern = re.compile(
            rf"{re.escape(AUTO_INDEX_START)}.*?{re.escape(AUTO_INDEX_END)}",
            re.DOTALL,
        )
        return pattern.sub(wrapped, existing_readme, count=1)

    anchor = "\n---\n\n## Why This Exists"
    if anchor in existing_readme:
        return existing_readme.replace(anchor, f"\n---\n\n{wrapped}{anchor}", 1)
    return f"{existing_readme.rstrip()}\n\n{wrapped}\n"


def render_stats_markdown(
    entries: list[dict[str, Any]],
    *,
    generated_at: str | None = None,
    tag_name: str = "Isekai",
) -> str:
    """Render STATS.md aggregating releases per year, post-2012 boom, JP vs CN growth, studios, and decades."""
    timestamp = generated_at or dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    total = len(entries)
    type_counts = Counter((e.get("isekai_type") or "standard") for e in entries)
    origin_counts = Counter((e.get("origin") or "Unknown").strip().upper() or "Unknown" for e in entries)

    by_year: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for e in entries:
        yr = _infer_entry_year(e)
        if yr is not None:
            by_year[yr].append(e)

    years_sorted = sorted(by_year.keys())
    year_span = f"{years_sorted[0]}–{years_sorted[-1]}" if years_sorted else "—"

    pre_2012_years = [y for y in years_sorted if y < 2012]
    post_2012_years = [y for y in years_sorted if y >= 2012]
    pre_2012_count = sum(len(by_year[y]) for y in pre_2012_years)
    post_2012_count = sum(len(by_year[y]) for y in post_2012_years)
    pre_avg = (pre_2012_count / len(pre_2012_years)) if pre_2012_years else 0.0
    post_avg = (post_2012_count / len(post_2012_years)) if post_2012_years else 0.0
    post_share = (100.0 * post_2012_count / total) if total else 0.0

    lines: list[str] = [
        f"# {tag_name} Archive Statistics",
        "",
        f"- **Unique Entries Analyzed:** {total}",
        f"- **Years Covered:** {year_span} ({len(years_sorted)} years)",
        f"- **Types:** Standard ({type_counts.get('standard', 0)}) · "
        f"Reverse Isekai ({type_counts.get('reverse', 0)}) · "
        f"VRMMO ({type_counts.get('vrmmo_trapped', 0)})",
        f"- **Origins:** JP ({origin_counts.get('JP', 0)}) · CN ({origin_counts.get('CN', 0)}) · "
        f"Other/Unknown ({total - origin_counts.get('JP', 0) - origin_counts.get('CN', 0)})",
        f"- **Generated (UTC):** `{timestamp}`",
        "",
        "---",
        "",
        "## Isekai Releases per Year (Post-2012 Boom)",
        "",
        f"- **Pre-2012 (< 2012):** {pre_2012_count} entries across {len(pre_2012_years)} years "
        f"(avg **{pre_avg:.1f}**/year)",
        f"- **Post-2012 (2012+):** {post_2012_count} entries across {len(post_2012_years)} years "
        f"(avg **{post_avg:.1f}**/year — **{post_share:.1f}%** of tracked catalog)",
        "",
    ]

    if years_sorted:
        max_year_count = max(len(by_year[y]) for y in years_sorted) or 1
        lines.append("| Year | Era | Total | Standard | Reverse | VRMMO | Volume |")
        lines.append("| --- | --- | ---: | ---: | ---: | ---: | --- |")
        for y in years_sorted:
            yr_entries = by_year[y]
            era = "2012+ Boom" if y >= 2012 else "Pre-2012"
            tc = Counter((e.get("isekai_type") or "standard") for e in yr_entries)
            bar_len = max(1, round(16 * len(yr_entries) / max_year_count))
            bar = "█" * bar_len
            lines.append(
                f"| {y} | {era} | {len(yr_entries)} | {tc.get('standard', 0)} | "
                f"{tc.get('reverse', 0)} | {tc.get('vrmmo_trapped', 0)} | `{bar}` |"
            )
        lines.append("")
    else:
        lines.append("_No yearly release data available._")
        lines.append("")

    # JP vs CN Growth
    lines.extend(["---", "", "## JP vs. CN Growth", ""])
    if years_sorted:
        pre2020_cn = sum(
            1 for y in years_sorted if y < 2020 for e in by_year[y] if (e.get("origin") or "").upper() == "CN"
        )
        post2020_cn = sum(
            1 for y in years_sorted if y >= 2020 for e in by_year[y] if (e.get("origin") or "").upper() == "CN"
        )
        lines.append(
            f"- **CN Donghua Growth:** {pre2020_cn} entries before 2020 vs. **{post2020_cn}** entries in 2020+."
        )
        lines.append("")
        lines.append("| Year | Total | JP | CN | Other / Unknown | CN Share |")
        lines.append("| --- | ---: | ---: | ---: | ---: | ---: |")
        for y in years_sorted:
            yr_entries = by_year[y]
            oc = Counter((e.get("origin") or "").strip().upper() or "UNKNOWN" for e in yr_entries)
            jp = oc.get("JP", 0)
            cn = oc.get("CN", 0)
            other = len(yr_entries) - jp - cn
            cn_share = f"{(100.0 * cn / len(yr_entries)):.1f}%" if yr_entries else "0.0%"
            lines.append(f"| {y} | {len(yr_entries)} | {jp} | {cn} | {other} | {cn_share} |")
        lines.append("")
    else:
        lines.append("_No origin data available._")
        lines.append("")

    # Top Isekai-Producing Studios
    lines.extend(["---", "", "## Top Isekai-Producing Studios", ""])
    studio_entries: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for e in entries:
        raw_studio = (e.get("studio") or "").strip()
        if not raw_studio or raw_studio == "—":
            continue
        for studio in {s.strip() for s in raw_studio.split(",") if s.strip()}:
            studio_entries[studio].append(e)

    if studio_entries:
        ranked_studios = sorted(
            studio_entries.items(),
            key=lambda kv: (-len(kv[1]), kv[0].lower()),
        )[:15]
        lines.append("| Rank | Studio | Entries | Avg Score | Highest-Rated Title |")
        lines.append("| ---: | --- | ---: | ---: | --- |")
        for idx, (studio, s_list) in enumerate(ranked_studios, start=1):
            scored = [e for e in s_list if isinstance(e.get("score"), (int, float))]
            avg_score = f"{sum(float(e['score']) for e in scored) / len(scored):.2f}" if scored else "—"
            if scored:
                best = max(scored, key=lambda e: float(e["score"]))
                best_title = (best.get("title_english") or best.get("title") or "Untitled").replace("|", "\\|")
                best_str = f"{best_title} ({float(best['score']):.2f})"
            else:
                best_str = "—"
            studio_str = studio.replace("|", "\\|")
            lines.append(f"| {idx} | {studio_str} | {len(s_list)} | {avg_score} | {best_str} |")
        lines.append("")
    else:
        lines.append("_No studio metadata available._")
        lines.append("")

    # Highest-Rated Entries per Decade
    lines.extend(["---", "", "## Highest-Rated Entries per Decade", ""])
    by_decade: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for e in entries:
        yr = _infer_entry_year(e)
        if yr is not None and isinstance(e.get("score"), (int, float)):
            by_decade[(yr // 10) * 10].append(e)

    if by_decade:
        for decade in sorted(by_decade.keys(), reverse=True):
            top_entries = sorted(
                by_decade[decade],
                key=lambda e: (-float(e["score"]), (e.get("title") or "").lower()),
            )[:5]
            lines.append(f"### {decade}s")
            lines.append("")
            lines.append("| Rank | Title | Year | Type | Format | Score | Studio |")
            lines.append("| ---: | --- | ---: | --- | --- | ---: | --- |")
            for idx, e in enumerate(top_entries, start=1):
                title = (e.get("title_english") or e.get("title") or "Untitled").replace("|", "\\|")
                url = e.get("mal_url") or e.get("anilist_url") or ""
                title_cell = f"[{title}]({url})" if url else title
                yr = _infer_entry_year(e) or "—"
                itype = _TYPE_DISPLAY.get(e.get("isekai_type") or "standard", "Standard")
                fmt = e.get("format") or "—"
                score_str = f"{float(e['score']):.2f}"
                studio = (e.get("studio") or "—").replace("|", "\\|")
                lines.append(f"| {idx} | {title_cell} | {yr} | {itype} | {fmt} | {score_str} | {studio} |")
            lines.append("")
    else:
        lines.append("_No scored entries available._")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def _stats_equal_ignoring_timestamp(existing_text: str, new_text: str) -> bool:
    strip_ts = lambda txt: re.sub(r"^- \*\*Generated \(UTC\):\*\* `[^`]*`$", "", txt, flags=re.MULTILINE)
    return strip_ts(existing_text) == strip_ts(new_text)


def build_archives_manifest(
    archives: list[dict[str, Any]],
    *,
    master_db_rel: str | None = None,
    tag_name: str = "Isekai",
) -> dict[str, Any]:
    """Build manifest JSON consumed by the static HTML/JS viewer."""
    return {
        "tag": tag_name,
        "master_db": master_db_rel,
        "archives": [
            {
                "year": a["year"],
                "season": a["season"],
                "slug": a["slug"],
                "count": a["count"],
                "path": a["json_rel"],
            }
            for a in archives
        ],
    }


def update_all_docs(
    *,
    repo_root: Path = Path("."),
    dist_dir: Path | None = None,
    db_path: Path | None = None,
    readme_path: Path | None = None,
    stats_path: Path | None = None,
    manifest_path: Path | None = None,
    today: dt.date | None = None,
) -> dict[str, Path]:
    """Regenerate README.md index, STATS.md, and archives-manifest.json if content changed."""
    cfg = offline_db.load_config(repo_root / "config.json" if (repo_root / "config.json").exists() else None)
    tag_name, _, tag_slug = gen.resolve_tag_filter(cfg.get("tag"), cfg.get("mal_genre_id"))
    db_dir = repo_root / str(cfg.get("database_dir") or "data")
    db_name = str(cfg.get("database_name") or f"{tag_slug}-offline-database")

    resolved_dist = dist_dir or (repo_root / "dist")
    resolved_db = db_path or (db_dir / f"{db_name}.json")
    resolved_readme = readme_path or (repo_root / "README.md")
    resolved_stats = stats_path or (repo_root / "STATS.md")
    resolved_manifest = manifest_path or (db_dir / "archives-manifest.json")

    archives = discover_archives(resolved_dist, tag_slug=tag_slug, repo_root=repo_root)
    master_db = offline_db.load_master_db(resolved_db) if resolved_db.exists() else None
    unique_entries = aggregate_unique_entries(archives, master_db)

    updated: dict[str, Path] = {}

    if resolved_readme.exists():
        existing_readme = resolved_readme.read_text(encoding="utf-8")
    else:
        existing_readme = f"# {tag_name} Archive\n"
    index_block = render_readme_index(archives, master_db=master_db, today=today, tag_name=tag_name)
    new_readme = merge_readme_index(existing_readme, index_block)
    if not (resolved_readme.exists() and existing_readme == new_readme):
        offline_db.atomic_write_text(resolved_readme, new_readme)
        updated["readme"] = resolved_readme

    gen_ts = (master_db or {}).get("generated_at") or next(
        (a["generated_at"] for a in archives if a.get("generated_at")), None
    )
    new_stats = render_stats_markdown(unique_entries, generated_at=gen_ts, tag_name=tag_name)
    if not (
        resolved_stats.exists()
        and _stats_equal_ignoring_timestamp(resolved_stats.read_text(encoding="utf-8"), new_stats)
    ):
        offline_db.atomic_write_text(resolved_stats, new_stats)
        updated["stats"] = resolved_stats

    try:
        master_rel = resolved_db.relative_to(repo_root).as_posix() if resolved_db.exists() else None
    except ValueError:
        master_rel = resolved_db.as_posix() if resolved_db.exists() else None
    manifest = build_archives_manifest(archives, master_db_rel=master_rel, tag_name=tag_name)
    manifest_text = json.dumps(manifest, indent=2, ensure_ascii=False) + "\n"
    if not (resolved_manifest.exists() and resolved_manifest.read_text(encoding="utf-8") == manifest_text):
        offline_db.atomic_write_text(resolved_manifest, manifest_text)
        updated["manifest"] = resolved_manifest

    return updated


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Auto-generate README.md index, STATS.md, and web manifest.")
    parser.add_argument("--repo-root", type=Path, default=Path("."), help="Repository root directory.")
    args = parser.parse_args(argv)
    updated = update_all_docs(repo_root=args.repo_root.resolve())
    if updated:
        for name, path in updated.items():
            print(f"Updated {name}: {path}")
    else:
        print("Docs up to date (no changes).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
