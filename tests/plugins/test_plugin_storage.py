"""Tests for the per-plugin durable storage convention (plugins/plugin_storage).

The contract under test: data lives under ``<nara home>/plugin-data/<name>/``
(NOT the ``plugins/<name>/`` install tree), names that could escape the root
are rejected, and the sqlite helper opens a WAL-mode connection inside the
data dir.
"""

from __future__ import annotations

import pytest

from nara_constants import reset_nara_home_override, set_nara_home_override
from plugins.plugin_storage import plugin_data_dir, plugin_db


@pytest.fixture
def nara_home(tmp_path):
    token = set_nara_home_override(str(tmp_path))
    try:
        yield tmp_path
    finally:
        reset_nara_home_override(token)


def test_data_dir_lives_outside_the_install_tree(nara_home):
    root = plugin_data_dir("my-plugin")

    assert root == nara_home / "plugin-data" / "my-plugin"
    assert root.is_dir()
    # The invariant that motivated the module: data must not live under the
    # install tree that `nara plugins remove` deletes.
    assert (nara_home / "plugins") not in root.parents


@pytest.mark.parametrize("bad", ["", ".", "..", "../escape", "a/b", "a\\b", "x" * 65])
def test_hostile_names_are_rejected(nara_home, bad):
    with pytest.raises(ValueError):
        plugin_data_dir(bad)


def test_plugin_db_journal_mode_is_the_shared_fallback_verdict(nara_home):
    """Plugin DBs take the journal mode the core WAL helper decides for this SQLite build and
    filesystem (WAL normally; DELETE on WAL-reset-bug builds or network FS) — never a raw PRAGMA."""
    from nara_state_wal import is_sqlite_wal_reset_vulnerable

    conn = plugin_db("board")
    try:
        conn.execute("CREATE TABLE t (x)")
        conn.execute("INSERT INTO t VALUES (1)")
        conn.commit()

        mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
        assert mode == ("delete" if is_sqlite_wal_reset_vulnerable() else "wal")
    finally:
        conn.close()

    assert (nara_home / "plugin-data" / "board" / "data.db").exists()


def test_plugin_db_rejects_path_shaped_filenames(nara_home):
    with pytest.raises(ValueError):
        plugin_db("board", filename="../outside.db")
    with pytest.raises(ValueError):
        plugin_db("board", filename="")


def test_cold_wal_lock_is_retried_through_shared_helper(nara_home, monkeypatch):
    import sqlite3
    import nara_state_wal
    from contextlib import closing
    calls = []
    real = nara_state_wal.apply_wal_with_fallback
    def transient(conn, **kwargs):
        calls.append(kwargs['db_label'])
        if len(calls) == 1:
            raise sqlite3.OperationalError('database is locked')
        return real(conn, **kwargs)
    monkeypatch.setattr(nara_state_wal, 'apply_wal_with_fallback', transient)
    with closing(plugin_db('cold-start')) as conn:
        conn.execute('CREATE TABLE successful_start (value INTEGER)')
        assert conn.execute('PRAGMA foreign_keys').fetchone()[0] == 1
    assert len(calls) == 2


@pytest.mark.parametrize('error,expected_calls', [('database is locked', 5), ('disk I/O error', 1)])
def test_wal_retries_are_bounded_and_do_not_swallow_other_failures(nara_home, monkeypatch, error, expected_calls):
    import sqlite3
    import nara_state_wal
    calls = []
    def fail(conn, **kwargs):
        calls.append(kwargs['db_label'])
        raise sqlite3.OperationalError(error)
    monkeypatch.setattr(nara_state_wal, 'apply_wal_with_fallback', fail)
    with pytest.raises(sqlite3.OperationalError, match=error):
        plugin_db('cold-start')
    assert len(calls) == expected_calls
