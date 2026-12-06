# isekai-darudere

[![Status: Under Construction](https://img.shields.io/badge/Status-Under%20Construction-F59E0B?style=for-the-badge)](#year-by-year-index)
[![Python: 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)](#cli-usage)
[![Dependencies: Zero](https://img.shields.io/badge/Dependencies-Stdlib%20Only-10B981?style=for-the-badge)](#cli-usage)
[![APIs: MAL & AniList](https://img.shields.io/badge/Sources-MAL%20%2F%20Jikan%20%2B%20AniList-2E51A2?style=for-the-badge)](#how-it-works)
[![Releases: GitHub Releases](https://img.shields.io/badge/Distribution-GitHub%20Releases%20%2B%20Data-181717?style=for-the-badge&logo=github&logoColor=white)](#offline-database-formats)
[![Code License: MIT](https://img.shields.io/badge/Code-MIT-yellow.svg?style=for-the-badge)](LICENSE)
[![Data License: CC BY 4.0](https://img.shields.io/badge/Data-CC%20BY%204.0-lightgrey.svg?style=for-the-badge)](DATA_LICENSE)

> [!WARNING]
> **🚧 UNDER CONSTRUCTION — WORK IN PROGRESS 🚧**
>
> The seasonal generator, offline database schema, and static viewer ([`index.html`](index.html)) are live, **but full historical archive backfills (such as `2010–2023` and pre-`2000` decades), curated [`overrides.json`](overrides.json) refinements, and GitHub Pages / Release polish are still in progress**.

A zero-dependency **curated offline anime database** and **automated seasonal drop generator**—like [`anime-offline-database`](https://github.com/manami-project/anime-offline-database), built specifically for **Isekai** by default and forkable to any anime genre or tag via [`config.json`](config.json).

> **Looking for the Android companion app?** It lives in a separate repository ([**`isekai-darudere-app`**](https://github.com/Airless-KV/isekai-darudere-app)) as a pure consumer of this project's GitHub Releases *(also under construction)*.

---

<!-- AUTO_INDEX:START -->
## Quick Navigation

- **[Current Season Lineup](#current-season-lineup)**
- **[Year-by-Year Archive Index](#year-by-year-index)**
- **[Statistics & Boom Trends](STATS.md)**
- **[Interactive Web Viewer](index.html)** *(search, sort, filter by Origin/Type, hide sequels)*

> **Master Offline DB:** `149` cumulative entries across `43` seasons (WINTER 2000 – FALL 2026).

## Current Season Lineup

### Pinned: Fall 2026 (13 entries — [Full Markdown](dist/isekai-fall-2026/isekai-fall-2026.md) · [JSON](dist/isekai-fall-2026/isekai-fall-2026.json))

| Cover | Title | Type | Format | Eps | Score | Studio | Source | Genres | Origin | Premiere / Broadcast | Related | Links |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| <img src="https://s4.anilist.co/file/anilistcdn/media/anime/cover/large/bx204389-jCoFCeTthDMy.jpg" width="48" /> | A Wild Last Boss Appeared! Season 2 | ![Standard](https://img.shields.io/badge/Standard-slate?style=for-the-badge) | ONA | ? | ![7.40](https://img.shields.io/badge/7.40-yellow?style=for-the-badge) | WAO World | Light Novel | Action, Adventure, Fantasy | JP | 2026-09-26 ![Releasing](https://img.shields.io/badge/Releasing-brightgreen?style=flat-square) | ![PREQUEL-1](https://img.shields.io/badge/PREQUEL-1-blue?style=for-the-badge) | [MAL](https://myanimelist.net/anime/63140) · [AniList](https://anilist.co/anime/204389) |
| <img src="https://s4.anilist.co/file/anilistcdn/media/anime/cover/large/bx169581-UlAviVH36Hxi.png" width="48" /> | Magical Explorer | ![Standard](https://img.shields.io/badge/Standard-slate?style=for-the-badge) | ONA | 13 | ![6.90](https://img.shields.io/badge/6.90-yellow?style=for-the-badge) | WHITE FOX | Light Novel | Action, Adventure, Ecchi, Fantasy, Romance | JP | 2026-09-27 ![Releasing](https://img.shields.io/badge/Releasing-brightgreen?style=flat-square) | ![New Anime](https://img.shields.io/badge/New%20Anime-brightgreen?style=for-the-badge) | [MAL](https://myanimelist.net/anime/56733) · [AniList](https://anilist.co/anime/169581) |
| <img src="https://s4.anilist.co/file/anilistcdn/media/anime/cover/large/bx185756-xPCl0RyQ7fXD.jpg" width="48" /> | As a Reincarnated Aristocrat, I'll Use My Appraisal Skill to Rise in the World Season 3 | ![Standard](https://img.shields.io/badge/Standard-slate?style=for-the-badge) | TV | 12 | ![6.80](https://img.shields.io/badge/6.80-yellow?style=for-the-badge) | GeyeG Pictures | Light Novel | Adventure, Fantasy | JP | 2026-09-27 ![Releasing](https://img.shields.io/badge/Releasing-brightgreen?style=flat-square) | ![PREQUEL-2](https://img.shields.io/badge/PREQUEL-2-blue?style=for-the-badge) | [MAL](https://myanimelist.net/anime/60601) · [AniList](https://anilist.co/anime/185756) |
| <img src="https://s4.anilist.co/file/anilistcdn/media/anime/cover/large/bx159042-GGFwlDskc5vR.png" width="48" /> | Reincarnated as a Sword Season 2 | ![Standard](https://img.shields.io/badge/Standard-slate?style=for-the-badge) | ONA | 12 | ![7.50](https://img.shields.io/badge/7.50-brightgreen?style=for-the-badge) | C2C | Light Novel | Action, Adventure, Fantasy | JP | 2026-10-01 ![Releasing](https://img.shields.io/badge/Releasing-brightgreen?style=flat-square) | ![PREQUEL-1](https://img.shields.io/badge/PREQUEL-1-blue?style=for-the-badge) | [MAL](https://myanimelist.net/anime/53913) · [AniList](https://anilist.co/anime/159042) |
| <img src="https://s4.anilist.co/file/anilistcdn/media/anime/cover/large/bx186541-caYpLsLmbCh7.jpg" width="48" /> | Reborn as a Space Mercenary: I Woke Up Piloting the Strongest Starship! | ![Standard](https://img.shields.io/badge/Standard-slate?style=for-the-badge) | TV | 13 | ![6.90](https://img.shields.io/badge/6.90-yellow?style=for-the-badge) | studio A-CAT | Light Novel | Action, Comedy, Drama, Mecha, Romance, Sci-Fi | JP | 2026-10-04 ![Releasing](https://img.shields.io/badge/Releasing-brightgreen?style=flat-square) | ![New Anime](https://img.shields.io/badge/New%20Anime-brightgreen?style=for-the-badge) | [MAL](https://myanimelist.net/anime/60948) · [AniList](https://anilist.co/anime/186541) |
| <img src="https://s4.anilist.co/file/anilistcdn/media/anime/cover/large/bx200455-P3XStRQMJ7Di.png" width="48" /> | Even Though I'm a Super Timid Noble Girl, I Accepted the Bet From My Cunning Fiancé | ![Standard](https://img.shields.io/badge/Standard-slate?style=for-the-badge) | TV | 12 | ![6.70](https://img.shields.io/badge/6.70-yellow?style=for-the-badge) | Jumondou | Light Novel | Comedy, Fantasy, Romance | JP | 2026-10-04 ![Releasing](https://img.shields.io/badge/Releasing-brightgreen?style=flat-square) | ![New Anime](https://img.shields.io/badge/New%20Anime-brightgreen?style=for-the-badge) | [MAL](https://myanimelist.net/anime/62753) · [AniList](https://anilist.co/anime/200455) |
| <img src="https://s4.anilist.co/file/anilistcdn/media/anime/cover/large/bx209463-Yxk2q10RXgg8.jpg" width="48" /> | From Far Away | ![Standard](https://img.shields.io/badge/Standard-slate?style=for-the-badge) | TV | ? | ![7.00](https://img.shields.io/badge/7.00-yellow?style=for-the-badge) | Studio DEEN | Manga | Adventure, Fantasy, Romance | JP | 2026-10-05 ![Releasing](https://img.shields.io/badge/Releasing-brightgreen?style=flat-square) | ![New Anime](https://img.shields.io/badge/New%20Anime-brightgreen?style=for-the-badge) | [MAL](https://myanimelist.net/anime/63753) · [AniList](https://anilist.co/anime/209463) |
| <img src="https://s4.anilist.co/file/anilistcdn/media/anime/cover/large/bx204011-j45RZoqYbdZK.jpg" width="48" /> | PSYREN | ![Standard](https://img.shields.io/badge/Standard-slate?style=for-the-badge) | TV | ? | ![6.90](https://img.shields.io/badge/6.90-yellow?style=for-the-badge) | Satelight | Manga | Action, Adventure, Sci-Fi | JP | 2026-10-05 ![Releasing](https://img.shields.io/badge/Releasing-brightgreen?style=flat-square) | ![New Anime](https://img.shields.io/badge/New%20Anime-brightgreen?style=for-the-badge) | [MAL](https://myanimelist.net/anime/63098) · [AniList](https://anilist.co/anime/204011) |
| <img src="https://s4.anilist.co/file/anilistcdn/media/anime/cover/large/bx209219-3yhKlRx0LX3p.jpg" width="48" /> | So What's Wrong with Getting Reborn as a Goblin? | ![Standard](https://img.shields.io/badge/Standard-slate?style=for-the-badge) | ONA | 12 | ![6.40](https://img.shields.io/badge/6.40-yellow?style=for-the-badge) | BAKKKA | Manga | Action, Adventure, Comedy, Drama, Fantasy, Romance | JP | 2026-10-05 ![Releasing](https://img.shields.io/badge/Releasing-brightgreen?style=flat-square) | ![New Anime](https://img.shields.io/badge/New%20Anime-brightgreen?style=for-the-badge) | [MAL](https://myanimelist.net/anime/63712) · [AniList](https://anilist.co/anime/209219) |
| <img src="https://s4.anilist.co/file/anilistcdn/media/anime/cover/large/bx160803-Rcr3IvhE7q9c.png" width="48" /> | MAGICAL GIRL RAISING PROJECT restart | ![Standard](https://img.shields.io/badge/Standard-slate?style=for-the-badge) | TV | ? | ![6.20](https://img.shields.io/badge/6.20-yellow?style=for-the-badge) | SynergySP | Light Novel | Action, Fantasy, Mahou Shoujo, Thriller | JP | 2026-10-06 ![Releasing](https://img.shields.io/badge/Releasing-brightgreen?style=flat-square) | ![PREQUEL-1](https://img.shields.io/badge/PREQUEL-1-blue?style=for-the-badge) | [MAL](https://myanimelist.net/anime/54344) · [AniList](https://anilist.co/anime/160803) |
| <img src="https://s4.anilist.co/file/anilistcdn/media/anime/cover/large/bx178868-mfp0HIHNJNAm.jpg" width="48" /> | Magic Knight Rayearth (2026) | ![Standard](https://img.shields.io/badge/Standard-slate?style=for-the-badge) | TV | ? | ![6.80](https://img.shields.io/badge/6.80-yellow?style=for-the-badge) | E&H Production | Manga | Adventure, Fantasy, Mahou Shoujo, Mecha | JP | 2026-10-07 ![Releasing](https://img.shields.io/badge/Releasing-brightgreen?style=flat-square) | ![ALTERNATIVE-1](https://img.shields.io/badge/ALTERNATIVE-1-blueviolet?style=for-the-badge) | [MAL](https://myanimelist.net/anime/59204) · [AniList](https://anilist.co/anime/178868) |
| <img src="https://s4.anilist.co/file/anilistcdn/media/anime/cover/large/bx176314-lpvca6vjmkeO.jpg" width="48" /> | Sasaki and Peeps Season 2 | ![Standard](https://img.shields.io/badge/Standard-slate?style=for-the-badge) | TV | 12 | ![7.00](https://img.shields.io/badge/7.00-yellow?style=for-the-badge) | SILVER LINK. | Light Novel | Comedy, Fantasy, Mahou Shoujo | JP | 2026-10-07 ![Releasing](https://img.shields.io/badge/Releasing-brightgreen?style=flat-square) | ![PREQUEL-1](https://img.shields.io/badge/PREQUEL-1-blue?style=for-the-badge) | [MAL](https://myanimelist.net/anime/58518) · [AniList](https://anilist.co/anime/176314) |
| <img src="https://s4.anilist.co/file/anilistcdn/media/anime/cover/large/bx205896-ElrV8oVAsuax.jpg" width="48" /> | Full Clearing Another World under a Goddess with Zero Believers | ![Standard](https://img.shields.io/badge/Standard-slate?style=for-the-badge) | TV | ? | ![6.50](https://img.shields.io/badge/6.50-yellow?style=for-the-badge) | HORNETS | Light Novel | Adventure, Fantasy | JP | 2026-10-11 ![Releasing](https://img.shields.io/badge/Releasing-brightgreen?style=flat-square) | ![New Anime](https://img.shields.io/badge/New%20Anime-brightgreen?style=for-the-badge) | [MAL](https://myanimelist.net/anime/63292) · [AniList](https://anilist.co/anime/205896) |

## Year-by-Year Index

| Year | Season | Total | New | Reverse | VRMMO | Files |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| 2026 | Fall | 13 | 7 | 0 | 0 | [Markdown](dist/isekai-fall-2026/isekai-fall-2026.md) · [JSON](dist/isekai-fall-2026/isekai-fall-2026.json) |
| 2025 | Fall | 17 | 12 | 0 | 0 | [Markdown](dist/isekai-fall-2025/isekai-fall-2025.md) · [JSON](dist/isekai-fall-2025/isekai-fall-2025.json) |
| 2024 | Fall | 11 | 5 | 1 | 0 | [Markdown](dist/isekai-fall-2024/isekai-fall-2024.md) · [JSON](dist/isekai-fall-2024/isekai-fall-2024.json) |
| 2009 | All Year | 15 | 5 | 0 | 0 | [Markdown](dist/isekai-2009/isekai-2009.md) · [JSON](dist/isekai-2009/isekai-2009.json) |
| 2008 | All Year | 11 | 5 | 0 | 0 | [Markdown](dist/isekai-2008/isekai-2008.md) · [JSON](dist/isekai-2008/isekai-2008.json) |
| 2007 | All Year | 10 | 2 | 0 | 0 | [Markdown](dist/isekai-2007/isekai-2007.md) · [JSON](dist/isekai-2007/isekai-2007.json) |
| 2006 | All Year | 15 | 8 | 0 | 0 | [Markdown](dist/isekai-2006/isekai-2006.md) · [JSON](dist/isekai-2006/isekai-2006.json) |
| 2005 | All Year | 14 | 7 | 0 | 0 | [Markdown](dist/isekai-2005/isekai-2005.md) · [JSON](dist/isekai-2005/isekai-2005.json) |
| 2004 | All Year | 9 | 4 | 1 | 0 | [Markdown](dist/isekai-2004/isekai-2004.md) · [JSON](dist/isekai-2004/isekai-2004.json) |
| 2003 | All Year | 11 | 5 | 1 | 1 | [Markdown](dist/isekai-2003/isekai-2003.md) · [JSON](dist/isekai-2003/isekai-2003.json) |
| 2002 | All Year | 9 | 6 | 0 | 2 | [Markdown](dist/isekai-2002/isekai-2002.md) · [JSON](dist/isekai-2002/isekai-2002.json) |
| 2001 | All Year | 4 | 2 | 0 | 0 | [Markdown](dist/isekai-2001/isekai-2001.md) · [JSON](dist/isekai-2001/isekai-2001.json) |
| 2000 | All Year | 8 | 4 | 0 | 0 | [Markdown](dist/isekai-2000/isekai-2000.md) · [JSON](dist/isekai-2000/isekai-2000.json) |
<!-- AUTO_INDEX:END -->
---

## Why This Exists

Instead of manually digging through seasonal charts or hitting rate-limited APIs every time you want to check or script against isekai anime:

1. **Cumulative Offline Database (`data/` + `.sqlite` Releases):** Aggregates, deduplicates, and updates seasonal runs into one clean archive (`.json`, `.jsonl`, and release-attached `.sqlite` with FTS5 search).
2. **Automated Seasonal Drops:** GitHub Actions publishes start-of-season and end-of-season lineups to **GitHub Releases**, flagging linked `PREQUEL`, `SEQUEL`, `PARENT`, `OVA`, and `SPECIAL` entries so renamed continuations don't slip past.
3. **One-Click MAL Batch Import:** Optionally emits `mal-import-*.xml` so you can drop an entire season into your MyAnimeList Plan to Watch list.
4. **Forkable Template:** Edit [`config.json`](config.json) once (`"tag": "Mecha"`, `"Romance"`, `"Slice of Life"`, etc.) to run your own niche anime offline database with zero code changes.

---

## How It Works

- **Dual-Source Merge:** Queries **MyAnimeList** (via **Jikan v4**, or official MAL v2 when `MAL_CLIENT_ID` is set) and **AniList GraphQL**, deduplicating by `mal_id`, `anilist_id`, or normalized title + year with automatic fallback if one API is unreachable.
- **Isekai Classification (when `tag` is `Isekai`):** Distinguishes `standard`, `reverse` (`Reverse Isekai`), and `vrmmo_trapped` entries, excludes recreational VRMMO titles and unrelated parent-franchise spin-offs, walks AniList prequel chains, and optionally verifies single-source leftovers via Gemini (`GEMINI_API_KEY`).
- **Rate-Limit Polite:** Paces requests and retries `HTTP 429` / `5xx` responses honoring `Retry-After`.

---

## Offline Database Formats

When `--update-db` is enabled (and on every scheduled/manual GitHub Actions release):

| Artifact | Location | Purpose |
| --- | --- | --- |
| `isekai-offline-database.json` | `data/` + GitHub Releases | Full cumulative archive (`schema_version`, `seasons_covered`, `count`, `entries`) |
| `isekai-offline-database.jsonl` | `data/` + GitHub Releases | Line-delimited JSON (`1` entry per line) for streaming, `jq`, or `grep` |
| `isekai-offline-database.sqlite` | GitHub Releases | Indexed SQLite database with `metadata`, `anime`, and `anime_fts` (FTS5) tables |
| `<tag>-<season>-<year>.{json,csv,md}` | `dist/` + GitHub Releases | Per-season or full-year snapshots |
| `mal-import-<tag>-<season>-<year>.xml` | `dist/` + GitHub Releases | MyAnimeList XML import file *(sets `<update_on_import>1</update_on_import>` and `<my_status>Plan to Watch</my_status>`)* |

### Querying the SQLite Release

```bash
sqlite3 isekai-offline-database.sqlite "
  SELECT a.title, a.year, a.format, a.score
  FROM anime_fts f
  JOIN anime a ON a.id = f.id
  WHERE anime_fts MATCH 'reincarnated'
  ORDER BY a.score DESC NULLS LAST
  LIMIT 10;
"
```

---

## CLI Usage

Requires **Python 3.10+** (standard library only—no `pip install` needed).

```bash
# Generate current season outputs into dist/<tag>-<season>-<year>/
python3 scripts/generate_anime_db.py

# Generate a specific season, update data/ master DB, and export SQLite + MAL XML
python3 scripts/generate_anime_db.py \
  --season fall --year 2026 \
  --update-db --sqlite-out dist/isekai-offline-database.sqlite --mal-xml

# Compile an entire year (all 4 seasons) into the master DB
python3 scripts/generate_anime_db.py --compile-year --year 2026 --update-db

# Preview another genre/tag without touching data/ or writing files
python3 scripts/generate_anime_db.py --tag Mecha --mal-genre-id 18 --dry-run
```

### Key CLI Flags

| Option | Default | Description |
| --- | --- | --- |
| `--config PATH` | `config.json` (if present) | JSON config file providing repository defaults |
| `--tag TAG` | From config (`Isekai`) | Target AniList/MAL genre or tag name |
| `--mal-genre-id ID` | From config (`62` for Isekai) | Optional MAL genre/theme ID for Jikan |
| `--season {winter,spring,summer,fall}` | Current quarter | Target anime season |
| `--year YEAR` | Current year | Target release year |
| `--next-season` | `false` | Advance one quarter past resolved season |
| `--compile-year` | `false` | Fetch all 4 seasons of `--year` into one dataset |
| `--source {both,jikan,anilist}` | `both` | Upstream APIs to query |
| `--formats FORMATS` | From config (`TV,ONA,MOVIE,OVA,SPECIAL`) | Comma-separated formats to keep |
| `--include-continuing` / `--no-include-continuing` | From config (`false`) | Include multi-cour carryovers |
| `--include-adult` / `--no-include-adult` | From config (`true`) | Include 18+/adult-rated entries |
| `--out-dir PATH` | `dist/<tag>-<season>-<year>` | Output directory for seasonal files |
| `--mal-xml` | `false` | Emit MyAnimeList import XML |
| `--update-db` | `false` | Upsert entries into `data/<database_name>.{json,jsonl}` |
| `--db-dir PATH` | From config (`data`) | Master database output directory |
| `--db-name NAME` | From config (`isekai-offline-database`) | Master database base filename |
| `--sqlite-out PATH` | — | Export indexed `.sqlite` database to `PATH` |
| `--overrides PATH` | `overrides.json` (if present) | Curated `force_include`, `force_exclude`, `type_overrides` JSON |
| `--force` | `false` | Re-scrape completed past years even if archived |
| `--dry-run` | `false` | Fetch and print summary without writing files |

### Running Tests

```bash
python3 -m unittest discover -s scripts -p "test_*.py" -v
```

---

## Fork for Your Own Anime Niche

Want a `mecha-offline-database`, `romance-offline-database`, or `cgdct-offline-database`?

1. **Fork this repository** on GitHub.
2. **Edit [`config.json`](config.json)**:
   ```json
   {
     "tag": "Mecha",
     "mal_genre_id": 18,
     "formats": ["TV", "ONA", "MOVIE", "OVA", "SPECIAL"],
     "include_adult": false,
     "include_continuing": false,
     "isekai_classification": false,
     "database_dir": "data",
     "database_name": "mecha-offline-database",
     "repo_url": "https://github.com/your-user/mecha-offline-database"
   }
   ```
3. **Run the GitHub Action (`Actions → Update Offline Database and Publish Releases → Run workflow`):**
   - Pick `mode: all` once to backfill historical seasons into `data/` and cut your initial release.
   - Leave scheduled runs enabled so future seasons update `data/` and publish Releases automatically.

---

## Repository Structure

```text
isekai-darudere/
├── config.json                        # Forkable niche configuration (tag, MAL ID, formats, DB paths)
├── overrides.json                     # Curated force_include, force_exclude, and type_overrides
├── index.html                         # Static JSON web viewer (GitHub Pages / Vercel ready)
├── data/                              # Committed cumulative offline database (.json + .jsonl) & manifest
├── scripts/
│   ├── generate_anime_db.py           # Zero-dependency seasonal & database generator CLI
│   ├── offline_db.py                  # Master DB upsert, JSON/JSONL writer, SQLite/FTS5 & release notes
│   ├── generate_docs.py               # Auto-generates README.md index, STATS.md & archives manifest
│   └── test_generate_anime_db.py      # Offline unit test suite
├── .github/workflows/release.yml      # Scheduled & manual DB + Release automation
├── LICENSE                            # MIT License (source code)
├── DATA_LICENSE                       # CC BY 4.0 License (curated database & exports)
├── STATS.md                           # Aggregated release, origin, studio & decade statistics
└── README.md                          # Auto-indexed documentation
```

---

## Attribution & License

- Inspired by [`manami-project/anime-offline-database`](https://github.com/manami-project/anime-offline-database).
- Metadata powered by **MyAnimeList** (via [Jikan v4](https://jikan.moe/)) and **[AniList](https://anilist.co/)**.
- **Code** (`scripts/`, `index.html`, workflows): Licensed under the [MIT License](LICENSE).
- **Database & Exports** (`data/`, `dist/`, `overrides.json`, release `.json`/`.jsonl`/`.sqlite`/`.csv`/`.md`/`.xml` artifacts): Licensed under [Creative Commons Attribution 4.0 International (CC BY 4.0)](DATA_LICENSE).
- **Third-Party Content Notice:** Upstream anime synopses (`synopsis`) and cover image URLs (`cover_url`) are fetched from MyAnimeList/Jikan and AniList and remain subject to their respective copyright holders and platform terms of use.
