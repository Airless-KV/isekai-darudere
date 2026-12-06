#!/usr/bin/env python3
"""Offline unit tests for generate_anime_db.py and offline_db.py."""

from __future__ import annotations

import csv
import datetime as dt
import io
import json
import sqlite3
import sys
import tempfile
import unittest
import urllib.error
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import generate_anime_db as gen  # noqa: E402
import generate_docs as docs  # noqa: E402
import offline_db  # noqa: E402


class SeasonResolutionTests(unittest.TestCase):
    def test_defaults_from_dates(self) -> None:
        self.assertEqual(gen.resolve_season(dt.date(2026, 1, 15)), ("WINTER", 2026))
        self.assertEqual(gen.resolve_season(dt.date(2026, 4, 1)), ("SPRING", 2026))
        self.assertEqual(gen.resolve_season(dt.date(2026, 8, 20)), ("SUMMER", 2026))
        self.assertEqual(gen.resolve_season(dt.date(2026, 11, 30)), ("FALL", 2026))

    def test_next_season_rollover(self) -> None:
        self.assertEqual(
            gen.resolve_season(dt.date(2026, 11, 30), next_season=True),
            ("WINTER", 2027),
        )
        self.assertEqual(
            gen.resolve_season(season="spring", year=2027, next_season=True),
            ("SUMMER", 2027),
        )

    def test_invalid_season_raises(self) -> None:
        with self.assertRaises(ValueError):
            gen.resolve_season(season="autumn", year=2026)

    def test_resolve_tag_filter(self) -> None:
        self.assertEqual(gen.resolve_tag_filter(), ("Isekai", 62, "isekai"))
        self.assertEqual(gen.resolve_tag_filter("Fantasy"), ("Fantasy", None, "fantasy"))
        self.assertEqual(
            gen.resolve_tag_filter("Slice of Life", 36),
            ("Slice of Life", 36, "slice-of-life"),
        )


class FilteringAndFetchTests(unittest.TestCase):
    def test_matches_mal_tag(self) -> None:
        self.assertTrue(gen.matches_mal_tag({"themes": [{"mal_id": 62, "name": "Isekai"}]}))
        self.assertTrue(gen.matches_mal_tag({"genres": [{"mal_id": 999, "name": "Isekai"}]}))
        self.assertFalse(gen.matches_mal_tag({"themes": [{"mal_id": 10, "name": "Fantasy"}]}))
        # Custom tag without mal_id=62 should not accidentally match Isekai
        self.assertFalse(
            gen.matches_mal_tag(
                {"themes": [{"mal_id": 62, "name": "Isekai"}]},
                tag_name="Fantasy",
                mal_genre_id=None,
            )
        )
        self.assertTrue(
            gen.matches_mal_tag(
                {"genres": [{"mal_id": 10, "name": "Fantasy"}]},
                tag_name="Fantasy",
                mal_genre_id=None,
            )
        )

    def test_anilist_uses_genre_in_for_official_genres_and_tag_in_for_tags(self) -> None:
        seen_vars: list[dict] = []

        def fake_req(url: str, **kwargs):
            seen_vars.append(kwargs["payload"]["variables"])
            return {"data": {"Page": {"pageInfo": {"hasNextPage": False}, "media": []}}}

        gen.fetch_anilist_season(2026, "fall", tag_name="Isekai", request_fn=fake_req)
        gen.fetch_anilist_season(2026, "fall", tag_name="Fantasy", request_fn=fake_req)
        gen.fetch_anilist_season(2026, "fall", tag_name="slice of life", request_fn=fake_req)

        self.assertEqual(seen_vars[0].get("tag"), ["Isekai"])
        self.assertNotIn("genre", seen_vars[0])
        self.assertEqual(seen_vars[2].get("genre"), ["Fantasy"])
        self.assertNotIn("tag", seen_vars[2])
        self.assertEqual(seen_vars[3].get("genre"), ["Slice of Life"])

    def test_fetch_jikan_season_paginates_filters_and_dedups(self) -> None:
        calls: list[str] = []

        def fake_req(url: str, **kwargs):
            calls.append(url)
            if "page=1" in url:
                return {
                    "pagination": {"has_next_page": True},
                    "data": [
                        {
                            "mal_id": 101,
                            "title": "Isekai Show A",
                            "themes": [{"mal_id": 62, "name": "Isekai"}],
                        },
                        {
                            "mal_id": 102,
                            "title": "Slice of Life Show",
                            "themes": [{"mal_id": 63, "name": "Iyashikei"}],
                        },
                    ],
                }
            return {
                "pagination": {"has_next_page": False},
                "data": [
                    {
                        "mal_id": 101,
                        "title": "Isekai Show A Duplicate",
                        "themes": [{"mal_id": 62, "name": "Isekai"}],
                    },
                    {
                        "mal_id": 103,
                        "title": "Isekai Show B",
                        "themes": [{"mal_id": 62, "name": "Isekai"}],
                    },
                ],
            }

        results = gen.fetch_jikan_season(2026, "fall", include_continuing=True, request_fn=fake_req)
        self.assertEqual([r["mal_id"] for r in results], [101, 103])
        self.assertEqual(len(calls), 2)
        self.assertIn("sfw=true", calls[0])
        self.assertIn("continuing=true", calls[0])

    def test_fetch_anilist_season_merges_continuing(self) -> None:
        def fake_req(url: str, **kwargs):
            variables = kwargs["payload"]["variables"]
            if variables.get("status") == "RELEASING":
                return {
                    "data": {
                        "Page": {
                            "pageInfo": {"hasNextPage": False},
                            "media": [{"id": 2001}, {"id": 2002}],
                        }
                    }
                }
            return {
                "data": {
                    "Page": {
                        "pageInfo": {"hasNextPage": False},
                        "media": [{"id": 2001}],
                    }
                }
            }

        results = gen.fetch_anilist_season(2026, "fall", include_continuing=True, request_fn=fake_req)
        self.assertEqual([m["id"] for m in results], [2001, 2002])


class MergeAndOutputTests(unittest.TestCase):
    def test_merge_jikan_and_anilist_with_relations_and_format_filter(self) -> None:
        jikan_raw = [
            {
                "mal_id": 5001,
                "title": "Reincarnated as a Debugger",
                "title_english": "Reincarnated as a Debugger",
                "type": "TV",
                "status": "Currently Airing",
                "episodes": 12,
                "aired": {"from": "2026-10-03T00:00:00+00:00"},
                "broadcast": {"day": "Saturdays"},
                "synopsis": "Debugs dungeon bugs.",
                "url": "https://myanimelist.net/anime/5001",
                "images": {"jpg": {"large_image_url": "https://cdn.example/5001.jpg"}},
                "themes": [{"mal_id": 62, "name": "Isekai"}],
            },
            {
                "mal_id": 5002,
                "title": "Jikan Only OVA & Co.",
                "type": "OVA",
                "episodes": 1,
                "aired": {"from": "2026-11-01T00:00:00+00:00"},
                "synopsis": "Bonus episode.",
                "url": "https://myanimelist.net/anime/5002",
                "themes": [{"mal_id": 62, "name": "Isekai"}],
            },
            {
                "mal_id": 5003,
                "title": "Excluded Music Video",
                "type": "Music",
                "themes": [{"mal_id": 62, "name": "Isekai"}],
            },
        ]

        anilist_raw = [
            {
                "id": 9001,
                "idMal": 5001,
                "title": {"romaji": "Debugger Tensei", "english": "Reincarnated as a Debugger"},
                "format": "TV",
                "status": "RELEASING",
                "episodes": 12,
                "startDate": {"year": 2026, "month": 10, "day": 3},
                "description": "<p>Clean <i>HTML</i> synopsis.</p>",
                "coverImage": {"extraLarge": "https://al.example/9001.jpg"},
                "siteUrl": "https://anilist.co/anime/9001",
                "nextAiringEpisode": {"airingAt": 1796515200, "episode": 9},
                "relations": {
                    "edges": [
                        {
                            "relationType": "PREQUEL",
                            "node": {
                                "id": 8000,
                                "idMal": 4000,
                                "type": "ANIME",
                                "format": "TV",
                                "status": "FINISHED",
                                "title": {"romaji": "Debugger S1", "english": "Debugger Season 1"},
                            },
                        },
                        {
                            "relationType": "ADAPTATION",
                            "node": {
                                "id": 7000,
                                "idMal": None,
                                "type": "MANGA",
                                "format": "NOVEL",
                                "status": "RELEASING",
                                "title": {"romaji": "Debugger LN"},
                            },
                        },
                    ]
                },
            },
            {
                "id": 9004,
                "idMal": None,
                "title": {"romaji": "AniList Exclusive ONA", "english": ""},
                "format": "ONA",
                "status": "NOT_YET_RELEASED",
                "episodes": 6,
                "startDate": {"year": 2026, "month": 12, "day": 15},
                "description": "Short spin-off.",
                "coverImage": {"large": "https://al.example/9004.jpg"},
                "siteUrl": "https://anilist.co/anime/9004",
                "relations": {"edges": []},
            },
        ]

        fallback_calls: list[int] = []

        def fake_relation_lookup(mal_id: int):
            fallback_calls.append(mal_id)
            return [
                {
                    "relation_type": "SEQUEL",
                    "mal_id": 5009,
                    "anilist_id": None,
                    "title": "Main Series",
                    "format": None,
                    "status": None,
                    "url": "https://myanimelist.net/anime/5009",
                }
            ]

        entries = gen.merge_and_filter_entries(
            jikan_raw,
            anilist_raw,
            allowed_formats=set(gen.DEFAULT_FORMATS),
            jikan_relation_lookup=fake_relation_lookup,
        )

        # Music video excluded; 5001 merged; 5002 & 9004 kept
        self.assertEqual([e["id"] for e in entries], ["mal-5001", "mal-5002", "al-9004"])
        # Fallback only called for Jikan-only 5002 (5003 skipped before lookup, 5001 matched AniList)
        self.assertEqual(fallback_calls, [5002])

        merged = entries[0]
        self.assertEqual(merged["discovered_via"], ["anilist", "jikan"])
        self.assertTrue(merged["is_sequel"])
        self.assertEqual(len(merged["relations"]), 1)  # MANGA adaptation filtered out
        self.assertEqual(merged["relations"][0]["relation_type"], "PREQUEL")
        self.assertEqual(merged["next_episode"], 9)

        # Output generation check
        dataset = gen.build_dataset("FALL", 2026, ["jikan", "anilist"], entries, generated_at="2026-11-30T00:00:00Z")
        with tempfile.TemporaryDirectory() as tmpdir:
            written = gen.write_outputs(dataset, Path(tmpdir), include_mal_xml=True)
            self.assertEqual(set(written.keys()), {"json", "csv", "md", "xml"})

            loaded = json.loads(written["json"].read_text(encoding="utf-8"))
            self.assertEqual(loaded["count"], 3)

            with written["csv"].open("r", encoding="utf-8") as fh:
                rows = list(csv.reader(fh))
            self.assertEqual(len(rows), 4)  # header + 3 entries

            md_text = written["md"].read_text(encoding="utf-8")
            self.assertIn("Seasonal Isekai List — Fall 2026", md_text)
            self.assertIn("Reincarnated as a Debugger", md_text)

            xml_root = ET.fromstring(written["xml"].read_text(encoding="utf-8"))
            anime_nodes = xml_root.findall("anime")
            # Only entries with mal_id (5001 and 5002) appear in MAL XML
            self.assertEqual([n.findtext("series_animedb_id") for n in anime_nodes], ["5001", "5002"])
            self.assertEqual(anime_nodes[1].findtext("series_title"), "Jikan Only OVA & Co.")
            self.assertEqual(anime_nodes[0].findtext("update_on_import"), "1")

    def test_custom_tag_output_filenames_and_heading(self) -> None:
        dataset = gen.build_dataset(
            "FALL",
            2026,
            ["anilist"],
            [],
            tag="Fantasy",
            tag_slug="fantasy",
            generated_at="2026-11-30T00:00:00Z",
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            written = gen.write_outputs(dataset, Path(tmpdir), include_mal_xml=True)
            self.assertEqual(written["json"].name, "fantasy-fall-2026.json")
            self.assertEqual(written["csv"].name, "fantasy-fall-2026.csv")
            self.assertEqual(written["md"].name, "fantasy-fall-2026.md")
            self.assertEqual(written["xml"].name, "mal-import-fantasy-fall-2026.xml")
            self.assertIn("Seasonal Fantasy List — Fall 2026", written["md"].read_text(encoding="utf-8"))


class RetryTests(unittest.TestCase):
    def test_retries_on_429_using_retry_after(self) -> None:
        sleeps: list[float] = []
        http_err = urllib.error.HTTPError(
            url="https://api.jikan.moe/v4/seasons/now",
            code=429,
            msg="Too Many Requests",
            hdrs={"Retry-After": "2"},
            fp=io.BytesIO(b""),
        )
        ok_resp = mock.MagicMock()
        ok_resp.read.return_value = b'{"data": []}'
        ok_resp.__enter__.return_value = ok_resp
        ok_resp.__exit__.return_value = False

        with mock.patch("urllib.request.urlopen", side_effect=[http_err, ok_resp]):
            body = gen.request_json(
                "https://api.jikan.moe/v4/seasons/now",
                sleep_fn=sleeps.append,
                max_retries=2,
            )

        self.assertEqual(body, {"data": []})
        self.assertEqual(sleeps, [2.0])


class MainFallbackTests(unittest.TestCase):
    def test_main_falls_back_when_one_source_fails(self) -> None:
        with (
            mock.patch.object(gen, "fetch_jikan_season", side_effect=RuntimeError("jikan timeout")),
            mock.patch.object(
                gen,
                "fetch_anilist_season",
                return_value=[
                    {
                        "id": 9001,
                        "idMal": 5001,
                        "title": {"romaji": "Fallback Isekai"},
                        "format": "TV",
                        "status": "RELEASING",
                        "genres": ["Fantasy"],
                        "episodes": 12,
                        "startDate": {"year": 2026, "month": 10, "day": 1},
                        "relations": {"edges": []},
                    }
                ],
            ),
            mock.patch("sys.stdout", new_callable=io.StringIO) as out,
            mock.patch("sys.stderr", new_callable=io.StringIO) as err,
        ):
            code = gen.main(["--source", "both", "--dry-run", "--season", "fall", "--year", "2026"])

        self.assertEqual(code, 0)
        self.assertIn("1 entries (anilist)", out.getvalue())
        self.assertIn("Warning: Jikan fetch failed", err.getvalue())

    def test_main_fails_when_all_sources_fail(self) -> None:
        with (
            mock.patch.object(gen, "fetch_jikan_season", side_effect=RuntimeError("jikan down")),
            mock.patch.object(gen, "fetch_anilist_season", side_effect=RuntimeError("anilist down")),
            mock.patch("sys.stderr", new_callable=io.StringIO) as err,
        ):
            code = gen.main(["--source", "both", "--dry-run", "--season", "fall", "--year", "2026"])

        self.assertEqual(code, 1)
        self.assertIn("Error: all requested sources failed", err.getvalue())


class ConfigAndForkTests(unittest.TestCase):
    def test_config_defaults_and_cli_tag_override(self) -> None:
        config = {
            "tag": "Isekai",
            "mal_genre_id": 62,
            "formats": ["TV", "ONA"],
            "include_adult": True,
            "include_continuing": False,
            "isekai_classification": True,
            "database_dir": "data",
            "database_name": "isekai-offline-database",
        }
        # Default settings inherit config.json values
        args_default = gen.parse_args([])
        eff_default = gen.resolve_effective_settings(args_default, config)
        self.assertEqual(eff_default["tag_name"], "Isekai")
        self.assertEqual(eff_default["mal_genre_id"], 62)
        self.assertEqual(eff_default["allowed_formats"], {"TV", "ONA"})
        self.assertTrue(eff_default["include_adult"])
        self.assertTrue(eff_default["isekai_classification"])
        self.assertEqual(eff_default["db_name"], "isekai-offline-database")

        # Overriding --tag must drop Isekai's mal_genre_id=62 and database_name
        args_override = gen.parse_args(["--tag", "Romance", "--no-include-adult"])
        eff_override = gen.resolve_effective_settings(args_override, config)
        self.assertEqual(eff_override["tag_name"], "Romance")
        self.assertIsNone(eff_override["mal_genre_id"])
        self.assertFalse(eff_override["include_adult"])
        self.assertFalse(eff_override["isekai_classification"])
        self.assertEqual(eff_override["db_name"], "romance-offline-database")

    def test_non_isekai_markdown_omits_type_column(self) -> None:
        dataset = gen.build_dataset(
            "FALL",
            2026,
            ["anilist"],
            [
                {
                    "id": "al-7001",
                    "mal_id": 7001,
                    "anilist_id": 7001,
                    "title": "Mecha Frame Zero",
                    "format": "TV",
                    "episodes": 12,
                    "score": 8.1,
                    "relations": [],
                    "mal_url": "https://myanimelist.net/anime/7001",
                }
            ],
            tag="Mecha",
            tag_slug="mecha",
            generated_at="2026-11-30T00:00:00Z",
        )
        md = gen.render_markdown(dataset)
        self.assertIn("# Seasonal Mecha List — Fall 2026", md)
        self.assertNotIn("| Type |", md)
        self.assertIn("| Cover | Title | Format |", md)


class OfflineDatabaseTests(unittest.TestCase):
    def test_upsert_merges_updates_and_deduplicates(self) -> None:
        existing = offline_db.empty_master_db(tag="Isekai", tag_slug="isekai")

        first_batch = [
            {
                "id": "al-9001",
                "mal_id": None,
                "anilist_id": 9001,
                "title": "Reincarnated as a Debugger",
                "title_english": "Reincarnated as a Debugger",
                "format": "TV",
                "status": "RELEASING",
                "episodes": None,
                "score": 7.2,
                "premiered_on": "2026-10-03",
                "next_airing_at": "2026-10-10T00:00:00Z",
                "next_episode": 2,
                "relations": [],
                "discovered_via": ["anilist"],
            }
        ]
        db1 = offline_db.upsert_entries(
            existing,
            first_batch,
            tag="Isekai",
            tag_slug="isekai",
            sources=["anilist"],
            season="FALL",
            year=2026,
            generated_at="2026-10-05T00:00:00Z",
        )
        self.assertEqual(db1["count"], 1)
        self.assertEqual(db1["seasons_covered"], ["FALL 2026"])

        # Second run supplies mal_id, updated status=FINISHED, score, and episode count
        second_batch = [
            {
                "id": "mal-5001",
                "mal_id": 5001,
                "anilist_id": 9001,
                "title": "Reincarnated as a Debugger",
                "format": "TV",
                "status": "FINISHED",
                "episodes": 12,
                "score": 7.85,
                "premiered_on": "2026-10-03",
                "relations": [
                    {
                        "relation_type": "PREQUEL",
                        "mal_id": 4000,
                        "anilist_id": 8000,
                        "title": "Debugger S0",
                    }
                ],
                "discovered_via": ["anilist", "jikan"],
            }
        ]
        db2 = offline_db.upsert_entries(
            db1,
            second_batch,
            tag="Isekai",
            tag_slug="isekai",
            sources=["jikan", "anilist"],
            season="WINTER",
            year=2027,
            generated_at="2027-01-05T00:00:00Z",
        )
        self.assertEqual(db2["count"], 1)
        self.assertEqual(db2["seasons_covered"], ["FALL 2026", "WINTER 2027"])
        entry = db2["entries"][0]
        self.assertEqual(entry["id"], "mal-5001")
        self.assertEqual(entry["mal_id"], 5001)
        self.assertEqual(entry["episodes"], 12)
        self.assertEqual(entry["score"], 7.85)
        self.assertIsNone(entry["next_airing_at"])
        self.assertTrue(entry["is_sequel"])
        self.assertEqual(entry["seasons"], ["FALL 2026", "WINTER 2027"])
        self.assertEqual(entry["discovered_via"], ["anilist", "jikan"])

    def test_write_master_db_sqlite_and_release_notes(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            cfg_path = tmp / "config.json"
            cfg_path.write_text(
                json.dumps(
                    {
                        "tag": "Mecha",
                        "mal_genre_id": 18,
                        "formats": ["TV"],
                        "include_adult": False,
                        "isekai_classification": False,
                        "database_dir": str(tmp / "data"),
                        "database_name": "mecha-offline-database",
                    }
                ),
                encoding="utf-8",
            )

            out_dir = tmp / "dist"
            sqlite_path = out_dir / "mecha-offline-database.sqlite"
            mock_al = [
                {
                    "id": 9100,
                    "idMal": 6100,
                    "title": {"romaji": "Orbital Frame", "english": "Orbital Frame"},
                    "format": "TV",
                    "status": "RELEASING",
                    "episodes": 24,
                    "averageScore": 82,
                    "startDate": {"year": 2026, "month": 10, "day": 2},
                    "description": "Mecha pilots defend colony.",
                    "genres": ["Mecha", "Sci-Fi"],
                    "relations": {"edges": []},
                }
            ]

            with (
                mock.patch.object(gen, "fetch_jikan_season", return_value=[]),
                mock.patch.object(gen, "fetch_anilist_season", return_value=mock_al),
                mock.patch("sys.stdout", new_callable=io.StringIO),
            ):
                # Run twice to confirm idempotency
                for _ in range(2):
                    code = gen.main(
                        [
                            "--config",
                            str(cfg_path),
                            "--season",
                            "fall",
                            "--year",
                            "2026",
                            "--out-dir",
                            str(out_dir),
                            "--update-db",
                            "--sqlite-out",
                            str(sqlite_path),
                            "--mal-xml",
                        ]
                    )
                    self.assertEqual(code, 0)

            master_json = tmp / "data" / "mecha-offline-database.json"
            master_jsonl = tmp / "data" / "mecha-offline-database.jsonl"
            self.assertTrue(master_json.exists())
            self.assertTrue(master_jsonl.exists())
            self.assertTrue(sqlite_path.exists())

            loaded = json.loads(master_json.read_text(encoding="utf-8"))
            self.assertEqual(loaded["count"], 1)
            self.assertNotIn("isekai_type", loaded["entries"][0])

            jsonl_lines = [line for line in master_jsonl.read_text(encoding="utf-8").splitlines() if line.strip()]
            self.assertEqual(len(jsonl_lines), 1)
            self.assertEqual(json.loads(jsonl_lines[0])["mal_id"], 6100)

            conn = sqlite3.connect(str(sqlite_path))
            try:
                count = conn.execute("SELECT COUNT(*) FROM anime WHERE format = 'TV'").fetchone()[0]
                self.assertEqual(count, 1)
                meta_tag = conn.execute("SELECT value FROM metadata WHERE key = 'tag'").fetchone()[0]
                self.assertEqual(meta_tag, "Mecha")
                fts_tables = [
                    r[0]
                    for r in conn.execute(
                        "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'anime_fts'"
                    ).fetchall()
                ]
                if fts_tables:
                    hits = conn.execute(
                        "SELECT id FROM anime_fts WHERE anime_fts MATCH 'Orbital'"
                    ).fetchall()
                    self.assertEqual(hits, [("mal-6100",)])
            finally:
                conn.close()

            # Verify header-aware release notes badges work without Type column and pad scores to 2 decimals
            notes = offline_db.build_release_notes(list(out_dir.glob("*.md")))
            self.assertIn("https://img.shields.io/badge/8.20-brightgreen", notes)
            self.assertIn("https://img.shields.io/badge/New%20Anime-brightgreen", notes)


class ClassificationAndMarkdownTests(unittest.TestCase):
    def test_vrmmo_requires_virtual_world_tag_not_video_games(self) -> None:
        raw_last_boss = {
            "id": 180523,
            "idMal": 59644,
            "title": {"romaji": "Yasei no Last Boss ga Arawareta!"},
            "format": "ONA",
            "status": "FINISHED",
            "genres": ["Action", "Adventure", "Fantasy"],
            "tags": [
                {"name": "Isekai", "rank": 97},
                {"name": "Video Games", "rank": 87},
                {"name": "Virtual World", "rank": 80},
            ],
            "description": (
                "An MMO gamer awakens as the Black-Winged Tyrant, Lufas Maphaahl, rising from her sealed "
                "fate—only to find this is very real. Now, trapped in the body of history’s most feared "
                "conqueror, he must survive a world that wants her dead."
            ),
            "relations": {"edges": []},
        }
        norm = gen.normalize_anilist_entry(raw_last_boss)
        self.assertEqual(norm["isekai_type"], "standard")

        raw_sao = {
            "id": 11757,
            "idMal": 11757,
            "title": {"romaji": "Sword Art Online"},
            "format": "TV",
            "status": "FINISHED",
            "genres": ["Action", "Adventure", "Fantasy"],
            "tags": [{"name": "Virtual World", "rank": 90}],
            "description": "Players are trapped inside a death game and cannot log out.",
            "relations": {"edges": []},
        }
        norm_sao = gen.normalize_anilist_entry(raw_sao)
        self.assertEqual(norm_sao["isekai_type"], "vrmmo_trapped")

        raw_hack = {
            "id": 48,
            "idMal": 48,
            "title": {"romaji": ".hack//SIGN"},
            "format": "TV",
            "status": "FINISHED",
            "genres": ["Adventure", "Fantasy", "Mystery", "Sci-Fi"],
            "tags": [{"name": "Virtual World", "rank": 90}],
            "description": "Tsukasa wakes up in an MMORPG called The World and is unable to log out from the game.",
            "relations": {"edges": []},
        }
        self.assertEqual(gen.normalize_anilist_entry(raw_hack)["isekai_type"], "vrmmo_trapped")

    def test_post_merge_filters_movies_prequels_genre_floor_and_nsfw(self) -> None:
        verified_map = {100: "reverse"}
        entries = [
            # Non-isekai franchise movie -> dropped
            {
                "id": "mal-1",
                "mal_id": 1,
                "anilist_id": 1001,
                "title": "Precure Movie",
                "format": "MOVIE",
                "genres": "Action, Fantasy",
                "relations": [{"relation_type": "PARENT", "anilist_id": 9999}],
                "discovered_via": ["jikan"],
                "isekai_type": "standard",
            },
            # Verified sequel inheriting reverse type -> kept with inherited type
            {
                "id": "mal-2",
                "mal_id": 2,
                "anilist_id": 1002,
                "title": "Tsubasa: Tokyo Revelations",
                "format": "OVA",
                "genres": "Action, Drama",
                "relations": [{"relation_type": "PREQUEL", "anilist_id": 100}],
                "discovered_via": ["anilist"],
                "_al_isekai_rank": 30,
                "isekai_type": "standard",
            },
            # Slice-of-life failing genre floor -> dropped
            {
                "id": "mal-3",
                "mal_id": 3,
                "anilist_id": 1003,
                "title": "Pinky:st.",
                "format": "OVA",
                "genres": "Comedy, Slice of Life",
                "relations": [],
                "discovered_via": ["jikan"],
                "isekai_type": "standard",
            },
            # High-confidence AniList override (>= 75 + genre floor) -> kept
            {
                "id": "al-1004",
                "mal_id": None,
                "anilist_id": 1004,
                "title": "Kono Hon wo Nusumu Mono wa",
                "format": "MOVIE",
                "genres": "Fantasy, Mystery",
                "relations": [],
                "discovered_via": ["anilist"],
                "_al_isekai_rank": 80,
                "_al_reincarnation_rank": 0,
                "isekai_type": "standard",
            },
            # Non-JP donghua with Isekai >= 40 and Reincarnation >= 60 -> kept
            {
                "id": "mal-57353",
                "mal_id": 57353,
                "anilist_id": 165530,
                "title": "Mofa Gongzhu De Xiao Fannao",
                "format": "ONA",
                "origin": "CN",
                "genres": "Comedy, Fantasy, Romance",
                "relations": [],
                "discovered_via": ["anilist"],
                "_al_isekai_rank": 48,
                "_al_reincarnation_rank": 60,
                "isekai_type": "standard",
            },
            # Non-JP movie with Isekai < 40 -> dropped
            {
                "id": "mal-62497",
                "mal_id": 62497,
                "anilist_id": 184351,
                "title": "Shi Wai",
                "format": "MOVIE",
                "origin": "CN",
                "genres": "Action, Drama, Fantasy",
                "relations": [],
                "discovered_via": ["anilist"],
                "_al_isekai_rank": 20,
                "_al_reincarnation_rank": 80,
                "isekai_type": "standard",
            },
            # Hentai entry -> dropped when exclude_nsfw=True
            {
                "id": "mal-5",
                "mal_id": 5,
                "anilist_id": 1005,
                "title": "IZUMO OVA",
                "format": "OVA",
                "genres": "Fantasy, Hentai",
                "relations": [],
                "discovered_via": ["jikan"],
                "isekai_type": "standard",
            },
        ]
        kept = gen.filter_post_merge_entries(entries, verified_map, exclude_nsfw=True)
        titles = [e["title"] for e in kept]
        self.assertEqual(
            titles,
            ["Tsubasa: Tokyo Revelations", "Kono Hon wo Nusumu Mono wa", "Mofa Gongzhu De Xiao Fannao"],
        )
        self.assertEqual(kept[0]["isekai_type"], "reverse")
        self.assertNotIn("_al_isekai_rank", kept[1])
        self.assertNotIn("_al_reincarnation_rank", kept[2])

    def test_crosscheck_jikan_entries_confirms_mal_isekai_missed_by_season_chart(self) -> None:
        entries = [
            {
                "id": "mal-58515",
                "mal_id": 58515,
                "anilist_id": 176298,
                "title": "Kekkon Yubiwa Monogatari II",
                "genres": "Adventure, Comedy, Ecchi, Fantasy, Romance",
                "discovered_via": ["anilist"],
                "_al_isekai_rank": 79,
                "broadcast_day": "",
                "score": 6.4,
            },
            {
                "id": "mal-60303",
                "mal_id": 60303,
                "anilist_id": 184322,
                "title": "Unlimited Gacha",
                "genres": "Action, Adventure, Fantasy",
                "discovered_via": ["anilist"],
                "_al_isekai_rank": 60,
                "broadcast_day": "",
                "score": 7.0,
            },
        ]

        def fake_req(url: str, **kwargs):
            if url.endswith("/anime/58515"):
                return {
                    "data": {
                        "mal_id": 58515,
                        "themes": [{"mal_id": 62, "name": "Isekai"}],
                        "broadcast": {"day": "Saturdays"},
                    }
                }
            return {
                "data": {
                    "mal_id": 60303,
                    "themes": [],
                    "broadcast": {"day": "Fridays"},
                }
            }

        gen.crosscheck_jikan_entries(entries, request_fn=fake_req)
        self.assertEqual(entries[0]["discovered_via"], ["anilist", "jikan"])
        self.assertEqual(entries[0]["broadcast_day"], "Saturdays")
        self.assertEqual(entries[1]["discovered_via"], ["anilist"])

    def test_render_markdown_omits_premiere_column_for_non_current_year(self) -> None:
        dataset = gen.build_dataset(
            "FALL",
            2025,
            ["jikan", "anilist"],
            [
                {
                    "id": "mal-2",
                    "title": "Beta Show",
                    "format": "TV",
                    "episodes": 12,
                    "score": 7.0,
                    "studio": "Studio B",
                    "source": "Manga",
                    "genres": "Fantasy",
                    "origin": "JP",
                    "status": "RELEASING",
                    "premiered_on": "2025-10-10",
                    "broadcast_day": "Fridays",
                    "relations": [],
                    "isekai_type": "standard",
                },
                {
                    "id": "mal-1",
                    "title": "Alpha Show",
                    "format": "TV",
                    "episodes": 12,
                    "score": 7.5,
                    "studio": "Studio A",
                    "source": "Light Novel",
                    "genres": "Fantasy",
                    "origin": "JP",
                    "status": "FINISHED",
                    "premiered_on": "2025-10-04",
                    "broadcast_day": "Saturdays",
                    "relations": [],
                    "isekai_type": "standard",
                },
                {
                    "id": "mal-3",
                    "title": "Undated Show",
                    "format": "ONA",
                    "episodes": 6,
                    "score": None,
                    "studio": "Studio C",
                    "source": "Original",
                    "genres": "Fantasy",
                    "origin": "JP",
                    "status": "NOT_YET_RELEASED",
                    "premiered_on": None,
                    "broadcast_day": "",
                    "relations": [],
                    "isekai_type": "standard",
                },
            ],
        )

        # Past year (2025 < 2026): 12 columns, no Premiere / Broadcast column, padded scores, chronological row order
        md_past = gen.render_markdown(dataset, current_year=2026)
        self.assertNotIn("Premiere / Broadcast", md_past)
        self.assertNotIn("Oct 2025", md_past)
        self.assertNotIn("2025-10-04", md_past)
        self.assertIn("| 7.50 |", md_past)
        self.assertIn("| 7.00 |", md_past)
        table_lines_past = [line for line in md_past.splitlines() if line.startswith("| ")]
        self.assertEqual(len(table_lines_past), 5)  # header + separator + 3 rows
        for line in table_lines_past:
            self.assertEqual(len(line.strip("| ").split(" | ")), 12)
        self.assertLess(md_past.index("Alpha Show"), md_past.index("Beta Show"))
        self.assertLess(md_past.index("Beta Show"), md_past.index("Undated Show"))

        # Future/upcoming year (year >= current_year, e.g. 2025 >= 2024): includes Premiere / Broadcast + status badges
        md_future = gen.render_markdown(dataset, current_year=2024)
        self.assertIn("Premiere / Broadcast", md_future)
        self.assertIn("Releasing", md_future)
        self.assertIn("Upcoming", md_future)
        self.assertIn("Finished", md_future)

        # Non-isekai past year: 11 columns (omits both Type and Premiere / Broadcast)
        md_non_isekai_past = gen.render_markdown(dataset, include_type_column=False, current_year=2026)
        for line in [l for l in md_non_isekai_past.splitlines() if l.startswith("| ")]:
            self.assertEqual(len(line.strip("| ").split(" | ")), 11)

        # Current year (2025 == 2025): 13 columns, exact YYYY-MM-DD, broadcast day, and status badges
        md_current = gen.render_markdown(dataset, current_year=2025)
        self.assertIn("Premiere / Broadcast", md_current)
        self.assertIn("2025-10-04 (Saturdays) ![Finished](https://img.shields.io/badge/Finished-lightgrey?style=flat-square)", md_current)
        self.assertIn("2025-10-10 (Fridays) ![Releasing](https://img.shields.io/badge/Releasing-brightgreen?style=flat-square)", md_current)
        self.assertIn("TBA ![Upcoming](https://img.shields.io/badge/Upcoming-blue?style=flat-square)", md_current)
        table_lines_current = [line for line in md_current.splitlines() if line.startswith("| ")]
        for line in table_lines_current:
            self.assertEqual(len(line.strip("| ").split(" | ")), 13)

        # Default current_year uses UTC year
        utc_year = dt.datetime.now(dt.timezone.utc).year
        current_year_dataset = gen.build_dataset("FALL", utc_year, ["anilist"], [dataset["entries"][1]])
        md_default_current = gen.render_markdown(current_year_dataset)
        self.assertIn("Premiere / Broadcast", md_default_current)
        self.assertIn("2025-10-04 (Saturdays)", md_default_current)

        # JSON data retains premiered_on intact
        self.assertEqual(dataset["entries"][1]["premiered_on"], "2025-10-04")


class ReliabilityOverridesAndDocsTests(unittest.TestCase):
    def test_jikan_etag_if_none_match_and_304_cache_hit(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            cache_path = Path(tmpdir) / "etags.json"
            cache = gen.ETagCache(cache_path)

            resp_200 = mock.MagicMock()
            resp_200.read.return_value = b'{"data": [{"mal_id": 1}]}'
            resp_200.headers = {"ETag": '"abc123"'}
            resp_200.__enter__.return_value = resp_200
            resp_200.__exit__.return_value = False

            seen_headers: list[dict[str, str]] = []

            def fake_urlopen(req, timeout=30):
                seen_headers.append(dict(req.header_items()))
                if len(seen_headers) == 1:
                    return resp_200
                raise urllib.error.HTTPError(
                    url=req.full_url,
                    code=304,
                    msg="Not Modified",
                    hdrs={},
                    fp=io.BytesIO(b""),
                )

            url = "https://api.jikan.moe/v4/seasons/2026/fall?page=1&limit=25"
            with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
                first = gen.request_json(url, etag_cache=cache)
                cache.save()
                reloaded_cache = gen.ETagCache(cache_path)
                second = gen.request_json(url, etag_cache=reloaded_cache)

            self.assertEqual(first, {"data": [{"mal_id": 1}]})
            self.assertEqual(second, {"data": [{"mal_id": 1}]})
            self.assertNotIn("If-none-match", seen_headers[0])
            self.assertEqual(seen_headers[1].get("If-none-match"), '"abc123"')

    def test_anilist_dynamic_backoff_on_low_ratelimit_remaining(self) -> None:
        sleeps: list[float] = []
        resp = mock.MagicMock()
        resp.read.return_value = b'{"data": {"Page": {"media": []}}}'
        resp.headers = {"X-RateLimit-Remaining": "2"}
        resp.__enter__.return_value = resp
        resp.__exit__.return_value = False

        with mock.patch("urllib.request.urlopen", return_value=resp):
            gen.request_json(
                "https://graphql.anilist.co",
                method="POST",
                payload={"query": "{ Page { media { id } } }"},
                sleep_fn=sleeps.append,
            )

        self.assertEqual(sleeps, [4.0])

    def test_refuses_to_overwrite_existing_json_on_upstream_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            out_dir = tmp / "dist" / "isekai-fall-2026"
            out_dir.mkdir(parents=True, exist_ok=True)
            json_path = out_dir / "isekai-fall-2026.json"
            original = json.dumps({"tag": "Isekai", "count": 99, "entries": [{"id": "mal-999"}]}) + "\n"
            json_path.write_text(original, encoding="utf-8")

            with (
                mock.patch.object(gen, "fetch_jikan_season", side_effect=RuntimeError("HTTP 504")),
                mock.patch.object(gen, "fetch_anilist_season", return_value=[]),
                mock.patch("sys.stderr", new_callable=io.StringIO) as err,
            ):
                code = gen.main(
                    [
                        "--season",
                        "fall",
                        "--year",
                        "2026",
                        "--out-dir",
                        str(out_dir),
                        "--db-dir",
                        str(tmp / "data"),
                    ]
                )

            self.assertEqual(code, 0)
            self.assertEqual(json_path.read_text(encoding="utf-8"), original)
            self.assertIn("Refusing to overwrite existing", err.getvalue())

    def test_freeze_completed_years_skips_unless_force(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            out_dir = tmp / "dist" / "isekai-2020"
            out_dir.mkdir(parents=True, exist_ok=True)
            (out_dir / "isekai-2020.json").write_text('{"entries": []}\n', encoding="utf-8")

            with (
                mock.patch.object(gen, "fetch_jikan_season") as mock_jikan,
                mock.patch.object(gen, "fetch_anilist_season") as mock_al,
                mock.patch("sys.stdout", new_callable=io.StringIO) as out,
            ):
                code = gen.main(
                    [
                        "--compile-year",
                        "--year",
                        "2020",
                        "--out-dir",
                        str(out_dir),
                        "--db-dir",
                        str(tmp / "data"),
                    ]
                )
            self.assertEqual(code, 0)
            mock_jikan.assert_not_called()
            mock_al.assert_not_called()
            self.assertIn("[SKIP]", out.getvalue())

            with (
                mock.patch.object(gen, "fetch_jikan_season", return_value=[]) as mock_jikan,
                mock.patch.object(gen, "fetch_anilist_season", return_value=[]) as mock_al,
                mock.patch("sys.stdout", new_callable=io.StringIO),
            ):
                code_forced = gen.main(
                    [
                        "--compile-year",
                        "--year",
                        "2020",
                        "--out-dir",
                        str(out_dir),
                        "--db-dir",
                        str(tmp / "data"),
                        "--force",
                    ]
                )
            self.assertEqual(code_forced, 0)
            self.assertEqual(mock_jikan.call_count, 4)
            self.assertEqual(mock_al.call_count, 4)

    def test_no_op_write_preserves_timestamp_and_skips_rewrite(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            out_dir = Path(tmpdir)
            entry = {
                "id": "mal-1",
                "mal_id": 1,
                "anilist_id": 10,
                "title": "Test Isekai",
                "format": "TV",
                "score": 7.5,
                "relations": [],
            }
            ds1 = gen.build_dataset("FALL", 2026, ["anilist"], [entry], generated_at="2026-10-01T00:00:00Z")
            gen.write_outputs(ds1, out_dir)
            json_path = out_dir / "isekai-fall-2026.json"
            mtime_before = json_path.stat().st_mtime_ns

            # Second write with different generated_at but identical entries must preserve timestamp
            ds2 = gen.build_dataset("FALL", 2026, ["anilist"], [dict(entry)], generated_at="2026-12-06T00:00:00Z")
            gen.write_outputs(ds2, out_dir)
            loaded = json.loads(json_path.read_text(encoding="utf-8"))
            self.assertEqual(loaded["generated_at"], "2026-10-01T00:00:00Z")
            self.assertEqual(json_path.stat().st_mtime_ns, mtime_before)

            # Master DB upsert also preserves generated_at on no-op
            db1 = offline_db.upsert_entries(
                offline_db.empty_master_db(tag="Isekai", tag_slug="isekai"),
                [entry],
                tag="Isekai",
                tag_slug="isekai",
                sources=["anilist"],
                season="FALL",
                year=2026,
                generated_at="2026-10-01T00:00:00Z",
            )
            db2 = offline_db.upsert_entries(
                db1,
                [dict(entry)],
                tag="Isekai",
                tag_slug="isekai",
                sources=["anilist"],
                season="FALL",
                year=2026,
                generated_at="2026-12-06T00:00:00Z",
            )
            self.assertEqual(db2["generated_at"], "2026-10-01T00:00:00Z")

    def test_curated_overrides_include_exclude_and_type(self) -> None:
        overrides = {
            "force_include": {"mal-3": "Pinky:st. edge case"},
            "force_exclude": {"mal-10": "Not isekai"},
            "type_overrides": {"al-200": "vrmmo_trapped"},
        }
        entries = [
            {
                "id": "mal-3",
                "mal_id": 3,
                "anilist_id": 1003,
                "title": "Pinky:st.",
                "format": "OVA",
                "genres": "Comedy, Slice of Life",
                "relations": [],
                "discovered_via": ["jikan"],
                "isekai_type": "standard",
            },
            {
                "id": "mal-10",
                "mal_id": 10,
                "anilist_id": 1010,
                "title": "Excluded Show",
                "format": "TV",
                "genres": "Fantasy",
                "relations": [],
                "discovered_via": ["jikan", "anilist"],
                "isekai_type": "standard",
            },
            {
                "id": "al-200",
                "mal_id": None,
                "anilist_id": 200,
                "title": "Override Type Show",
                "format": "TV",
                "genres": "Fantasy",
                "relations": [],
                "discovered_via": ["anilist"],
                "_al_isekai_rank": 80,
                "isekai_type": "standard",
            },
        ]
        kept = gen.filter_post_merge_entries(entries, {}, overrides=overrides)
        self.assertEqual([e["title"] for e in kept], ["Pinky:st.", "Override Type Show"])
        self.assertEqual(kept[1]["isekai_type"], "vrmmo_trapped")

    def test_generate_docs_readme_stats_and_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "config.json").write_text(
                json.dumps({"tag": "Isekai", "mal_genre_id": 62, "database_dir": "data", "database_name": "isekai-offline-database"}),
                encoding="utf-8",
            )
            (root / "README.md").write_text("# isekai-darudere\n\n---\n\n## Why This Exists\n\nDocs.\n", encoding="utf-8")

            dist = root / "dist"
            ds_2005 = gen.build_dataset(
                "ALL",
                2005,
                ["anilist"],
                [
                    {
                        "id": "mal-101",
                        "mal_id": 101,
                        "title": "Classic Isekai",
                        "format": "TV",
                        "status": "FINISHED",
                        "score": 7.7,
                        "studio": "Studio A",
                        "origin": "JP",
                        "isekai_type": "reverse",
                        "relations": [],
                    }
                ],
                generated_at="2026-01-01T00:00:00Z",
            )
            gen.write_outputs(ds_2005, dist / "isekai-2005")

            ds_2026 = gen.build_dataset(
                "FALL",
                2026,
                ["anilist"],
                [
                    {
                        "id": "mal-202",
                        "mal_id": 202,
                        "title": "Donghua Isekai",
                        "format": "ONA",
                        "status": "RELEASING",
                        "score": 8.0,
                        "studio": "Studio CN",
                        "origin": "CN",
                        "premiered_on": "2026-10-05",
                        "isekai_type": "vrmmo_trapped",
                        "relations": [],
                    }
                ],
                generated_at="2026-12-01T00:00:00Z",
            )
            gen.write_outputs(ds_2026, dist / "isekai-fall-2026")

            updated = docs.update_all_docs(repo_root=root, today=dt.date(2026, 12, 6))
            self.assertEqual(set(updated.keys()), {"readme", "stats", "manifest"})

            readme_txt = (root / "README.md").read_text(encoding="utf-8")
            self.assertIn("Pinned: Fall 2026", readme_txt)
            self.assertIn("8.00", readme_txt)
            self.assertIn("Releasing", readme_txt)
            self.assertIn("Year-by-Year Index", readme_txt)
            self.assertIn("dist/isekai-fall-2026/isekai-fall-2026.md", readme_txt)
            self.assertIn("dist/isekai-2005/isekai-2005.json", readme_txt)

            stats_txt = (root / "STATS.md").read_text(encoding="utf-8")
            self.assertIn("Post-2012 Boom", stats_txt)
            self.assertIn("JP vs. CN Growth", stats_txt)
            self.assertIn("Top Isekai-Producing Studios", stats_txt)
            self.assertIn("Highest-Rated Entries per Decade", stats_txt)
            self.assertIn("7.70", stats_txt)

            manifest = json.loads((root / "data" / "archives-manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(len(manifest["archives"]), 2)

            # Idempotent second run writes nothing
            self.assertEqual(docs.update_all_docs(repo_root=root, today=dt.date(2026, 12, 6)), {})


if __name__ == "__main__":
    unittest.main()
