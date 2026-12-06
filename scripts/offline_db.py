#!/usr/bin/env python3
"""Master offline anime database builder (.json, .jsonl, .sqlite) and config loader."""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import sqlite3
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any
import urllib.parse

SCHEMA_VERSION = 1
SEASON_ORDER = ("WINTER", "SPRING", "SUMMER", "FALL")
_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")

_RELATION_BADGE_COLORS = {
    "PREQUEL": "blue",
    "SEQUEL": "purple",
    "SPIN_OFF": "orange",
    "SIDE_STORY": "yellow",
    "PARENT": "teal",
    "ALTERNATIVE": "blueviolet",
}
_TYPE_BADGE_COLORS = {
    "Standard": "slate",
    "Reverse Isekai": "purple",
    "VRMMO": "orange",
}


def atomic_write_text(path: Path, content: str) -> None:
    """Atomically write UTF-8 text to path via a temporary file and os.replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".tmp-", suffix=path.suffix or ".tmp", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
            fh.write(content)
        os.replace(tmp_path, path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def load_overrides(overrides_path: Path | None = None) -> dict[str, dict[str, Any]]:
    """Load curated overrides.json (force_include, force_exclude, type_overrides)."""
    empty: dict[str, dict[str, Any]] = {
        "force_include": {},
        "force_exclude": {},
        "type_overrides": {},
    }
    target: Path | None = None
    if overrides_path is not None:
        if not overrides_path.exists():
            raise FileNotFoundError(f"Overrides file not found: {overrides_path}")
        target = overrides_path
    else:
        for candidate in (Path("overrides.json"), Path(__file__).resolve().parent.parent / "overrides.json"):
            if candidate.exists():
                target = candidate
                break
    if target is None:
        return empty

    raw = json.loads(target.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"Overrides file must contain a JSON object: {target}")

    out: dict[str, dict[str, Any]] = {}
    for section in ("force_include", "force_exclude", "type_overrides"):
        sec_val = raw.get(section) or {}
        if not isinstance(sec_val, dict):
            raise ValueError(f"Overrides section '{section}' must be a JSON object: {target}")
        out[section] = {str(k).strip(): v for k, v in sec_val.items() if str(k).strip()}
    return out


def _title_key(title: str | None) -> str:
    if not title:
        return ""
    return _NON_ALNUM_RE.sub(" ", title.lower()).strip()


def load_config(config_path: Path | None = None) -> dict[str, Any]:
    """Load JSON config from config_path, or repo-root config.json if present."""
    if config_path is not None:
        if not config_path.exists():
            raise FileNotFoundError(f"Config file not found: {config_path}")
        raw = json.loads(config_path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError(f"Config file must contain a JSON object: {config_path}")
        return raw

    candidates = [
        Path("config.json"),
        Path(__file__).resolve().parent.parent / "config.json",
    ]
    for candidate in candidates:
        if candidate.exists():
            raw = json.loads(candidate.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raise ValueError(f"Config file must contain a JSON object: {candidate}")
            return raw
    return {}


def empty_master_db(tag: str = "", tag_slug: str = "") -> dict[str, Any]:
    """Return an empty master offline database envelope."""
    return {
        "schema_version": SCHEMA_VERSION,
        "tag": tag,
        "tag_slug": tag_slug,
        "generated_at": None,
        "sources": [],
        "seasons_covered": [],
        "count": 0,
        "entries": [],
    }


def load_master_db(json_path: Path) -> dict[str, Any]:
    """Load an existing master offline database JSON file, or return an empty envelope."""
    if not json_path.exists():
        return empty_master_db()
    raw = json.loads(json_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"Master database must contain a JSON object: {json_path}")
    entries = raw.get("entries")
    if entries is None:
        entries = raw.get("data") or []
    return {
        "schema_version": int(raw.get("schema_version") or SCHEMA_VERSION),
        "tag": raw.get("tag") or "",
        "tag_slug": raw.get("tag_slug") or "",
        "generated_at": raw.get("generated_at"),
        "sources": list(raw.get("sources") or []),
        "seasons_covered": list(raw.get("seasons_covered") or []),
        "count": len(entries),
        "entries": list(entries),
    }


def _season_sort_key(label: str) -> tuple[int, int, str]:
    parts = label.strip().upper().split()
    if len(parts) == 2 and parts[0] in SEASON_ORDER and parts[1].isdigit():
        return (int(parts[1]), SEASON_ORDER.index(parts[0]), label)
    return (9999, 99, label)


def _infer_year(entry: dict[str, Any], fallback_year: int | None) -> int | None:
    if isinstance(entry.get("year"), int):
        return entry["year"]
    premiered = entry.get("premiered_on") or ""
    if len(premiered) >= 4 and premiered[:4].isdigit():
        return int(premiered[:4])
    return fallback_year


def _entry_match_keys(entry: dict[str, Any]) -> list[tuple[Any, ...]]:
    keys: list[tuple[Any, ...]] = []
    mal_id = entry.get("mal_id")
    if isinstance(mal_id, int) and mal_id > 0:
        keys.append(("mal", mal_id))
    al_id = entry.get("anilist_id")
    if isinstance(al_id, int) and al_id > 0:
        keys.append(("al", al_id))
    year = _infer_year(entry, None)
    for title_field in (entry.get("title"), entry.get("title_english")):
        tkey = _title_key(title_field)
        if tkey and year is not None:
            keys.append(("title_year", tkey, year))
    if not keys and entry.get("id"):
        keys.append(("id", str(entry["id"])))
    return keys


def _merge_relations(
    existing_rels: list[dict[str, Any]],
    incoming_rels: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    merged: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for rel in list(existing_rels or []) + list(incoming_rels or []):
        key = (
            rel.get("relation_type"),
            rel.get("mal_id"),
            rel.get("anilist_id"),
            (rel.get("title") or "").strip().lower(),
        )
        if key in seen:
            continue
        seen.add(key)
        merged.append(dict(rel))
    return merged


def _prepare_entry(
    entry: dict[str, Any],
    *,
    fallback_season: str | None,
    fallback_year: int | None,
) -> dict[str, Any]:
    out = dict(entry)
    entry_season = out.get("season")
    if isinstance(entry_season, str):
        entry_season = entry_season.strip().upper() or None
    else:
        entry_season = None

    entry_year = _infer_year(out, fallback_year)
    seasons: set[str] = {str(s).strip().upper() for s in (out.get("seasons") or []) if str(s).strip()}
    if entry_season and entry_season != "ALL" and entry_year is not None:
        seasons.add(f"{entry_season} {entry_year}")
    elif fallback_season and fallback_season.upper() != "ALL" and fallback_year is not None:
        seasons.add(f"{fallback_season.upper()} {fallback_year}")

    if entry_season and entry_season != "ALL":
        out["season"] = entry_season
    elif fallback_season and fallback_season.upper() != "ALL":
        out["season"] = fallback_season.upper()
    else:
        out.pop("season", None)

    if entry_year is not None:
        out["year"] = entry_year
    out["seasons"] = sorted(seasons, key=_season_sort_key) if seasons else []
    out["discovered_via"] = sorted(set(out.get("discovered_via") or []))
    out["relations"] = _merge_relations([], out.get("relations") or [])
    out["is_sequel"] = bool(
        out.get("is_sequel") or any(rel.get("relation_type") == "PREQUEL" for rel in out["relations"])
    )
    return out


def _merge_db_records(existing: dict[str, Any], incoming: dict[str, Any]) -> dict[str, Any]:
    merged = dict(existing)
    mal_id = incoming.get("mal_id") or existing.get("mal_id")
    anilist_id = incoming.get("anilist_id") or existing.get("anilist_id")
    merged["mal_id"] = mal_id
    merged["anilist_id"] = anilist_id
    if mal_id:
        merged["id"] = f"mal-{mal_id}"
    elif anilist_id:
        merged["id"] = f"al-{anilist_id}"
    else:
        merged["id"] = incoming.get("id") or existing.get("id") or ""

    scalar_fields = (
        "title",
        "title_english",
        "title_native",
        "status",
        "episodes",
        "score",
        "studio",
        "source",
        "genres",
        "origin",
        "premiered_on",
        "broadcast_day",
        "synopsis",
        "cover_url",
        "mal_url",
        "anilist_url",
        "isekai_type",
    )
    for field in scalar_fields:
        val = incoming.get(field)
        if val not in (None, ""):
            merged[field] = val

    inc_fmt = incoming.get("format")
    if inc_fmt not in (None, "", "UNKNOWN"):
        merged["format"] = inc_fmt
    elif not merged.get("format"):
        merged["format"] = inc_fmt or "UNKNOWN"

    # Refresh or clear airing countdown when status changes (e.g. RELEASING -> FINISHED)
    if incoming.get("status") == "FINISHED":
        merged["next_airing_at"] = None
        merged["next_episode"] = None
    else:
        if incoming.get("next_airing_at") is not None:
            merged["next_airing_at"] = incoming["next_airing_at"]
        if incoming.get("next_episode") is not None:
            merged["next_episode"] = incoming["next_episode"]

    merged["discovered_via"] = sorted(
        set(existing.get("discovered_via") or []) | set(incoming.get("discovered_via") or [])
    )
    merged["relations"] = _merge_relations(existing.get("relations") or [], incoming.get("relations") or [])
    merged["is_sequel"] = bool(
        existing.get("is_sequel")
        or incoming.get("is_sequel")
        or any(rel.get("relation_type") == "PREQUEL" for rel in merged["relations"])
    )

    seasons_union = set(existing.get("seasons") or []) | set(incoming.get("seasons") or [])
    merged["seasons"] = sorted(seasons_union, key=_season_sort_key)

    if not merged.get("season") and incoming.get("season"):
        merged["season"] = incoming["season"]
    if not merged.get("year") and incoming.get("year") is not None:
        merged["year"] = incoming["year"]
    elif merged.get("seasons"):
        first = merged["seasons"][0].split()
        if len(first) == 2 and first[1].isdigit():
            merged["season"] = first[0]
            merged["year"] = int(first[1])

    return merged


def upsert_entries(
    master_db: dict[str, Any],
    new_entries: list[dict[str, Any]],
    *,
    tag: str,
    tag_slug: str,
    sources: list[str],
    season: str | None = None,
    year: int | None = None,
    generated_at: str | None = None,
) -> dict[str, Any]:
    """Upsert seasonal/yearly entries into master_db with deterministic ordering."""
    records: list[dict[str, Any]] = [
        _prepare_entry(e, fallback_season=None, fallback_year=None)
        for e in (master_db.get("entries") or [])
    ]
    key_index: dict[tuple[Any, ...], int] = {}

    for idx, rec in enumerate(records):
        for k in _entry_match_keys(rec):
            key_index.setdefault(k, idx)

    for raw in new_entries:
        incoming = _prepare_entry(raw, fallback_season=season, fallback_year=year)
        keys = _entry_match_keys(incoming)
        matched_idx = next((key_index[k] for k in keys if k in key_index), None)

        if matched_idx is None:
            matched_idx = len(records)
            records.append(incoming)
        else:
            records[matched_idx] = _merge_db_records(records[matched_idx], incoming)

        for k in _entry_match_keys(records[matched_idx]):
            key_index[k] = matched_idx

    records.sort(
        key=lambda e: (
            e.get("premiered_on") or "9999-99-99",
            (e.get("title") or "").lower(),
            str(e.get("id") or ""),
        )
    )

    covered: set[str] = {str(s).strip().upper() for s in (master_db.get("seasons_covered") or []) if str(s).strip()}
    for rec in records:
        covered.update(rec.get("seasons") or [])
    if season and season.upper() != "ALL" and year is not None:
        covered.add(f"{season.upper()} {year}")
    elif season and season.upper() == "ALL" and year is not None:
        for s in SEASON_ORDER:
            covered.add(f"{s} {year}")

    merged_sources = sorted(set(master_db.get("sources") or []) | set(sources))
    sorted_covered = sorted(covered, key=_season_sort_key)

    unchanged = (
        bool(master_db.get("generated_at"))
        and master_db.get("schema_version") == SCHEMA_VERSION
        and (master_db.get("tag") or "") == tag
        and (master_db.get("tag_slug") or "") == tag_slug
        and (master_db.get("sources") or []) == merged_sources
        and (master_db.get("seasons_covered") or []) == sorted_covered
        and (master_db.get("entries") or []) == records
    )
    timestamp = (
        master_db["generated_at"]
        if unchanged
        else (generated_at or dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    )

    return {
        "schema_version": SCHEMA_VERSION,
        "tag": tag,
        "tag_slug": tag_slug,
        "generated_at": timestamp,
        "sources": merged_sources,
        "seasons_covered": sorted_covered,
        "count": len(records),
        "entries": records,
    }


def _json_equal_ignoring_timestamp(existing_text: str, new_data: dict[str, Any]) -> bool:
    try:
        existing_data = json.loads(existing_text)
    except (json.JSONDecodeError, TypeError):
        return False
    if not isinstance(existing_data, dict):
        return False
    a = {k: v for k, v in existing_data.items() if k != "generated_at"}
    b = {k: v for k, v in new_data.items() if k != "generated_at"}
    return a == b


def write_master_db(db: dict[str, Any], db_dir: Path, db_name: str) -> dict[str, Path]:
    """Write <db_name>.json and <db_name>.jsonl into db_dir atomically, skipping no-op writes."""
    db_dir.mkdir(parents=True, exist_ok=True)
    json_path = db_dir / f"{db_name}.json"
    jsonl_path = db_dir / f"{db_name}.jsonl"

    json_text = json.dumps(db, indent=2, ensure_ascii=False) + "\n"
    if not (json_path.exists() and _json_equal_ignoring_timestamp(json_path.read_text(encoding="utf-8"), db)):
        atomic_write_text(json_path, json_text)

    jsonl_text = "".join(
        json.dumps(entry, ensure_ascii=False, separators=(",", ":")) + "\n"
        for entry in (db.get("entries") or [])
    )
    if not (jsonl_path.exists() and jsonl_path.read_text(encoding="utf-8") == jsonl_text):
        atomic_write_text(jsonl_path, jsonl_text)

    return {"json": json_path, "jsonl": jsonl_path}


def export_sqlite(db: dict[str, Any], sqlite_path: Path) -> Path:
    """Export master_db into a fresh indexed SQLite database (with FTS5 when supported)."""
    sqlite_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".tmp-", suffix=".sqlite", dir=str(sqlite_path.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)

    try:
        conn = sqlite3.connect(str(tmp_path))
        try:
            conn.executescript(
                """
                CREATE TABLE metadata (
                    key TEXT PRIMARY KEY,
                    value TEXT
                );
                CREATE TABLE anime (
                    id TEXT PRIMARY KEY,
                    mal_id INTEGER,
                    anilist_id INTEGER,
                    title TEXT NOT NULL,
                    title_english TEXT,
                    title_native TEXT,
                    format TEXT,
                    status TEXT,
                    episodes INTEGER,
                    score REAL,
                    studio TEXT,
                    source TEXT,
                    genres TEXT,
                    origin TEXT,
                    season TEXT,
                    year INTEGER,
                    seasons_json TEXT,
                    premiered_on TEXT,
                    broadcast_day TEXT,
                    next_airing_at TEXT,
                    next_episode INTEGER,
                    isekai_type TEXT,
                    is_sequel INTEGER NOT NULL DEFAULT 0,
                    synopsis TEXT,
                    cover_url TEXT,
                    mal_url TEXT,
                    anilist_url TEXT,
                    relations_json TEXT,
                    discovered_via_json TEXT
                );
                CREATE INDEX idx_anime_mal_id ON anime(mal_id);
                CREATE INDEX idx_anime_anilist_id ON anime(anilist_id);
                CREATE INDEX idx_anime_year_season ON anime(year, season);
                CREATE INDEX idx_anime_format ON anime(format);
                CREATE INDEX idx_anime_score ON anime(score);
                CREATE INDEX idx_anime_isekai_type ON anime(isekai_type);
                """
            )

            meta_rows = [
                ("schema_version", str(db.get("schema_version") or SCHEMA_VERSION)),
                ("tag", str(db.get("tag") or "")),
                ("tag_slug", str(db.get("tag_slug") or "")),
                ("generated_at", str(db.get("generated_at") or "")),
                ("sources", json.dumps(db.get("sources") or [], ensure_ascii=False)),
                ("seasons_covered", json.dumps(db.get("seasons_covered") or [], ensure_ascii=False)),
                ("count", str(db.get("count") or 0)),
            ]
            conn.executemany("INSERT INTO metadata (key, value) VALUES (?, ?)", meta_rows)

            entries = db.get("entries") or []
            anime_rows = [
                (
                    str(e.get("id") or ""),
                    e.get("mal_id"),
                    e.get("anilist_id"),
                    e.get("title") or "",
                    e.get("title_english") or "",
                    e.get("title_native") or "",
                    e.get("format") or "",
                    e.get("status") or "",
                    e.get("episodes"),
                    e.get("score"),
                    e.get("studio") or "",
                    e.get("source") or "",
                    e.get("genres") or "",
                    e.get("origin") or "",
                    e.get("season") or "",
                    e.get("year"),
                    json.dumps(e.get("seasons") or [], ensure_ascii=False),
                    e.get("premiered_on") or "",
                    e.get("broadcast_day") or "",
                    e.get("next_airing_at") or "",
                    e.get("next_episode"),
                    e.get("isekai_type") or "",
                    1 if e.get("is_sequel") else 0,
                    e.get("synopsis") or "",
                    e.get("cover_url") or "",
                    e.get("mal_url") or "",
                    e.get("anilist_url") or "",
                    json.dumps(e.get("relations") or [], ensure_ascii=False),
                    json.dumps(e.get("discovered_via") or [], ensure_ascii=False),
                )
                for e in entries
            ]
            conn.executemany(
                """
                INSERT INTO anime (
                    id, mal_id, anilist_id, title, title_english, title_native,
                    format, status, episodes, score, studio, source, genres, origin,
                    season, year, seasons_json, premiered_on, broadcast_day,
                    next_airing_at, next_episode, isekai_type, is_sequel,
                    synopsis, cover_url, mal_url, anilist_url,
                    relations_json, discovered_via_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                anime_rows,
            )

            try:
                conn.execute(
                    """
                    CREATE VIRTUAL TABLE anime_fts USING fts5(
                        id UNINDEXED,
                        title,
                        title_english,
                        title_native,
                        studio,
                        genres,
                        synopsis
                    )
                    """
                )
                conn.execute(
                    """
                    INSERT INTO anime_fts (id, title, title_english, title_native, studio, genres, synopsis)
                    SELECT id, title, title_english, title_native, studio, genres, synopsis FROM anime
                    """
                )
            except sqlite3.OperationalError:
                pass

            conn.commit()
        finally:
            conn.close()

        os.replace(tmp_path, sqlite_path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise

    return sqlite_path


def _md_sort_key(path: Path) -> tuple[int, int, str]:
    name = path.stem
    parts = name.rsplit("-", 2)
    season_idx = {s.lower(): i for i, s in enumerate(SEASON_ORDER)}
    if len(parts) == 3 and parts[1] in season_idx and parts[2].isdigit():
        return (int(parts[2]), season_idx[parts[1]], str(path))
    if len(parts) >= 2 and parts[-1].isdigit():
        return (int(parts[-1]), 99, str(path))
    return (9999, 99, str(path))


def _format_release_table_badges(text: str) -> str:
    """Convert Type, Score, and Related Markdown table columns into shields.io badges by header name."""
    out: list[str] = []
    col_map: dict[str, int] = {}

    for line in text.splitlines():
        if line.startswith("| ") and "| Title |" in line:
            headers = [h.strip() for h in line.strip("| ").split(" | ")]
            col_map = {name: idx for idx, name in enumerate(headers)}
            out.append(line)
            continue

        if col_map and line.startswith("| ") and not line.startswith("| --- |"):
            parts = line.split(" | ")
            if len(parts) >= len(col_map):
                type_idx = col_map.get("Type")
                if type_idx is not None:
                    type_col = parts[type_idx].strip()
                    tc = _TYPE_BADGE_COLORS.get(type_col, "slate")
                    parts[type_idx] = (
                        f"![{type_col}](https://img.shields.io/badge/{urllib.parse.quote(type_col)}-{tc}?style=for-the-badge)"
                    )

                score_idx = col_map.get("Score")
                if score_idx is not None:
                    score_col = parts[score_idx].strip()
                    if score_col and score_col != "—":
                        try:
                            val = float(score_col)
                            sc = "brightgreen" if val >= 7.5 else ("yellow" if val >= 6.0 else "red")
                            score_label = f"{val:.2f}"
                        except ValueError:
                            sc = "lightgrey"
                            score_label = score_col
                        parts[score_idx] = (
                            f"![{score_label}](https://img.shields.io/badge/{urllib.parse.quote(score_label)}-{sc}?style=for-the-badge)"
                        )

                rel_idx = col_map.get("Related")
                if rel_idx is not None:
                    rel_col = parts[rel_idx].strip()
                    if rel_col == "New Anime":
                        parts[rel_idx] = (
                            "![New Anime](https://img.shields.io/badge/New%20Anime-brightgreen?style=for-the-badge)"
                        )
                    else:
                        counts = Counter(
                            item.split(":", 1)[0].strip() for item in rel_col.split("<br>") if ":" in item
                        )
                        badges = []
                        for rtype, cnt in counts.items():
                            c = _RELATION_BADGE_COLORS.get(rtype, "informational")
                            label = urllib.parse.quote(rtype.replace("_", " "))
                            badges.append(
                                f"![{rtype}-{cnt}](https://img.shields.io/badge/{label}-{cnt}-{c}?style=for-the-badge)"
                            )
                        if badges:
                            parts[rel_idx] = " ".join(badges)

                line = " | ".join(parts)

        out.append(line)

    return "\n".join(out)


def _wrap_table_details(md_text: str) -> str:
    lines = md_text.splitlines()
    table_start = next((i for i, l in enumerate(lines) if l.startswith("| Cover |")), None)
    if table_start is None:
        return md_text
    before = "\n".join(lines[:table_start]).rstrip()
    table = "\n".join(lines[table_start:]).strip()
    return f"{before}\n\n<details>\n<summary>View Table</summary>\n\n{table}\n\n</details>"


def build_release_notes(
    md_paths: list[Path],
    *,
    year_mode: bool = False,
    max_chars: int = 120000,
) -> str:
    """Assemble GitHub Release notes Markdown from generated .md files."""
    sorted_paths = sorted(md_paths, key=_md_sort_key)
    seasonal = [
        p for p in sorted_paths if any(f"-{s}-" in p.name for s in ("winter", "spring", "summer", "fall"))
    ]
    if year_mode and seasonal:
        sorted_paths = seasonal

    sections: list[str] = []
    for path in sorted_paths:
        txt = path.read_text(encoding="utf-8")
        if "Total entries: 0" not in txt:
            sections.append(_format_release_table_badges(txt))

    if not sections and sorted_paths:
        sections.append(_format_release_table_badges(sorted_paths[0].read_text(encoding="utf-8")))

    if len(sections) > 1:
        sections = [_wrap_table_details(sec) for sec in sections]

    body = "\n\n---\n\n".join(sections)
    if len(body) > max_chars:
        cutoff = max(0, max_chars - 500)
        body = (
            body[:cutoff]
            + "\n\n*(Truncated due to GitHub Release body size limit — see attached `.md` assets for full tables.)*"
        )
    return (body + "\n") if body else ""


def _cli(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Offline anime database utilities.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    rn = sub.add_parser("release-notes", help="Build GitHub Release body Markdown from .md assets.")
    rn.add_argument("input_dir", type=Path, help="Directory containing generated .md files.")
    rn.add_argument("output_file", type=Path, help="Output Markdown file path.")
    rn.add_argument("--year-mode", action="store_true", help="Prefer seasonal tables over yearly totals.")

    sq = sub.add_parser("export-sqlite", help="Convert master .json database into .sqlite.")
    sq.add_argument("json_path", type=Path, help="Path to master <db_name>.json file.")
    sq.add_argument("sqlite_path", type=Path, help="Output .sqlite path.")

    args = parser.parse_args(argv)
    if args.cmd == "release-notes":
        md_paths = list(args.input_dir.glob("*.md"))
        if not md_paths:
            return 0
        body = build_release_notes(md_paths, year_mode=args.year_mode)
        args.output_file.parent.mkdir(parents=True, exist_ok=True)
        args.output_file.write_text(body, encoding="utf-8")
        return 0

    if args.cmd == "export-sqlite":
        db = load_master_db(args.json_path)
        out = export_sqlite(db, args.sqlite_path)
        print(f"Exported SQLite database ({db['count']} entries) to {out}")
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(_cli())

