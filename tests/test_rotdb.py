"""Tests for stack_rot.rotdb."""

from __future__ import annotations

import json

import pytest

from stack_rot.rotdb import RotDB


def _make_db(packages: dict) -> RotDB:
    return RotDB.from_json(json.dumps({"packages": packages}))


def test_loads_default_database() -> None:
    """The bundled rot-db.json must load and contain at least one entry."""
    db = RotDB.load_default()
    assert len(db) > 0
    assert db.lookup("moment", "npm") is not None


def test_lookup_returns_none_for_unknown_package() -> None:
    db = _make_db({})
    assert db.lookup("totally-fake", "npm") is None


def test_lookup_is_scoped_by_ecosystem() -> None:
    db = _make_db(
        {
            "shared-name": {
                "ecosystem": "npm",
                "status": "dead",
                "reason": "test",
                "alternatives": ["alt"],
                "evidence": "https://example.com",
                "verified_by": "test",
                "verified_date": "2026-05-19",
            }
        }
    )
    assert db.lookup("shared-name", "npm") is not None
    assert db.lookup("shared-name", "pypi") is None


def test_alternatives_are_tuple() -> None:
    """Alternatives should be immutable so they can't be accidentally mutated."""
    db = _make_db(
        {
            "x": {
                "ecosystem": "npm",
                "status": "dead",
                "reason": "test",
                "alternatives": ["a", "b"],
                "evidence": "https://example.com",
                "verified_by": "test",
                "verified_date": "2026-05-19",
            }
        }
    )
    entry = db.lookup("x", "npm")
    assert entry is not None
    assert entry.alternatives == ("a", "b")
    assert isinstance(entry.alternatives, tuple)


def test_default_db_entries_have_required_fields() -> None:
    """Every entry in the bundled rot-db.json must have the full schema."""
    db = RotDB.load_default()
    # Sample a known entry
    entry = db.lookup("moment", "npm")
    assert entry is not None
    assert entry.status in {"dead", "deprecated", "stale", "healthy", "warning"}
    assert entry.reason
    assert entry.alternatives
    assert entry.evidence.startswith("http")
    assert entry.verified_by
    assert entry.verified_date

def test_every_bundled_entry_follows_the_schema() -> None:
    """Same rules as CONTRIBUTING.md. A bad PR to rot-db.json fails here."""
    import re

    db = RotDB.load_default()
    assert len(db) >= 40
    for entry in db.entries():
        where = f"{entry.ecosystem}/{entry.name}"
        assert entry.ecosystem in {"npm", "pypi", "go", "crates"}, where
        assert entry.status in {"dead", "deprecated", "stale"}, where
        assert entry.reason.strip(), where
        assert 1 <= len(entry.alternatives) <= 5, where
        assert entry.evidence.startswith("https://"), where
        assert entry.verified_by, where
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", entry.verified_date), where


def test_pypi_lookup_is_normalized() -> None:
    db = RotDB.load_default()
    assert db.lookup("Flask_Script", "pypi") is not None
    assert db.lookup("Theano", "pypi") is not None


def test_crates_lookup_treats_dash_and_underscore_the_same() -> None:
    db = RotDB.load_default()
    assert db.lookup("serde-yaml", "crates") is not None
    assert db.lookup("ansi-term", "crates") is not None


def test_grouped_schema_loads() -> None:
    db = RotDB.from_json(
        json.dumps(
            {
                "packages": {
                    "go": {
                        "github.com/x/y": {
                            "status": "dead",
                            "reason": "test",
                            "alternatives": ["z"],
                            "evidence": "https://example.com",
                            "verified_by": "test",
                            "verified_date": "2026-11-28",
                        }
                    }
                }
            }
        )
    )
    assert db.lookup("github.com/x/y", "go") is not None
    assert db.lookup("github.com/x/y", "npm") is None
