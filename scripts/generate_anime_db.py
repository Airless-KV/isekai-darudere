#!/usr/bin/env python3
"""Generate seasonal anime lists and cumulative offline databases from Jikan/MAL and AniList.

Produces downloadable seasonal artifacts (.json, .csv, .md, and optional MAL import .xml)
and maintains a cumulative offline database (.json, .jsonl, and release .sqlite).
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import html
import io
import json
import os
import re
import socket
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Callable

_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

import offline_db  # noqa: E402

JIKAN_BASE_URL = "https://api.jikan.moe/v4"
MAL_V2_BASE_URL = "https://api.myanimelist.net/v2"

# Force IPv4 resolution so IPv4-only runners (e.g. GitHub Actions) don't fail on IPv6-first DNS
_orig_getaddrinfo = socket.getaddrinfo


def _ipv4_getaddrinfo(host: Any, port: Any, family: int = 0, type: int = 0, proto: int = 0, flags: int = 0) -> Any:
    return _orig_getaddrinfo(host, port, socket.AF_INET, type, proto, flags)


socket.getaddrinfo = _ipv4_getaddrinfo
ANILIST_URL = "https://graphql.anilist.co"
USER_AGENT = "isekai-darudere/1.0 (+https://github.com/Airless-KV/isekai-darudere)"

SEASON_ORDER = ("WINTER", "SPRING", "SUMMER", "FALL")
DEFAULT_TAG = "Isekai"
DEFAULT_MAL_GENRE_ID = 62  # MyAnimeList theme ID for Isekai; set to None if changing DEFAULT_TAG
DEFAULT_FORMATS = ("TV", "ONA", "MOVIE", "OVA", "SPECIAL")

# AniList distinguishes top-level Genres (genre_in) from community Tags (tag_in).
ANILIST_OFFICIAL_GENRES = {
    "action": "Action",
    "adventure": "Adventure",
    "comedy": "Comedy",
    "drama": "Drama",
    "ecchi": "Ecchi",
    "fantasy": "Fantasy",
    "hentai": "Hentai",
    "horror": "Horror",
    "mahou shoujo": "Mahou Shoujo",
    "mecha": "Mecha",
    "music": "Music",
    "mystery": "Mystery",
    "psychological": "Psychological",
    "romance": "Romance",
    "sci-fi": "Sci-Fi",
    "slice of life": "Slice of Life",
    "sports": "Sports",
    "supernatural": "Supernatural",
    "thriller": "Thriller",
}

ANIME_RELATION_TYPES = {
    "SEQUEL",
    "PREQUEL",
    "SIDE_STORY",
    "PARENT",
    "SPIN_OFF",
    "ALTERNATIVE",
    "SUMMARY",
    "OTHER",
}

DERIVATIVE_RELATION_TYPES = {"PREQUEL", "PARENT", "ALTERNATIVE"}

ENTRAPMENT_PATTERN = re.compile(
    r"\b(trapped (?:in|inside|within) (?:a |the |this )?(?:virtual |vr |online |video |death )?(?:game|virtual world|mmorpg|mmo)|"
    r"cannot log out|unable to log out|can't log out|log out|"
    r"shut down|coma|transported into (?:the|a) game|stuck inside (?:a |the )?(?:game|virtual))\b",
    re.IGNORECASE,
)

REAL_WORLD_ISEKAI_PATTERN = re.compile(
    r"\b(this is (?:very )?real|became real|real physical world|real fantasy world|no longer a game|not a game)\b",
    re.IGNORECASE,
)


def _is_vrmmo_trapped(tag_ranks: dict[str, int], synopsis: str) -> bool:
    """Return True when Virtual World >= 60 reflects true VRMMO entrapment rather than a real physical world."""
    if tag_ranks.get("Virtual World", 0) < 60:
        return False
    if REAL_WORLD_ISEKAI_PATTERN.search(synopsis or ""):
        return False
    return bool(ENTRAPMENT_PATTERN.search(synopsis or ""))


def classify_isekai(
    mal_themes: list[str],
    anilist_tags: list[dict[str, Any]],
    synopsis: str,
    fmt: str,
    relations: list[dict[str, Any]],
    verified_parent_ids: set[int],
) -> str | None:
    """Classify an anime into 'standard', 'reverse', 'vrmmo_trapped', or None (exclude)."""
    tag_ranks = {t["name"]: t.get("rank", 0) for t in anilist_tags}

    # 1. Drop one-off movies/specials tied to a non-isekai parent franchise
    if fmt in {"MOVIE", "OVA", "SPECIAL"}:
        parents = [r.get("anilist_id") for r in relations if r.get("relation_type") == "PARENT" and r.get("anilist_id")]
        if parents and not any(pid in verified_parent_ids for pid in parents):
            return None

    # 2. Check Reverse Isekai first (AniList distinguishes it; MAL does not)
    if tag_ranks.get("Reverse Isekai", 0) >= 60:
        return "reverse"

    has_mal_isekai = "Isekai" in mal_themes
    has_al_isekai = tag_ranks.get("Isekai", 0) >= 60
    if not (has_mal_isekai or has_al_isekai):
        return None

    # 3. Separate VRMMO titles into trapped vs. recreational
    if tag_ranks.get("Virtual World", 0) >= 60:
        if _is_vrmmo_trapped(tag_ranks, synopsis):
            return "vrmmo_trapped"
        if REAL_WORLD_ISEKAI_PATTERN.search(synopsis or ""):
            return "standard"
        return None  # Recreational VRMMO (e.g., Bofuri, Shangri-La Frontier)

    return "standard"

ANILIST_SEASON_QUERY = """
query ($page: Int, $perPage: Int, $season: MediaSeason, $seasonYear: Int,
       $status: MediaStatus, $tag: [String], $genre: [String], $isAdult: Boolean) {
  Page(page: $page, perPage: $perPage) {
    pageInfo {
      currentPage
      lastPage
      hasNextPage
    }
    media(
      season: $season,
      seasonYear: $seasonYear,
      status: $status,
      tag_in: $tag,
      genre_in: $genre,
      type: ANIME,
      isAdult: $isAdult,
      sort: [POPULARITY_DESC]
    ) {
      id
      idMal
      title {
        romaji
        english
        native
      }
      format
      status
      episodes
      season
      seasonYear
      startDate {
        year
        month
        day
      }
      description(asHtml: false)
      coverImage {
        extraLarge
        large
        medium
      }
      source
      genres
      countryOfOrigin
      averageScore
      tags {
        name
        rank
      }
      studios(isMain: true) {
        nodes {
          name
        }
      }
      siteUrl
      isAdult
      nextAiringEpisode {
        airingAt
        episode
      }
      relations {
        edges {
          relationType
          node {
            id
            idMal
            type
            format
            status
            siteUrl
            title {
              romaji
              english
            }
          }
        }
      }
    }
  }
}
""".strip()

RequestFn = Callable[..., dict[str, Any]]

_HTML_TAG_RE = re.compile(r"<[^>]+>")
_WHITESPACE_RE = re.compile(r"\s+")
_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")


def resolve_season(
    today: dt.date | None = None,
    season: str | None = None,
    year: int | None = None,
    next_season: bool = False,
) -> tuple[str, int]:
    """Resolve the target (SEASON, year) pair from date defaults and CLI overrides."""
    ref = today or dt.date.today()
    if season:
        resolved_season = season.strip().upper()
        if resolved_season not in SEASON_ORDER:
            raise ValueError(f"Unsupported season '{season}'. Expected one of: {', '.join(SEASON_ORDER)}")
    else:
        # Standard anime calendar quarters: Jan-Mar Winter, Apr-Jun Spring, Jul-Sep Summer, Oct-Dec Fall
        resolved_season = SEASON_ORDER[(ref.month - 1) // 3]

    resolved_year = year if year is not None else ref.year
    if next_season:
        idx = SEASON_ORDER.index(resolved_season)
        if idx == len(SEASON_ORDER) - 1:
            resolved_season = SEASON_ORDER[0]
            resolved_year += 1
        else:
            resolved_season = SEASON_ORDER[idx + 1]

    return resolved_season, resolved_year


class ETagCache:
    """Persistent URL -> {etag, data} cache for HTTP If-None-Match / 304 Not Modified support."""

    def __init__(self, cache_path: Path | None = None) -> None:
        self.cache_path = cache_path
        self._entries: dict[str, dict[str, Any]] = {}
        self._dirty = False
        if cache_path is not None and cache_path.exists():
            try:
                raw = json.loads(cache_path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    self._entries = {
                        str(k): v
                        for k, v in raw.items()
                        if isinstance(v, dict) and isinstance(v.get("etag"), str) and "data" in v
                    }
            except (OSError, json.JSONDecodeError):
                self._entries = {}

    def get(self, url: str) -> dict[str, Any] | None:
        return self._entries.get(url)

    def set(self, url: str, etag: str, data: Any) -> None:
        self._entries[url] = {"etag": etag, "data": data}
        self._dirty = True

    def save(self) -> None:
        if self.cache_path is None or not self._dirty:
            return
        offline_db.atomic_write_text(
            self.cache_path,
            json.dumps(self._entries, ensure_ascii=False, separators=(",", ":")),
        )
        self._dirty = False


class RateLimiter:
    """Simple per-client minimum-interval pacer using monotonic time."""

    def __init__(self, min_interval: float, sleep_fn: Callable[[float], None] = time.sleep) -> None:
        self.min_interval = min_interval
        self.sleep_fn = sleep_fn
        self._last_call: float | None = None

    def wait(self) -> None:
        if self.min_interval <= 0:
            return
        now = time.monotonic()
        if self._last_call is not None:
            elapsed = now - self._last_call
            if elapsed < self.min_interval:
                self.sleep_fn(self.min_interval - elapsed)
        self._last_call = time.monotonic()


def _get_header_str(headers: Any, name: str) -> str | None:
    if headers is None or not hasattr(headers, "get"):
        return None
    val = headers.get(name)
    if isinstance(val, (str, int, float)) and not isinstance(val, bool):
        return str(val).strip()
    return None


def _parse_header_number(headers: Any, name: str) -> float | None:
    raw = _get_header_str(headers, name)
    if not raw:
        return None
    try:
        return float(raw)
    except ValueError:
        return None


def _compute_rate_limit_backoff(headers: Any, *, now_fn: Callable[[], float] = time.time) -> float:
    """Compute dynamic cooldown from AniList/upstream X-RateLimit-Remaining and Retry-After headers."""
    retry_after = _parse_header_number(headers, "Retry-After")
    if retry_after is not None and retry_after > 0:
        return max(1.0, min(65.0, retry_after))

    remaining = _parse_header_number(headers, "X-RateLimit-Remaining")
    if remaining is None:
        return 0.0

    if remaining <= 0:
        reset_val = _parse_header_number(headers, "X-RateLimit-Reset")
        if reset_val is not None:
            delay = (reset_val - now_fn()) if reset_val > 1_000_000_000 else reset_val
            return max(1.0, min(65.0, delay))
        return 60.0

    if remaining <= 5:
        return float(6 - int(remaining))

    if remaining <= 15:
        return 1.0

    return 0.0


def request_json(
    url: str,
    *,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    limiter: RateLimiter | None = None,
    etag_cache: ETagCache | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
    max_retries: int = 3,
    timeout: int = 30,
) -> dict[str, Any]:
    """Perform an HTTP JSON request with ETag caching, dynamic rate-limit backoff, and retries."""
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req_headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
    }
    if headers:
        req_headers.update(headers)
    if payload is not None:
        req_headers["Content-Type"] = "application/json"

    is_get = method.strip().upper() == "GET"
    if is_get and etag_cache is not None and "If-None-Match" not in req_headers:
        cached = etag_cache.get(url)
        if cached and cached.get("etag"):
            req_headers["If-None-Match"] = str(cached["etag"])

    for attempt in range(max_retries + 1):
        if limiter is not None:
            limiter.wait()

        req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                resp_headers = getattr(resp, "headers", None)
                parsed = json.loads(resp.read().decode("utf-8"))
                if is_get and etag_cache is not None:
                    etag = _get_header_str(resp_headers, "ETag")
                    if etag:
                        etag_cache.set(url, etag, parsed)
                backoff = _compute_rate_limit_backoff(resp_headers)
                if backoff > 0:
                    sleep_fn(backoff)
                return parsed
        except urllib.error.HTTPError as exc:
            if exc.code == 304:
                if etag_cache is not None:
                    cached = etag_cache.get(url)
                    if cached and "data" in cached:
                        return cached["data"]
                raise RuntimeError(f"HTTP 304 Not Modified without cached payload for {url}") from exc
            retryable = exc.code in (429, 500, 502, 503, 504)
            if not retryable or attempt >= max_retries:
                raise RuntimeError(f"HTTP {exc.code} requesting {url}: {exc.reason}") from exc
            delay = _compute_retry_delay(exc.headers, attempt)
            sleep_fn(delay)
        except urllib.error.URLError as exc:
            # Avoid long stalls when an upstream host is unreachable/timing out
            if attempt >= min(1, max_retries):
                raise RuntimeError(f"Network error requesting {url}: {exc.reason}") from exc
            sleep_fn(2.0)

    raise RuntimeError(f"Exhausted retries requesting {url}")


def _compute_retry_delay(headers_or_retry_after: Any, attempt: int, *, now_fn: Callable[[], float] = time.time) -> float:
    retry_after: str | None = None
    reset_val: float | None = None
    if isinstance(headers_or_retry_after, str):
        retry_after = headers_or_retry_after
    elif headers_or_retry_after is not None and hasattr(headers_or_retry_after, "get"):
        retry_after = _get_header_str(headers_or_retry_after, "Retry-After")
        reset_val = _parse_header_number(headers_or_retry_after, "X-RateLimit-Reset")

    if retry_after:
        try:
            return max(1.0, min(65.0, float(retry_after)))
        except ValueError:
            pass
    if reset_val is not None:
        delay = (reset_val - now_fn()) if reset_val > 1_000_000_000 else reset_val
        if delay > 0:
            return max(1.0, min(65.0, delay))
    return min(30.0, float(2 ** (attempt + 1)))


def _clean_text(text: str | None) -> str:
    if not text:
        return ""
    stripped = _HTML_TAG_RE.sub(" ", html.unescape(text))
    return _WHITESPACE_RE.sub(" ", stripped).strip()


def _normalize_format(fmt: str | None) -> str:
    if not fmt:
        return "UNKNOWN"
    upper = fmt.strip().upper().replace(" ", "_")
    mapping = {
        "TV_SHORT": "TV",
        "TV_SPECIAL": "SPECIAL",
        "CM": "SPECIAL",
        "PV": "SPECIAL",
    }
    return mapping.get(upper, upper)


def _format_ymd(year: int | None, month: int | None, day: int | None) -> str | None:
    if not year:
        return None
    if month and day:
        return f"{year:04d}-{month:02d}-{day:02d}"
    if month:
        return f"{year:04d}-{month:02d}"
    return f"{year:04d}"


def _title_key(title: str | None) -> str:
    if not title:
        return ""
    return _NON_ALNUM_RE.sub(" ", title.lower()).strip()


def resolve_tag_filter(
    tag: str | None = None,
    mal_genre_id: int | None = None,
) -> tuple[str, int | None, str]:
    """Resolve display tag, optional MAL genre/theme ID, and filename slug."""
    clean_tag = (tag or DEFAULT_TAG).strip() or DEFAULT_TAG
    if mal_genre_id is not None:
        resolved_mal_id: int | None = mal_genre_id
    elif clean_tag.lower() == DEFAULT_TAG.lower():
        resolved_mal_id = DEFAULT_MAL_GENRE_ID
    else:
        resolved_mal_id = None
    tag_slug = _NON_ALNUM_RE.sub("-", clean_tag.lower()).strip("-") or "isekai"
    return clean_tag, resolved_mal_id, tag_slug


def matches_mal_tag(
    item: dict[str, Any],
    *,
    tag_name: str = DEFAULT_TAG,
    mal_genre_id: int | None = DEFAULT_MAL_GENRE_ID,
) -> bool:
    """Return True if a Jikan anime entry matches the configured genre/theme ID or name."""
    target_lower = tag_name.strip().lower()
    for bucket in ("themes", "genres", "explicit_genres"):
        for tag in item.get(bucket) or []:
            if mal_genre_id is not None and tag.get("mal_id") == mal_genre_id:
                return True
            if str(tag.get("name", "")).strip().lower() == target_lower:
                return True
    return False


def _normalize_jikan_relation_type(raw_relation: str | None) -> str:
    upper = (raw_relation or "OTHER").strip().upper().replace(" ", "_").replace("-", "_")
    if upper == "PARENT_STORY":
        return "PARENT"
    return upper if upper in ANIME_RELATION_TYPES else "OTHER"


def normalize_mal_v2_entry(node: dict[str, Any]) -> dict[str, Any]:
    """Normalize an official MAL API v2 anime node into the canonical entry dict."""
    mal_id = node.get("id")
    alt = node.get("alternative_titles") or {}
    pic = node.get("main_picture") or {}
    studios = [s.get("name", "") for s in (node.get("studios") or []) if s.get("name")]
    genres = [g.get("name", "") for g in (node.get("genres") or []) if g.get("name")]

    return {
        "id": f"mal-{mal_id}",
        "mal_id": mal_id,
        "anilist_id": None,
        "title": node.get("title") or alt.get("en") or "",
        "title_english": alt.get("en") or "",
        "title_native": alt.get("ja") or "",
        "format": _normalize_format(node.get("media_type")),
        "status": (node.get("status") or "").upper(),
        "episodes": node.get("num_episodes") or None,
        "score": node.get("mean"),
        "studio": ", ".join(studios),
        "source": (node.get("source") or "").replace("_", " ").title(),
        "genres": ", ".join(genres),
        "origin": "",
        "premiered_on": node.get("start_date") or None,
        "broadcast_day": "",
        "next_airing_at": None,
        "next_episode": None,
        "synopsis": _clean_text(node.get("synopsis")),
        "cover_url": pic.get("large") or pic.get("medium") or "",
        "mal_url": f"https://myanimelist.net/anime/{mal_id}" if mal_id else "",
        "anilist_url": "",
        "relations": [],
        "discovered_via": ["mal"],
    }


def fetch_mal_v2_season(
    year: int,
    season: str,
    *,
    client_id: str,
    tag_name: str = DEFAULT_TAG,
    mal_genre_id: int | None = DEFAULT_MAL_GENRE_ID,
    include_adult: bool = False,
    request_fn: RequestFn = request_json,
    limiter: RateLimiter | None = None,
) -> list[dict[str, Any]]:
    """Fetch seasonal anime from official MAL API v2 and filter to matching tag/genre."""
    entries: list[dict[str, Any]] = []
    seen_ids: set[int] = set()
    fields = "id,title,alternative_titles,media_type,status,num_episodes,start_date,mean,studios,genres,source,synopsis,main_picture,nsfw"
    offset = 0
    limit = 100

    while True:
        params = urllib.parse.urlencode({"limit": limit, "offset": offset, "fields": fields})
        url = f"{MAL_V2_BASE_URL}/anime/season/{year}/{season.lower()}?{params}"
        if limiter is not None:
            limiter.wait()
        payload = request_fn(url, headers={"X-MAL-CLIENT-ID": client_id})
        items = payload.get("data") or []
        if not items:
            break

        for wrapper in items:
            node = wrapper.get("node") or {}
            mal_id = node.get("id")
            if not mal_id or mal_id in seen_ids:
                continue
            if not include_adult and node.get("nsfw") in ("black", "gray"):
                continue
            genres = node.get("genres") or []
            matched = any(
                (mal_genre_id is not None and g.get("id") == mal_genre_id)
                or (g.get("name") or "").strip().lower() == tag_name.strip().lower()
                for g in genres
            )
            if not matched:
                continue
            seen_ids.add(mal_id)
            entries.append(normalize_mal_v2_entry(node))

        if not (payload.get("paging") or {}).get("next"):
            break
        offset += limit

    return entries


def fetch_jikan_season(
    year: int,
    season: str,
    *,
    tag_name: str = DEFAULT_TAG,
    mal_genre_id: int | None = DEFAULT_MAL_GENRE_ID,
    include_continuing: bool = False,
    include_adult: bool = False,
    request_fn: RequestFn = request_json,
    limiter: RateLimiter | None = None,
    etag_cache: ETagCache | None = None,
    force_include_ids: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Fetch seasonal anime from official MAL API v2 (if MAL_CLIENT_ID is set) or Jikan v4."""
    mal_client_id = os.environ.get("MAL_CLIENT_ID", "").strip()
    if mal_client_id:
        return fetch_mal_v2_season(
            year,
            season,
            client_id=mal_client_id,
            tag_name=tag_name,
            mal_genre_id=mal_genre_id,
            include_adult=include_adult,
            request_fn=request_fn,
            limiter=limiter,
        )
    seen_ids: set[int] = set()
    entries: list[dict[str, Any]] = []
    page = 1
    req_kwargs: dict[str, Any] = {"limiter": limiter}
    if etag_cache is not None:
        req_kwargs["etag_cache"] = etag_cache

    while True:
        params: dict[str, Any] = {"page": page, "limit": 25}
        if not include_adult:
            params["sfw"] = "true"
        if include_continuing:
            params["continuing"] = "true"

        query = urllib.parse.urlencode(params)
        url = f"{JIKAN_BASE_URL}/seasons/{year}/{season.lower()}?{query}"
        body = request_fn(url, **req_kwargs)

        for raw in body.get("data") or []:
            mal_id = raw.get("mal_id")
            if not mal_id or mal_id in seen_ids:
                continue
            forced = bool(
                force_include_ids
                and ({str(mal_id), f"mal-{mal_id}", f"mal:{mal_id}"} & force_include_ids)
            )
            if not forced and not matches_mal_tag(raw, tag_name=tag_name, mal_genre_id=mal_genre_id):
                continue
            seen_ids.add(mal_id)
            entries.append(raw)

        pagination = body.get("pagination") or {}
        if not pagination.get("has_next_page"):
            break
        page += 1

    return entries


def fetch_jikan_relations(
    mal_id: int,
    *,
    request_fn: RequestFn = request_json,
    limiter: RateLimiter | None = None,
    etag_cache: ETagCache | None = None,
) -> list[dict[str, Any]]:
    """Fetch anime-only franchise relations for a single MAL ID from Jikan v4."""
    if os.environ.get("MAL_CLIENT_ID", "").strip():
        return []
    url = f"{JIKAN_BASE_URL}/anime/{mal_id}/relations"
    req_kwargs: dict[str, Any] = {"limiter": limiter}
    if etag_cache is not None:
        req_kwargs["etag_cache"] = etag_cache
    body = request_fn(url, **req_kwargs)
    relations: list[dict[str, Any]] = []

    for group in body.get("data") or []:
        rel_type = _normalize_jikan_relation_type(group.get("relation"))
        for target in group.get("entry") or []:
            if target.get("type") != "anime":
                continue
            relations.append(
                {
                    "relation_type": rel_type,
                    "mal_id": target.get("mal_id"),
                    "anilist_id": None,
                    "title": target.get("name") or "",
                    "format": None,
                    "status": None,
                    "url": target.get("url") or "",
                }
            )
    return relations


def _run_anilist_paged_query(
    variables_base: dict[str, Any],
    *,
    request_fn: RequestFn,
    limiter: RateLimiter | None,
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    page = 1

    while True:
        variables = {**variables_base, "page": page, "perPage": 50}
        body = request_fn(
            ANILIST_URL,
            method="POST",
            payload={"query": ANILIST_SEASON_QUERY, "variables": variables},
            limiter=limiter,
        )
        if body.get("errors"):
            raise RuntimeError(f"AniList GraphQL error: {body['errors']}")

        page_data = (body.get("data") or {}).get("Page") or {}
        results.extend(page_data.get("media") or [])
        page_info = page_data.get("pageInfo") or {}
        if not page_info.get("hasNextPage"):
            break
        page += 1

    return results


def _anilist_filter_variables(tag_name: str) -> dict[str, list[str]]:
    """Map a genre/tag string to AniList's genre_in (official genres) or tag_in."""
    official_genre = ANILIST_OFFICIAL_GENRES.get(tag_name.strip().lower())
    if official_genre:
        return {"genre": [official_genre]}
    return {"tag": [tag_name.strip()]}


def fetch_anilist_season(
    year: int,
    season: str,
    *,
    tag_name: str = DEFAULT_TAG,
    include_continuing: bool = False,
    include_adult: bool = False,
    request_fn: RequestFn = request_json,
    limiter: RateLimiter | None = None,
) -> list[dict[str, Any]]:
    """Fetch seasonal anime matching tag_name (with relations & airing times) from AniList."""
    adult_var = {} if include_adult else {"isAdult": False}
    filter_vars = _anilist_filter_variables(tag_name)
    media = _run_anilist_paged_query(
        {
            "season": season.upper(),
            "seasonYear": year,
            **filter_vars,
            **adult_var,
        },
        request_fn=request_fn,
        limiter=limiter,
    )
    if tag_name.strip().lower() == "isekai":
        rev_media = _run_anilist_paged_query(
            {
                "season": season.upper(),
                "seasonYear": year,
                "tag": ["Reverse Isekai"],
                **adult_var,
            },
            request_fn=request_fn,
            limiter=limiter,
        )
        seen_ids = {item.get("id") for item in media if item.get("id") is not None}
        for item in rev_media:
            if item.get("id") not in seen_ids:
                seen_ids.add(item.get("id"))
                media.append(item)

    if include_continuing:
        releasing = _run_anilist_paged_query(
            {
                "status": "RELEASING",
                **filter_vars,
                **adult_var,
            },
            request_fn=request_fn,
            limiter=limiter,
        )
        seen_ids = {item.get("id") for item in media if item.get("id") is not None}
        for item in releasing:
            if item.get("id") not in seen_ids:
                seen_ids.add(item.get("id"))
                media.append(item)

    if tag_name.strip().lower() not in ANILIST_OFFICIAL_GENRES:
        target = tag_name.strip().lower()
        accepted_tags = {"isekai", "reverse isekai"} if target == "isekai" else {target}
        filtered: list[dict[str, Any]] = []
        for item in media:
            item_tags = item.get("tags")
            if item_tags is None:
                filtered.append(item)
            elif any(
                (t.get("name") or "").strip().lower() in accepted_tags and (t.get("rank") or 0) >= 20
                for t in item_tags
            ):
                filtered.append(item)
        return filtered

    return media


def normalize_jikan_entry(
    raw: dict[str, Any],
    relations: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Normalize a raw Jikan anime payload into the canonical entry dict."""
    mal_id = raw.get("mal_id")
    aired_from = ((raw.get("aired") or {}).get("from") or "")[:10] or None
    images = raw.get("images") or {}
    jpg = images.get("jpg") or {}
    cover_url = jpg.get("large_image_url") or jpg.get("image_url") or ""
    broadcast = raw.get("broadcast") or {}
    studios = [s.get("name", "") for s in (raw.get("studios") or []) if s.get("name")]

    return {
        "id": f"mal-{mal_id}",
        "mal_id": mal_id,
        "anilist_id": None,
        "title": raw.get("title") or raw.get("title_english") or "",
        "title_english": raw.get("title_english") or "",
        "title_native": raw.get("title_japanese") or "",
        "format": _normalize_format(raw.get("type")),
        "status": (raw.get("status") or "").upper(),
        "episodes": raw.get("episodes"),
        "score": raw.get("score"),
        "studio": ", ".join(studios),
        "premiered_on": aired_from,
        "broadcast_day": broadcast.get("day") or "",
        "next_airing_at": None,
        "next_episode": None,
        "synopsis": _clean_text(raw.get("synopsis")),
        "cover_url": cover_url,
        "mal_url": raw.get("url") or (f"https://myanimelist.net/anime/{mal_id}" if mal_id else ""),
        "anilist_url": "",
        "relations": relations or [],
        "discovered_via": ["jikan"],
    }


def normalize_anilist_entry(raw: dict[str, Any]) -> dict[str, Any]:
    """Normalize a raw AniList Media payload into the canonical entry dict."""
    anilist_id = raw.get("id")
    mal_id = raw.get("idMal")
    titles = raw.get("title") or {}
    start = raw.get("startDate") or {}
    cover = raw.get("coverImage") or {}
    next_ep = raw.get("nextAiringEpisode") or {}

    relations: list[dict[str, Any]] = []
    for edge in (raw.get("relations") or {}).get("edges") or []:
        node = edge.get("node") or {}
        if node.get("type") != "ANIME":
            continue
        node_titles = node.get("title") or {}
        rel_type = (edge.get("relationType") or "OTHER").upper()
        relations.append(
            {
                "relation_type": rel_type if rel_type in ANIME_RELATION_TYPES else "OTHER",
                "mal_id": node.get("idMal"),
                "anilist_id": node.get("id"),
                "title": node_titles.get("english") or node_titles.get("romaji") or "",
                "format": _normalize_format(node.get("format")) if node.get("format") else None,
                "status": node.get("status"),
                "url": (
                    f"https://myanimelist.net/anime/{node['idMal']}"
                    if node.get("idMal")
                    else (node.get("siteUrl") or "")
                ),
            }
        )

    airing_at_iso = None
    if next_ep.get("airingAt"):
        airing_at_iso = dt.datetime.fromtimestamp(
            int(next_ep["airingAt"]), tz=dt.timezone.utc
        ).strftime("%Y-%m-%dT%H:%M:%SZ")

    anilist_studios = [
        s.get("name", "")
        for s in ((raw.get("studios") or {}).get("nodes") or [])
        if s.get("name")
    ]
    avg_score = raw.get("averageScore")
    al_score = round(avg_score / 10.0, 2) if isinstance(avg_score, (int, float)) else None

    tag_ranks = {t.get("name"): t.get("rank", 0) for t in (raw.get("tags") or []) if t.get("name")}
    al_synopsis = _clean_text(raw.get("description"))
    if tag_ranks.get("Reverse Isekai", 0) >= 60:
        isekai_type = "reverse"
    elif _is_vrmmo_trapped(tag_ranks, al_synopsis):
        isekai_type = "vrmmo_trapped"
    else:
        isekai_type = "standard"
    al_isekai_rank = max(tag_ranks.get("Isekai", 0), tag_ranks.get("Reverse Isekai", 0))
    al_reincarnation_rank = tag_ranks.get("Reincarnation", 0)

    return {
        "id": f"mal-{mal_id}" if mal_id else f"al-{anilist_id}",
        "mal_id": mal_id,
        "anilist_id": anilist_id,
        "title": titles.get("romaji") or titles.get("english") or titles.get("native") or "",
        "title_english": titles.get("english") or "",
        "title_native": titles.get("native") or "",
        "format": _normalize_format(raw.get("format")),
        "status": (raw.get("status") or "").upper(),
        "episodes": raw.get("episodes"),
        "score": al_score,
        "studio": ", ".join(anilist_studios),
        "source": (raw.get("source") or "").replace("_", " ").title(),
        "genres": ", ".join(raw.get("genres") or []),
        "origin": raw.get("countryOfOrigin") or "",
        "premiered_on": _format_ymd(start.get("year"), start.get("month"), start.get("day")),
        "broadcast_day": "",
        "next_airing_at": airing_at_iso,
        "next_episode": next_ep.get("episode"),
        "synopsis": _clean_text(raw.get("description")),
        "cover_url": cover.get("extraLarge") or cover.get("large") or "",
        "mal_url": f"https://myanimelist.net/anime/{mal_id}" if mal_id else "",
        "anilist_url": raw.get("siteUrl") or (f"https://anilist.co/anime/{anilist_id}" if anilist_id else ""),
        "relations": relations,
        "isekai_type": isekai_type,
        "_al_isekai_rank": al_isekai_rank,
        "_al_reincarnation_rank": al_reincarnation_rank,
        "discovered_via": ["anilist"],
    }


def _merge_entry(jikan_entry: dict[str, Any] | None, anilist_entry: dict[str, Any] | None) -> dict[str, Any]:
    if jikan_entry and not anilist_entry:
        merged = dict(jikan_entry)
    elif anilist_entry and not jikan_entry:
        merged = dict(anilist_entry)
    elif jikan_entry and anilist_entry:
        merged = {
            "id": jikan_entry["id"] if jikan_entry.get("mal_id") else anilist_entry["id"],
            "mal_id": jikan_entry.get("mal_id") or anilist_entry.get("mal_id"),
            "anilist_id": anilist_entry.get("anilist_id"),
            "title": jikan_entry.get("title") or anilist_entry.get("title") or "",
            "title_english": jikan_entry.get("title_english") or anilist_entry.get("title_english") or "",
            "title_native": jikan_entry.get("title_native") or anilist_entry.get("title_native") or "",
            "format": (
                jikan_entry["format"]
                if jikan_entry.get("format") not in (None, "", "UNKNOWN")
                else anilist_entry.get("format", "UNKNOWN")
            ),
            "status": jikan_entry.get("status") or anilist_entry.get("status") or "",
            "episodes": jikan_entry.get("episodes") or anilist_entry.get("episodes"),
            "score": jikan_entry.get("score") if jikan_entry.get("score") is not None else anilist_entry.get("score"),
            "studio": jikan_entry.get("studio") or anilist_entry.get("studio") or "",
            "source": jikan_entry.get("source") or anilist_entry.get("source") or "",
            "genres": jikan_entry.get("genres") or anilist_entry.get("genres") or "",
            "origin": anilist_entry.get("origin") or jikan_entry.get("origin") or "",
            "premiered_on": jikan_entry.get("premiered_on") or anilist_entry.get("premiered_on"),
            "broadcast_day": jikan_entry.get("broadcast_day") or "",
            "next_airing_at": anilist_entry.get("next_airing_at"),
            "next_episode": anilist_entry.get("next_episode"),
            "synopsis": jikan_entry.get("synopsis") or anilist_entry.get("synopsis") or "",
            "cover_url": anilist_entry.get("cover_url") or jikan_entry.get("cover_url") or "",
            "mal_url": jikan_entry.get("mal_url") or anilist_entry.get("mal_url") or "",
            "anilist_url": anilist_entry.get("anilist_url") or "",
            "relations": anilist_entry.get("relations") or jikan_entry.get("relations") or [],
            "isekai_type": anilist_entry.get("isekai_type") or jikan_entry.get("isekai_type") or "standard",
            "_al_isekai_rank": anilist_entry.get("_al_isekai_rank", 0),
            "_al_reincarnation_rank": anilist_entry.get("_al_reincarnation_rank", 0),
            "discovered_via": sorted(
                set(jikan_entry.get("discovered_via", [])) | set(anilist_entry.get("discovered_via", []))
            ),
        }
    else:
        raise ValueError("Cannot merge two empty entries")

    merged["is_sequel"] = any(rel.get("relation_type") == "PREQUEL" for rel in merged.get("relations") or [])
    return merged


def merge_and_filter_entries(
    jikan_raw: list[dict[str, Any]],
    anilist_raw: list[dict[str, Any]],
    *,
    allowed_formats: set[str] | None = None,
    jikan_relation_lookup: Callable[[int], list[dict[str, Any]]] | None = None,
) -> list[dict[str, Any]]:
    """Merge normalized Jikan and AniList records, fetch missing relations, and filter formats."""
    anilist_norm = [normalize_anilist_entry(item) for item in anilist_raw]
    al_by_mal: dict[int, dict[str, Any]] = {}
    al_by_title: dict[str, dict[str, Any]] = {}
    for entry in anilist_norm:
        if entry.get("mal_id"):
            al_by_mal[entry["mal_id"]] = entry
        for t in (entry.get("title"), entry.get("title_english")):
            key = _title_key(t)
            if key and key not in al_by_title:
                al_by_title[key] = entry

    matched_al_ids: set[int] = set()
    merged_entries: list[dict[str, Any]] = []

    for raw in jikan_raw:
        jikan_fmt = _normalize_format(raw.get("type"))
        if allowed_formats and jikan_fmt != "UNKNOWN" and jikan_fmt not in allowed_formats:
            continue

        mal_id = raw.get("mal_id")
        al_match = al_by_mal.get(mal_id) if mal_id else None
        if al_match is None:
            for candidate in (raw.get("title"), raw.get("title_english")):
                key = _title_key(candidate)
                if key and key in al_by_title and al_by_title[key].get("mal_id") in (None, mal_id):
                    al_match = al_by_title[key]
                    break

        relations: list[dict[str, Any]] = []
        if al_match is not None and al_match.get("anilist_id") is not None:
            matched_al_ids.add(al_match["anilist_id"])
        elif jikan_relation_lookup is not None and mal_id:
            relations = jikan_relation_lookup(mal_id)

        jikan_norm = normalize_jikan_entry(raw, relations=relations)
        merged_entries.append(_merge_entry(jikan_norm, al_match))

    for entry in anilist_norm:
        if entry.get("anilist_id") in matched_al_ids:
            continue
        merged_entries.append(_merge_entry(None, entry))

    if allowed_formats:
        merged_entries = [e for e in merged_entries if e.get("format") in allowed_formats]

    merged_entries.sort(key=lambda e: (e.get("premiered_on") or "9999-99-99", (e.get("title") or "").lower()))
    return merged_entries


def load_verified_isekai_map(db_path: Path) -> dict[int, str]:
    """Load historical verified isekai IDs -> isekai_type from the offline database."""
    verified: dict[int, str] = {}
    if not db_path.exists():
        return verified
    try:
        data = json.loads(db_path.read_text(encoding="utf-8"))
        for e in data.get("entries") or []:
            itype = e.get("isekai_type") or "standard"
            for eid in (e.get("anilist_id"), e.get("mal_id")):
                if eid:
                    verified[eid] = itype
    except (OSError, json.JSONDecodeError):
        pass
    return verified


def fetch_jikan_anime(
    mal_id: int,
    *,
    request_fn: RequestFn = request_json,
    limiter: RateLimiter | None = None,
    etag_cache: ETagCache | None = None,
) -> dict[str, Any] | None:
    """Fetch a single anime entry from Jikan v4 (or MAL API v2 if MAL_CLIENT_ID is set)."""
    mal_client_id = os.environ.get("MAL_CLIENT_ID", "").strip()
    if mal_client_id:
        url = f"{MAL_V2_BASE_URL}/anime/{mal_id}?fields=id,title,genres,broadcast,mean,start_date"
        try:
            body = request_fn(url, headers={"X-MAL-CLIENT-ID": mal_client_id}, limiter=limiter)
        except RuntimeError:
            return None
        return body if isinstance(body, dict) and body.get("id") else None

    url = f"{JIKAN_BASE_URL}/anime/{mal_id}"
    req_kwargs: dict[str, Any] = {"limiter": limiter}
    if etag_cache is not None:
        req_kwargs["etag_cache"] = etag_cache
    try:
        body = request_fn(url, **req_kwargs)
    except RuntimeError:
        return None
    data = body.get("data")
    return data if isinstance(data, dict) else None


def crosscheck_jikan_entries(
    entries: list[dict[str, Any]],
    *,
    tag_name: str = DEFAULT_TAG,
    mal_genre_id: int | None = DEFAULT_MAL_GENRE_ID,
    request_fn: RequestFn = request_json,
    limiter: RateLimiter | None = None,
    etag_cache: ETagCache | None = None,
) -> None:
    """Check AniList-only candidates with mal_id against MAL/Jikan so seasonal chart misses still confirm."""
    for e in entries:
        discovered = set(e.get("discovered_via") or [])
        if {"jikan", "mal"} & discovered:
            continue
        mal_id = e.get("mal_id")
        if not mal_id or (e.get("_al_isekai_rank") or 0) < 40:
            continue
        genre_set = {g.strip() for g in (e.get("genres") or "").split(",") if g.strip()}
        if not (genre_set & {"Fantasy", "Sci-Fi", "Supernatural"}):
            continue

        raw = fetch_jikan_anime(
            int(mal_id),
            request_fn=request_fn,
            limiter=limiter,
            etag_cache=etag_cache,
        )
        if not raw or not matches_mal_tag(raw, tag_name=tag_name, mal_genre_id=mal_genre_id):
            continue

        via = "mal" if "mean" in raw and "themes" not in raw else "jikan"
        e["discovered_via"] = sorted(discovered | {via})
        if via == "jikan":
            if not e.get("broadcast_day"):
                e["broadcast_day"] = (raw.get("broadcast") or {}).get("day") or ""
            if e.get("score") is None and raw.get("score") is not None:
                e["score"] = raw.get("score")
            if not e.get("premiered_on"):
                e["premiered_on"] = ((raw.get("aired") or {}).get("from") or "")[:10] or None


def _is_non_jp_reincarnation(entry: dict[str, Any]) -> bool:
    """Return True for non-JP titles (e.g. CN donghua) carrying both Isekai >= 40 and Reincarnation >= 60."""
    origin = (entry.get("origin") or "").strip().upper()
    return (
        bool(origin)
        and origin != "JP"
        and (entry.get("_al_isekai_rank") or 0) >= 40
        and (entry.get("_al_reincarnation_rank") or 0) >= 60
    )


VALID_ISEKAI_TYPES = {"standard", "reverse", "vrmmo_trapped"}


def _entry_override_candidates(entry: dict[str, Any]) -> list[str]:
    candidates: list[str] = []
    if entry.get("id"):
        candidates.append(str(entry["id"]))
    mal_id = entry.get("mal_id")
    if mal_id:
        candidates.extend([f"mal-{mal_id}", f"mal:{mal_id}", str(mal_id)])
    al_id = entry.get("anilist_id")
    if al_id:
        candidates.extend([f"al-{al_id}", f"al:{al_id}", str(al_id)])
    return candidates


def _lookup_override(mapping: dict[str, Any] | None, entry: dict[str, Any]) -> tuple[bool, Any]:
    if not mapping:
        return False, None
    for key in _entry_override_candidates(entry):
        if key in mapping:
            return True, mapping[key]
    return False, None


def is_force_included(entry: dict[str, Any], overrides: dict[str, dict[str, Any]] | None) -> bool:
    if not overrides:
        return False
    found, val = _lookup_override(overrides.get("force_include"), entry)
    return found and bool(val)


def filter_post_merge_entries(
    entries: list[dict[str, Any]],
    verified_isekai_map: dict[int, str],
    *,
    use_isekai_classifier: bool = True,
    exclude_nsfw: bool = False,
    require_mal_crosscheck: bool = True,
    overrides: dict[str, dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Apply curated overrides, franchise movie exclusion, prequel inheritance, genre floor, and NSFW filter."""
    verified_ids = set(verified_isekai_map.keys())
    kept: list[dict[str, Any]] = []
    force_include = (overrides or {}).get("force_include") or {}
    force_exclude = (overrides or {}).get("force_exclude") or {}
    type_overrides = (overrides or {}).get("type_overrides") or {}

    for e in entries:
        excl_found, excl_val = _lookup_override(force_exclude, e)
        if excl_found and bool(excl_val):
            continue

        incl_found, incl_val = _lookup_override(force_include, e)
        forced_in = incl_found and bool(incl_val)

        genre_set = {g.strip() for g in (e.get("genres") or "").split(",") if g.strip()}
        if exclude_nsfw and "Hentai" in genre_set and not forced_in:
            continue

        if use_isekai_classifier and not forced_in:
            if e.get("format") in {"MOVIE", "OVA", "SPECIAL"}:
                parents = [r for r in (e.get("relations") or []) if r.get("relation_type") == "PARENT"]
                parent_ids = [rid for r in parents for rid in (r.get("anilist_id"), r.get("mal_id")) if rid]
                if parent_ids and not any(pid in verified_ids for pid in parent_ids):
                    continue

            inherited_type = None
            for r in e.get("relations") or []:
                if r.get("relation_type") in ("PREQUEL", "PARENT"):
                    for rid in (r.get("anilist_id"), r.get("mal_id")):
                        if rid and rid in verified_isekai_map:
                            inherited_type = verified_isekai_map[rid]
                            break
                if inherited_type:
                    break

            if inherited_type:
                e["isekai_type"] = inherited_type
            else:
                if not (genre_set & {"Fantasy", "Sci-Fi", "Supernatural"}):
                    continue
                if require_mal_crosscheck and not ({"jikan", "mal"} & set(e.get("discovered_via") or [])):
                    al_rank = e.get("_al_isekai_rank") or 0
                    if al_rank < 75 and not _is_non_jp_reincarnation(e):
                        continue

        if forced_in and isinstance(incl_val, dict):
            forced_type = str(incl_val.get("isekai_type") or "").strip().lower()
            if forced_type in VALID_ISEKAI_TYPES:
                e["isekai_type"] = forced_type

        t_found, t_val = _lookup_override(type_overrides, e)
        if t_found and t_val:
            raw_type = t_val.get("isekai_type") if isinstance(t_val, dict) else t_val
            clean_type = str(raw_type or "").strip().lower()
            if clean_type in VALID_ISEKAI_TYPES:
                e["isekai_type"] = clean_type

        e.pop("_al_isekai_rank", None)
        e.pop("_al_reincarnation_rank", None)
        kept.append(e)

    return kept


def build_dataset(
    season: str,
    year: int,
    sources: list[str],
    entries: list[dict[str, Any]],
    *,
    tag: str = DEFAULT_TAG,
    tag_slug: str | None = None,
    generated_at: str | None = None,
) -> dict[str, Any]:
    """Wrap merged seasonal entries into the release JSON envelope."""
    slug = str(year) if season.upper() == "ALL" else f"{season.lower()}-{year}"
    resolved_slug = tag_slug or (_NON_ALNUM_RE.sub("-", tag.lower()).strip("-") or "isekai")
    timestamp = generated_at or dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {
        "tag": tag,
        "tag_slug": resolved_slug,
        "season": season.upper(),
        "year": year,
        "slug": slug,
        "generated_at": timestamp,
        "sources": sources,
        "count": len(entries),
        "entries": entries,
    }


def _format_relations_summary(relations: list[dict[str, Any]]) -> str:
    if not relations:
        return "—"
    parts = [f"{r.get('relation_type', 'OTHER')}: {r.get('title', '')}" for r in relations[:4]]
    if len(relations) > 4:
        parts.append(f"+{len(relations) - 4} more")
    return "; ".join(parts)


_AIRING_STATUS_BADGES = {
    "RELEASING": ("Releasing", "brightgreen"),
    "CURRENTLY AIRING": ("Releasing", "brightgreen"),
    "CURRENTLY_AIRING": ("Releasing", "brightgreen"),
    "NOT_YET_RELEASED": ("Upcoming", "blue"),
    "NOT YET AIRED": ("Upcoming", "blue"),
    "NOT_YET_AIRED": ("Upcoming", "blue"),
    "FINISHED": ("Finished", "lightgrey"),
    "FINISHED AIRING": ("Finished", "lightgrey"),
    "FINISHED_AIRING": ("Finished", "lightgrey"),
    "HIATUS": ("Hiatus", "orange"),
    "CANCELLED": ("Cancelled", "red"),
}


def format_airing_status_badge(status: str | None) -> str:
    """Return a compact shields.io status badge for current/upcoming season tables."""
    if not status:
        return ""
    norm = status.strip().upper()
    info = _AIRING_STATUS_BADGES.get(norm)
    if not info:
        return ""
    label, color = info
    return f"![{label}](https://img.shields.io/badge/{label}-{color}?style=flat-square)"


def format_premiere_for_markdown(
    premiered_on: str | None,
    broadcast_day: str | None = None,
    *,
    status: str | None = None,
    include_status: bool = False,
) -> str:
    """Format premiere date, optional broadcast day, and optional airing status badge."""
    if not premiered_on:
        schedule = "TBA"
    else:
        schedule = premiered_on
        if broadcast_day:
            schedule = f"{schedule} ({broadcast_day})"
    if include_status:
        badge = format_airing_status_badge(status)
        if badge:
            return f"{schedule} {badge}"
    return schedule


def render_markdown(
    dataset: dict[str, Any],
    *,
    include_type_column: bool | None = None,
    current_year: int | None = None,
) -> str:
    """Render GitHub Release notes Markdown from a seasonal dataset."""
    entries = sorted(
        dataset["entries"],
        key=lambda e: (e.get("premiered_on") or "9999-99-99", (e.get("title") or "").lower()),
    )
    tag_label = dataset.get("tag") or DEFAULT_TAG
    show_type = (tag_label.strip().lower() == "isekai") if include_type_column is None else include_type_column
    season_title = f"{dataset['season'].title()} {dataset['year']}"
    resolved_current_year = dt.datetime.now(dt.timezone.utc).year if current_year is None else current_year
    include_premiere = int(dataset["year"]) >= resolved_current_year
    sequel_count = sum(
        1 for e in entries if any(r.get("relation_type") in DERIVATIVE_RELATION_TYPES for r in (e.get("relations") or []))
    )
    new_count = len(entries) - sequel_count

    lines = [
        f"# Seasonal {tag_label} List — {season_title}",
        "",
        f"- **Total entries:** {len(entries)} ({new_count} brand-new / {sequel_count} sequels or continuations)",
        f"- **Sources:** {', '.join(dataset['sources'])}",
        f"- **Generated (UTC):** `{dataset['generated_at']}`",
        "",
    ]

    if not entries:
        lines.append(f"_No seasonal {tag_label.lower()} entries matched the selected filters._")
        lines.append("")
        return "\n".join(lines)

    headers = ["Cover", "Title"]
    if show_type:
        headers.append("Type")
    headers.extend(["Format", "Eps", "Score", "Studio", "Source", "Genres", "Origin"])
    if include_premiere:
        headers.append("Premiere / Broadcast")
    headers.extend(["Related", "Links"])

    lines.append("| " + " | ".join(headers) + " |")
    lines.append("| " + " | ".join(["---"] * len(headers)) + " |")

    type_labels = {"standard": "Standard", "reverse": "Reverse Isekai", "vrmmo_trapped": "VRMMO"}

    for e in entries:
        title = (e.get("title_english") or e.get("title") or "Untitled").replace("|", "\\|")
        type_label = type_labels.get(e.get("isekai_type") or "standard", "Standard")
        fmt = e.get("format") or "—"
        eps = str(e["episodes"]) if e.get("episodes") is not None else "?"
        score = f"{float(e['score']):.2f}" if e.get("score") is not None else "—"
        studio = (e.get("studio") or "—").replace("|", "\\|")
        source = (e.get("source") or "—").replace("|", "\\|")
        genres = (e.get("genres") or "—").replace("|", "\\|")
        origin = (e.get("origin") or "—").replace("|", "\\|")
        cover = f'<img src="{e["cover_url"]}" width="48" />' if e.get("cover_url") else "—"
        rels = [r for r in (e.get("relations") or []) if r.get("relation_type") in DERIVATIVE_RELATION_TYPES]
        if rels:
            rel_lines = []
            for r in rels:
                rel_type = r.get("relation_type", "RELATED")
                rel_title = (r.get("title") or "").replace("|", "\\|")
                rel_lines.append(f"{rel_type}: {rel_title}")
            rel_summary = "<br>".join(rel_lines)
        else:
            rel_summary = "New Anime"

        links = []
        if e.get("mal_url"):
            links.append(f"[MAL]({e['mal_url']})")
        if e.get("anilist_url"):
            links.append(f"[AniList]({e['anilist_url']})")
        links_str = " · ".join(links) if links else "—"

        row = [cover, title]
        if show_type:
            row.append(type_label)
        row.extend([fmt, eps, score, studio, source, genres, origin])
        if include_premiere:
            row.append(
                format_premiere_for_markdown(
                    e.get("premiered_on"),
                    e.get("broadcast_day"),
                    status=e.get("status"),
                    include_status=True,
                )
            )
        row.extend([rel_summary, links_str])
        lines.append("| " + " | ".join(row) + " |")

    lines.append("")
    return "\n".join(lines)


def _mal_series_type(fmt: str | None) -> str:
    mapping = {
        "TV": "TV",
        "OVA": "OVA",
        "MOVIE": "Movie",
        "SPECIAL": "Special",
        "ONA": "ONA",
        "MUSIC": "Music",
    }
    return mapping.get((fmt or "").upper(), "TV")


def render_mal_xml(entries: list[dict[str, Any]]) -> str:
    """Render a MyAnimeList-compatible XML import document for entries with a mal_id."""
    root = ET.Element("myanimelist")
    myinfo = ET.SubElement(root, "myinfo")
    ET.SubElement(myinfo, "user_export_type").text = "1"

    for e in entries:
        mal_id = e.get("mal_id")
        if not mal_id:
            continue
        anime = ET.SubElement(root, "anime")
        ET.SubElement(anime, "series_animedb_id").text = str(mal_id)
        ET.SubElement(anime, "series_title").text = e.get("title") or e.get("title_english") or ""
        ET.SubElement(anime, "series_type").text = _mal_series_type(e.get("format"))
        ET.SubElement(anime, "series_episodes").text = str(e.get("episodes") or 0)
        ET.SubElement(anime, "my_watched_episodes").text = "0"
        ET.SubElement(anime, "my_score").text = "0"
        ET.SubElement(anime, "my_status").text = "Plan to Watch"
        ET.SubElement(anime, "update_on_import").text = "1"

    ET.indent(root, space="  ")
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n"


def _write_if_changed(path: Path, content: str) -> None:
    if path.exists():
        try:
            if path.read_text(encoding="utf-8") == content:
                return
        except OSError:
            pass
    offline_db.atomic_write_text(path, content)


def write_outputs(
    dataset: dict[str, Any],
    out_dir: Path,
    *,
    include_mal_xml: bool = False,
    include_type_column: bool | None = None,
    upstream_failed: bool = False,
) -> dict[str, Path]:
    """Write .json, .csv, .md, and optional .xml artifacts to out_dir atomically, skipping no-ops."""
    out_dir.mkdir(parents=True, exist_ok=True)
    slug = dataset["slug"]
    tag_slug = dataset.get("tag_slug") or "isekai"
    prefix = f"{tag_slug}-{slug}"
    written: dict[str, Path] = {}

    json_path = out_dir / f"{prefix}.json"
    if upstream_failed and json_path.exists():
        print(
            f"Warning: Refusing to overwrite existing {json_path} because an upstream fetch failed.",
            file=sys.stderr,
        )
        return written

    effective_dataset = dict(dataset)
    json_unchanged = False
    if json_path.exists():
        try:
            existing_text = json_path.read_text(encoding="utf-8")
            if offline_db._json_equal_ignoring_timestamp(existing_text, dataset):
                existing_obj = json.loads(existing_text)
                if existing_obj.get("generated_at"):
                    effective_dataset["generated_at"] = existing_obj["generated_at"]
                    dataset["generated_at"] = existing_obj["generated_at"]
                json_unchanged = True
        except (OSError, json.JSONDecodeError):
            pass

    if not json_unchanged:
        json_text = json.dumps(effective_dataset, indent=2, ensure_ascii=False) + "\n"
        offline_db.atomic_write_text(json_path, json_text)
    written["json"] = json_path

    csv_buf = io.StringIO()
    writer = csv.writer(csv_buf)
    writer.writerow(
        [
            "id",
            "mal_id",
            "anilist_id",
            "title",
            "title_english",
            "format",
            "episodes",
            "score",
            "studio",
            "source",
            "genres",
            "origin",
            "status",
            "premiered_on",
            "is_sequel",
            "relations",
            "mal_url",
            "anilist_url",
        ]
    )
    for e in effective_dataset["entries"]:
        writer.writerow(
            [
                e.get("id", ""),
                e.get("mal_id") or "",
                e.get("anilist_id") or "",
                e.get("title", ""),
                e.get("title_english", ""),
                e.get("format", ""),
                e.get("episodes") if e.get("episodes") is not None else "",
                e.get("score") if e.get("score") is not None else "",
                e.get("studio", ""),
                e.get("source", ""),
                e.get("genres", ""),
                e.get("origin", ""),
                e.get("status", ""),
                e.get("premiered_on") or "",
                "true" if e.get("is_sequel") else "false",
                _format_relations_summary(e.get("relations") or []),
                e.get("mal_url", ""),
                e.get("anilist_url", ""),
            ]
        )
    csv_path = out_dir / f"{prefix}.csv"
    _write_if_changed(csv_path, csv_buf.getvalue())
    written["csv"] = csv_path

    md_path = out_dir / f"{prefix}.md"
    md_text = render_markdown(effective_dataset, include_type_column=include_type_column)
    _write_if_changed(md_path, md_text)
    written["md"] = md_path

    if include_mal_xml:
        xml_path = out_dir / f"mal-import-{prefix}.xml"
        xml_text = render_mal_xml(effective_dataset["entries"])
        _write_if_changed(xml_path, xml_text)
        written["xml"] = xml_path

    return written


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate seasonal anime lists and cumulative offline databases from Jikan/MAL and AniList."
    )
    parser.add_argument(
        "--config",
        type=Path,
        help="Path to JSON config file (defaults to repo-root config.json if present).",
    )
    parser.add_argument(
        "--tag",
        default=None,
        help=f"Target genre or tag name (default from config.json or {DEFAULT_TAG}; e.g. Fantasy, Romance, Mecha).",
    )
    parser.add_argument(
        "--mal-genre-id",
        type=int,
        default=None,
        help=f"Optional MyAnimeList genre/theme ID for Jikan (defaults to config.json or {DEFAULT_MAL_GENRE_ID} for Isekai).",
    )
    parser.add_argument(
        "--season",
        choices=["winter", "spring", "summer", "fall"],
        help="Target anime season (defaults to current calendar quarter).",
    )
    parser.add_argument("--year", type=int, help="Target year (defaults to current year).")
    parser.add_argument(
        "--next-season",
        action="store_true",
        help="Advance one quarter past the resolved/current season.",
    )
    parser.add_argument(
        "--source",
        choices=["both", "jikan", "anilist"],
        default="both",
        help="Metadata source(s) to query (default: both).",
    )
    parser.add_argument(
        "--formats",
        default=None,
        help="Comma-separated formats to keep (default from config.json or TV,ONA,MOVIE,OVA,SPECIAL).",
    )
    parser.add_argument(
        "--include-continuing",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Include multi-cour shows continuing from previous seasons.",
    )
    parser.add_argument(
        "--include-adult",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Include 18+/adult-rated entries (default from config.json or True).",
    )
    parser.add_argument(
        "--exclude-nsfw",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Exclude entries with 'Hentai' in genres (default from config.json or False).",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        help="Output directory for seasonal artifacts (default: dist/<season>-<year>).",
    )
    parser.add_argument(
        "--mal-xml",
        action="store_true",
        help="Also emit mal-import-<tag>-<season>.xml (overwrites existing MAL entries on import).",
    )
    parser.add_argument(
        "--compile-year",
        action="store_true",
        help="Fetch all 4 seasons of --year and compile into a single <tag>-<year> dataset.",
    )
    parser.add_argument(
        "--update-db",
        action="store_true",
        help="Upsert fetched entries into the master offline database (.json and .jsonl).",
    )
    parser.add_argument(
        "--db-dir",
        type=Path,
        default=None,
        help="Directory for master offline database files (default from config.json or data/).",
    )
    parser.add_argument(
        "--db-name",
        default=None,
        help="Base filename for master offline database (default from config.json or <tag>-offline-database).",
    )
    parser.add_argument(
        "--sqlite-out",
        type=Path,
        default=None,
        help="Optional output path to export an indexed SQLite (.sqlite) database.",
    )
    parser.add_argument(
        "--overrides",
        type=Path,
        default=None,
        help="Path to curated overrides.json (defaults to repo-root overrides.json if present).",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Re-scrape completed past years even if archived data already exists.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Fetch and print summary without writing output files.",
    )
    return parser.parse_args(argv)


def resolve_effective_settings(args: argparse.Namespace, config: dict[str, Any]) -> dict[str, Any]:
    """Merge CLI flags with config.json defaults cleanly."""
    config_tag = config.get("tag")
    raw_tag = args.tag if args.tag is not None else config_tag
    tag_matches_config = (
        args.tag is None
        or (config_tag is not None and args.tag.strip().lower() == str(config_tag).strip().lower())
    )

    if args.mal_genre_id is not None:
        raw_mal_id = args.mal_genre_id
    elif tag_matches_config:
        raw_mal_id = config.get("mal_genre_id")
    else:
        raw_mal_id = None

    tag_name, mal_genre_id, tag_slug = resolve_tag_filter(raw_tag, raw_mal_id)

    if args.formats is not None:
        formats_raw = [fmt.strip().upper() for fmt in args.formats.split(",") if fmt.strip()]
    elif isinstance(config.get("formats"), list):
        formats_raw = [str(fmt).strip().upper() for fmt in config["formats"] if str(fmt).strip()]
    else:
        formats_raw = list(DEFAULT_FORMATS)

    include_continuing = (
        args.include_continuing
        if args.include_continuing is not None
        else bool(config.get("include_continuing", False))
    )
    include_adult = (
        args.include_adult
        if args.include_adult is not None
        else bool(config.get("include_adult", True))
    )
    exclude_nsfw = (
        args.exclude_nsfw
        if args.exclude_nsfw is not None
        else bool(config.get("exclude_nsfw", False))
    )
    isekai_classification = (
        bool(config.get("isekai_classification", True))
        and tag_name.strip().lower() == "isekai"
    )

    db_dir = args.db_dir or Path(config.get("database_dir") or "data")
    if args.db_name:
        db_name = args.db_name
    elif tag_matches_config and config.get("database_name"):
        db_name = str(config["database_name"])
    else:
        db_name = f"{tag_slug}-offline-database"

    repo_url = str(config.get("repo_url") or "https://github.com/Airless-KV/isekai-darudere")

    return {
        "tag_name": tag_name,
        "mal_genre_id": mal_genre_id,
        "tag_slug": tag_slug,
        "allowed_formats": set(formats_raw),
        "include_continuing": include_continuing,
        "include_adult": include_adult,
        "exclude_nsfw": exclude_nsfw,
        "isekai_classification": isekai_classification,
        "db_dir": db_dir,
        "db_name": db_name,
        "repo_url": repo_url,
    }


def expand_anilist_prequels(
    entries: list[dict[str, Any]],
    *,
    request_fn: RequestFn = request_json,
    limiter: RateLimiter | None = None,
    max_depth: int = 8,
) -> None:
    """Walk AniList PREQUEL chains so multi-season shows include all earlier prequels."""
    query = """
    query ($id: Int) {
      Media(id: $id, type: ANIME) {
        relations {
          edges {
            relationType
            node {
              id
              idMal
              type
              title { romaji english }
            }
          }
        }
      }
    }
    """
    cache: dict[int, list[dict[str, Any]]] = {}

    for entry in entries:
        rels = entry.get("relations") or []
        seen_ids = {r.get("anilist_id") for r in rels if r.get("anilist_id")}
        queue = [r.get("anilist_id") for r in rels if r.get("relation_type") == "PREQUEL" and r.get("anilist_id")]
        depth = 0

        while queue and depth < max_depth:
            next_queue: list[int] = []
            for al_id in queue:
                if al_id not in cache:
                    try:
                        resp = request_fn(
                            ANILIST_URL,
                            method="POST",
                            payload={"query": query, "variables": {"id": al_id}},
                            limiter=limiter,
                        )
                        edges = (((resp.get("data") or {}).get("Media") or {}).get("relations") or {}).get("edges") or []
                        cache[al_id] = [
                            {
                                "relation_type": edge.get("relationType"),
                                "mal_id": (edge.get("node") or {}).get("idMal"),
                                "anilist_id": (edge.get("node") or {}).get("id"),
                                "title": ((edge.get("node") or {}).get("title") or {}).get("english")
                                or ((edge.get("node") or {}).get("title") or {}).get("romaji")
                                or "",
                            }
                            for edge in edges
                            if (edge.get("node") or {}).get("type") == "ANIME" and edge.get("relationType") == "PREQUEL"
                        ]
                    except Exception:
                        cache[al_id] = []

                for preq in cache[al_id]:
                    pid = preq.get("anilist_id")
                    if pid and pid not in seen_ids:
                        seen_ids.add(pid)
                        rels.append(preq)
                        next_queue.append(pid)
            queue = next_queue
            depth += 1


def filter_leftovers_via_gemini(
    leftovers: list[dict[str, Any]],
    api_key: str,
    *,
    request_fn: RequestFn = request_json,
    limiter: RateLimiter | None = None,
    batch_size: int = 20,
) -> list[dict[str, Any]]:
    """Batch-verify single-source leftover entries with Gemini (gemma-4-31b-it fallback)."""
    kept: list[dict[str, Any]] = []
    for i in range(0, len(leftovers), batch_size):
        chunk = leftovers[i : i + batch_size]
        items = [
            {
                "idx": idx,
                "title": e.get("title_english") or e.get("title") or "Unknown",
                "synopsis": e.get("synopsis") or "",
            }
            for idx, e in enumerate(chunk)
        ]
        prompt = (
            "You are an anime genre classifier. Determine whether each anime below is a TRUE ISEKAI.\n\n"
            "DEFINITION — TRUE ISEKAI requires ALL of these:\n"
            "1. A character is transported, summoned, or reborn FROM one distinct world INTO a genuinely different world.\n"
            "2. The destination world has fundamentally different rules (e.g., medieval fantasy vs. modern Earth).\n"
            "3. The character retains memories or awareness of their previous world.\n\n"
            "EXCLUDE (mark is_isekai: false) any anime that ONLY matches these patterns:\n"
            "• SAME-WORLD TIME SKIP / RESURRECTION — character dies and is revived far in the future of the SAME "
            "world (e.g., Demon Lord 2099, Trigun, Dr. Stone, Astra Lost in Space).\n"
            "• VIRTUAL REALITY / GAME WORLD — character is trapped in or playing a VR game, MMO, or digital space "
            "while their real body stays in the original world (e.g., Sword Art Online, .hack, Accel World).\n"
            "• REVERSE-ISEKAI — a fantasy/other-world being comes TO modern Earth, not FROM it "
            "(e.g., The Devil is a Part-Timer!, Jahy-sama, Miss Kobayashi's Dragon Maid).\n"
            "• DREAM / HALLUCINATION / MENTAL WORLD — character enters a dream, mindscape, or illusory world that "
            "is not a real, persistent alternate world.\n"
            "• AFTERLIFE ONLY — character dies and goes to heaven, hell, or limbo without being reborn into a "
            "living world with a new life (pure afterlife settings like Angel Beats).\n"
            "• TIME TRAVEL (SAME WORLD) — character travels to the past or future of their own world without "
            "crossing into a different one (e.g., Steins;Gate, Erased, Tokyo Revengers, Re:LIFE).\n"
            "• PARALLEL EARTH — character visits an alternate version of modern Earth that is essentially the same "
            "type of world, not a fundamentally different one.\n"
            "• NATIVE FANTASY — all characters are native to the fantasy world; nobody was transported from elsewhere "
            "(e.g., Frieren, Fairy Tail, One Piece).\n"
            "• SUMMONED CREATURE / FAMILIAR — a creature is summoned as a tool or pet, but the story is not about "
            "that creature adapting to a new world.\n"
            "• SPACE TRAVEL / STRANDED ON ALIEN PLANET — characters travel to another planet via spaceship or "
            "technology, not via magical/supernatural transportation (e.g., Kanata no Astra).\n\n"
            "Return ONLY a JSON array of objects: [{\"idx\": 0, \"is_isekai\": true}, ...].\n\n"
            f"{json.dumps(items, ensure_ascii=False)}"
        )
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json"},
        }
        verdicts: dict[int, bool] | None = None
        for model in ("gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemma-4-31b-it"):
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={urllib.parse.quote(api_key)}"
            try:
                resp = request_fn(url, method="POST", payload=payload, limiter=limiter)
                raw_text = (
                    ((((resp.get("candidates") or [{}])[0]).get("content") or {}).get("parts") or [{}])[0]
                ).get("text", "")
                parsed = json.loads(raw_text)
                if isinstance(parsed, list):
                    verdicts = {int(r["idx"]): bool(r["is_isekai"]) for r in parsed if "idx" in r and "is_isekai" in r}
                    break
            except Exception as exc:
                print(f"Warning: Gemini ({model}) batch check failed: {exc}", file=sys.stderr)

        for idx, e in enumerate(chunk):
            if verdicts is None or verdicts.get(idx, True):
                kept.append(e)
    return kept


def is_completed_year_archived(
    year: int,
    season: str,
    *,
    current_year: int | None = None,
    out_json_path: Path | None = None,
    master_db: dict[str, Any] | None = None,
) -> bool:
    """Return True when year is completed (< current_year) and already archived on disk or in master_db."""
    resolved_current_year = dt.datetime.now(dt.timezone.utc).year if current_year is None else current_year
    if year >= resolved_current_year:
        return False
    if out_json_path is not None and out_json_path.exists():
        return True
    if master_db:
        covered = {str(s).strip().upper() for s in (master_db.get("seasons_covered") or []) if str(s).strip()}
        if season.strip().upper() == "ALL":
            return all(f"{s} {year}" in covered for s in SEASON_ORDER)
        return f"{season.strip().upper()} {year}" in covered
    return False


def main(argv: list[str] | None = None) -> int:
    global USER_AGENT
    args = parse_args(argv)
    config = offline_db.load_config(args.config)
    settings = resolve_effective_settings(args, config)
    overrides = offline_db.load_overrides(args.overrides)

    tag_name = settings["tag_name"]
    mal_genre_id = settings["mal_genre_id"]
    tag_slug = settings["tag_slug"]
    allowed_formats = settings["allowed_formats"]
    include_continuing = settings["include_continuing"]
    include_adult = settings["include_adult"]
    exclude_nsfw = settings["exclude_nsfw"]
    use_isekai_classifier = settings["isekai_classification"]
    db_dir: Path = settings["db_dir"]
    db_name: str = settings["db_name"]
    USER_AGENT = f"{db_name}/1.0 (+{settings['repo_url']})"
    db_json_path = db_dir / f"{db_name}.json"
    verified_isekai_map = load_verified_isekai_map(db_json_path)

    season, year = resolve_season(
        season=args.season,
        year=args.year,
        next_season=args.next_season,
    )
    if args.compile_year:
        season = "ALL"
        slug = str(year)
        target_seasons = ("WINTER", "SPRING", "SUMMER", "FALL")
    else:
        slug = f"{season.lower()}-{year}"
        target_seasons = (season,)

    out_dir = args.out_dir or Path("dist") / f"{tag_slug}-{slug}"
    out_json_path = out_dir / f"{tag_slug}-{slug}.json"
    existing_db_for_freeze = offline_db.load_master_db(db_json_path) if db_json_path.exists() else None
    if not args.force and is_completed_year_archived(
        year,
        season,
        out_json_path=out_json_path,
        master_db=existing_db_for_freeze,
    ):
        print(
            f"[SKIP] {season} {year} ({tag_name}) is a completed year and already archived "
            f"(use --force to re-scrape).",
            flush=True,
        )
        return 0

    # Pace Jikan at ~1 req/s (well below 3 req/s & 60 req/min) to avoid 429s
    jikan_limiter = RateLimiter(1.5)
    anilist_limiter = RateLimiter(0.75)
    jikan_etag_cache = ETagCache(Path(".cache/jikan-etags.json") if not args.dry_run else None)
    force_include_ids = {
        str(k).strip()
        for k, v in (overrides.get("force_include") or {}).items()
        if v
    }

    sources_used_set: list[str] = []
    source_errors: list[str] = []
    all_entries: list[dict[str, Any]] = []
    seen_keys: set[tuple[Any, ...]] = set()

    for cur_season in target_seasons:
        jikan_raw: list[dict[str, Any]] = []
        anilist_raw: list[dict[str, Any]] = []
        cur_sources: list[str] = []

        if args.source in ("both", "jikan"):
            print(f"[{cur_season} {year}] Fetching Jikan...", flush=True)
            try:
                jikan_kwargs: dict[str, Any] = {
                    "tag_name": tag_name,
                    "mal_genre_id": mal_genre_id,
                    "include_continuing": include_continuing,
                    "include_adult": include_adult,
                    "limiter": jikan_limiter,
                }
                if jikan_etag_cache.cache_path is not None:
                    jikan_kwargs["etag_cache"] = jikan_etag_cache
                if force_include_ids:
                    jikan_kwargs["force_include_ids"] = force_include_ids
                jikan_raw = fetch_jikan_season(year, cur_season, **jikan_kwargs)
                cur_sources.append("jikan")
                if "jikan" not in sources_used_set:
                    sources_used_set.append("jikan")
                print(f"[{cur_season} {year}] Jikan: {len(jikan_raw)} entries", flush=True)
            except RuntimeError as exc:
                source_errors.append(f"jikan: {exc}")
                print(f"Warning: Jikan fetch failed ({exc})", file=sys.stderr)

        if args.source in ("both", "anilist"):
            print(f"[{cur_season} {year}] Fetching AniList...", flush=True)
            try:
                anilist_raw = fetch_anilist_season(
                    year,
                    cur_season,
                    tag_name=tag_name,
                    include_continuing=include_continuing,
                    include_adult=include_adult,
                    limiter=anilist_limiter,
                )
                cur_sources.append("anilist")
                if "anilist" not in sources_used_set:
                    sources_used_set.append("anilist")
                print(f"[{cur_season} {year}] AniList: {len(anilist_raw)} entries", flush=True)
            except RuntimeError as exc:
                source_errors.append(f"anilist: {exc}")
                print(f"Warning: AniList fetch failed ({exc})", file=sys.stderr)

        if not cur_sources:
            continue

        def relation_fallback(mal_id: int) -> list[dict[str, Any]]:
            if "jikan" not in cur_sources:
                return []
            try:
                rel_kwargs: dict[str, Any] = {"limiter": jikan_limiter}
                if jikan_etag_cache.cache_path is not None:
                    rel_kwargs["etag_cache"] = jikan_etag_cache
                return fetch_jikan_relations(mal_id, **rel_kwargs)
            except RuntimeError as exc:
                print(f"Warning: failed to fetch Jikan relations for mal_id={mal_id}: {exc}", file=sys.stderr)
                return []

        season_entries = merge_and_filter_entries(
            jikan_raw,
            anilist_raw,
            allowed_formats=allowed_formats,
            jikan_relation_lookup=relation_fallback,
        )
        if anilist_raw:
            expand_anilist_prequels(season_entries, limiter=anilist_limiter)
        if use_isekai_classifier and "jikan" in cur_sources:
            cc_kwargs: dict[str, Any] = {
                "tag_name": tag_name,
                "mal_genre_id": mal_genre_id,
                "limiter": jikan_limiter,
            }
            if jikan_etag_cache.cache_path is not None:
                cc_kwargs["etag_cache"] = jikan_etag_cache
            crosscheck_jikan_entries(season_entries, **cc_kwargs)

        non_jp_reincarnation_ids: set[int] = set()
        for e in all_entries + season_entries:
            if len(e.get("discovered_via") or []) >= 2 or (e.get("_al_isekai_rank") or 0) >= 75:
                for eid in (e.get("anilist_id"), e.get("mal_id")):
                    if eid:
                        verified_isekai_map[eid] = e.get("isekai_type") or "standard"
            if _is_non_jp_reincarnation(e):
                for eid in (e.get("anilist_id"), e.get("mal_id")):
                    if eid:
                        non_jp_reincarnation_ids.add(eid)

        season_entries = filter_post_merge_entries(
            season_entries,
            verified_isekai_map,
            use_isekai_classifier=use_isekai_classifier,
            exclude_nsfw=exclude_nsfw,
            require_mal_crosscheck=("jikan" in cur_sources),
            overrides=overrides,
        )
        for e in season_entries:
            for eid in (e.get("anilist_id"), e.get("mal_id")):
                if eid:
                    verified_isekai_map[eid] = e.get("isekai_type") or "standard"

        verified_types = verified_isekai_map

        gemini_key = os.environ.get("GEMINI_API_KEY", "").strip()
        if use_isekai_classifier and gemini_key and len(cur_sources) >= 2:
            gemini_limiter = RateLimiter(4.2)
            both = [e for e in season_entries if len(e.get("discovered_via") or []) >= 2]
            auto_kept: list[dict[str, Any]] = []
            to_check: list[dict[str, Any]] = []
            for e in season_entries:
                if len(e.get("discovered_via") or []) >= 2:
                    continue
                if is_force_included(e, overrides):
                    auto_kept.append(e)
                    continue
                if e.get("anilist_id") in non_jp_reincarnation_ids or e.get("mal_id") in non_jp_reincarnation_ids:
                    auto_kept.append(e)
                    continue
                inherited = None
                for r in e.get("relations") or []:
                    if r.get("relation_type") in ("PREQUEL", "PARENT"):
                        for rid in (r.get("anilist_id"), r.get("mal_id")):
                            if rid and rid in verified_types:
                                inherited = verified_types[rid]
                                break
                    if inherited:
                        break
                if inherited:
                    e["isekai_type"] = inherited
                    auto_kept.append(e)
                else:
                    to_check.append(e)
            if to_check:
                print(f"[{cur_season} {year}] Verifying {len(to_check)} single-source entries via Gemini...", flush=True)
                season_entries = both + auto_kept + filter_leftovers_via_gemini(to_check, gemini_key, limiter=gemini_limiter)
            else:
                season_entries = both + auto_kept

        for e in season_entries:
            e.setdefault("season", cur_season)
            e.setdefault("year", year)
            if not use_isekai_classifier:
                e.pop("isekai_type", None)
            k = (e.get("mal_id"), e.get("anilist_id"), e.get("title"))
            if k not in seen_keys:
                seen_keys.add(k)
                all_entries.append(e)

    jikan_etag_cache.save()

    sources_used = sources_used_set
    if not sources_used:
        print(f"Error: all requested sources failed ({'; '.join(source_errors)})", file=sys.stderr)
        return 1
    entries = all_entries
    entries.sort(key=lambda e: (e.get("premiered_on") or "9999-99-99", (e.get("title") or "").lower()))

    dataset = build_dataset(season, year, sources_used, entries, tag=tag_name, tag_slug=tag_slug)

    if args.dry_run:
        print(f"[dry-run] {season} {year} ({tag_name}): {dataset['count']} entries ({', '.join(sources_used)})")
        for e in entries:
            tag = "Sequel" if e.get("is_sequel") else "New"
            print(f"  - [{e['format']}] ({tag}) {e['title']} -> {e.get('mal_url') or e.get('anilist_url')}")
        return 0

    written = write_outputs(
        dataset,
        out_dir,
        include_mal_xml=args.mal_xml,
        include_type_column=use_isekai_classifier,
        upstream_failed=bool(source_errors),
    )
    if written:
        print(f"Generated {dataset['count']} {tag_name} entries for {season} {year}:")
        for kind, path in written.items():
            print(f"  - {kind}: {path}")

    master_db: dict[str, Any] | None = None
    if args.update_db:
        existing_db = offline_db.load_master_db(db_json_path)
        master_db = offline_db.upsert_entries(
            existing_db,
            entries,
            tag=tag_name,
            tag_slug=tag_slug,
            sources=sources_used,
            season=season,
            year=year,
            generated_at=dataset["generated_at"],
        )
        db_written = offline_db.write_master_db(master_db, db_dir, db_name)
        print(f"Updated offline database ({master_db['count']} total entries):")
        for kind, path in db_written.items():
            print(f"  - db.{kind}: {path}")

    if args.sqlite_out:
        if master_db is None:
            existing_db = offline_db.load_master_db(db_json_path)
            master_db = offline_db.upsert_entries(
                existing_db,
                entries,
                tag=tag_name,
                tag_slug=tag_slug,
                sources=sources_used,
                season=season,
                year=year,
                generated_at=dataset["generated_at"],
            )
        sqlite_path = offline_db.export_sqlite(master_db, args.sqlite_out)
        print(f"  - sqlite: {sqlite_path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
