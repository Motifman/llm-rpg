"""SqliteUnitOfWork の接続の共有、巻き戻し、始めと終わりの順の見張りを保証する。"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from ai_rpg_world.infrastructure.unit_of_work.sqlite_unit_of_work import (
    SqliteUnitOfWork,
    SqliteUnitOfWorkFactory,
)


def _count_rows(conn: sqlite3.Connection, table: str) -> int:
    cur = conn.execute(f"SELECT COUNT(*) AS c FROM {table}")
    row = cur.fetchone()
    assert row is not None
    return int(row[0])


@pytest.fixture
def shared_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE uow_t1 (id INTEGER PRIMARY KEY, v TEXT NOT NULL);
        CREATE TABLE uow_t2 (id INTEGER PRIMARY KEY, v TEXT NOT NULL);
        """
    )
    conn.commit()
    return conn


class TestSqliteUnitOfWorkConnectionSharing:
    def test_same_connection_sees_uncommitted_write_before_commit(self, shared_conn: sqlite3.Connection) -> None:
        """Phase 5: InMemory の pending aggregate と同目的の「同一論理 tx 内 save 直後の find」を、SQLite は同一接続の未コミット可視性で満たす。"""
        uow = SqliteUnitOfWork(connection=shared_conn)
        uow.begin()
        try:
            uow.connection.execute("INSERT INTO uow_t1 (id, v) VALUES (42, 'pending')")
            cur = uow.connection.execute("SELECT v FROM uow_t1 WHERE id = 42")
            row = cur.fetchone()
            assert row is not None
            assert row["v"] == "pending"
        finally:
            uow.rollback()

    def test_other_file_connection_does_not_see_uncommitted_row(self, tmp_path: Path) -> None:
        """ファイル DB では、別接続は未コミットの INSERT を読めない（デフォルト分離）。"""
        db = tmp_path / "iso.db"
        fac = SqliteUnitOfWorkFactory(db)
        setup = fac.create()
        setup.begin()
        setup.connection.execute("CREATE TABLE IF NOT EXISTS seam_iso (id INTEGER PRIMARY KEY, v TEXT NOT NULL)")
        setup.commit()

        uow = fac.create()
        uow.begin()
        try:
            uow.connection.execute("INSERT INTO seam_iso (id, v) VALUES (1, 'x')")
            conn2 = sqlite3.connect(str(Path(db).resolve()))
            try:
                conn2.row_factory = sqlite3.Row
                cur = conn2.execute("SELECT id FROM seam_iso WHERE id = 1")
                assert cur.fetchone() is None
            finally:
                conn2.close()
        finally:
            uow.rollback()

    def test_two_writers_use_same_connection_object(self, shared_conn: sqlite3.Connection) -> None:
        uow = SqliteUnitOfWork(connection=shared_conn)
        with uow:
            c1 = uow.connection
            c2 = uow.connection
            assert c1 is c2 is shared_conn
            c1.execute("INSERT INTO uow_t1 (id, v) VALUES (1, 'a')")
            c2.execute("INSERT INTO uow_t2 (id, v) VALUES (1, 'b')")

        shared_conn.row_factory = sqlite3.Row
        assert _count_rows(shared_conn, "uow_t1") == 1
        assert _count_rows(shared_conn, "uow_t2") == 1

    def test_rollback_reverts_all_writes_on_shared_connection(self, shared_conn: sqlite3.Connection) -> None:
        uow = SqliteUnitOfWork(connection=shared_conn)
        try:
            with uow:
                uow.connection.execute("INSERT INTO uow_t1 (id, v) VALUES (1, 'a')")
                uow.connection.execute("INSERT INTO uow_t2 (id, v) VALUES (1, 'b')")
                raise RuntimeError("abort")
        except RuntimeError:
            pass

        assert _count_rows(shared_conn, "uow_t1") == 0
        assert _count_rows(shared_conn, "uow_t2") == 0

    def test_factory_owned_file_commits_and_second_session_sees_data(self, tmp_path: Path) -> None:
        db = tmp_path / "game.db"
        fac = SqliteUnitOfWorkFactory(db)
        uow1 = fac.create()
        with uow1:
            uow1.connection.execute("CREATE TABLE IF NOT EXISTS x (id INTEGER PRIMARY KEY)")
            uow1.connection.execute("INSERT INTO x (id) VALUES (7)")

        conn2 = sqlite3.connect(str(db))
        try:
            n = _count_rows(conn2, "x")
            assert n == 1
        finally:
            conn2.close()


class TestSqliteUnitOfWorkGuards:
    def test_begin_while_active_raises(self, shared_conn: sqlite3.Connection) -> None:
        uow = SqliteUnitOfWork(connection=shared_conn)
        uow.begin()
        with pytest.raises(RuntimeError, match="already in progress"):
            uow.begin()
        uow.rollback()

    def test_connection_outside_transaction_raises(self, tmp_path: Path) -> None:
        uow = SqliteUnitOfWork(tmp_path / "z.db")
        with pytest.raises(RuntimeError, match="アクティブな SQLite"):
            _ = uow.connection

    def test_commit_without_begin_raises(self, tmp_path: Path) -> None:
        uow = SqliteUnitOfWork(tmp_path / "no_tx.db")
        with pytest.raises(RuntimeError, match="No transaction in progress"):
            uow.commit()

    def test_rollback_without_begin_raises(self, tmp_path: Path) -> None:
        uow = SqliteUnitOfWork(tmp_path / "no_tx2.db")
        with pytest.raises(RuntimeError, match="No transaction in progress"):
            uow.rollback()

    def test_after_owned_commit_connection_property_raises_until_next_begin(self, tmp_path: Path) -> None:
        db = tmp_path / "lifecycle.db"
        uow = SqliteUnitOfWork(database=str(db))
        with uow:
            uow.connection.execute("CREATE TABLE IF NOT EXISTS z (id INTEGER PRIMARY KEY)")
        with pytest.raises(RuntimeError, match="アクティブな SQLite"):
            _ = uow.connection
        with uow:
            assert uow.connection is not None

    def test_add_events_outside_transaction_raises(self, tmp_path: Path) -> None:
        uow = SqliteUnitOfWork(tmp_path / "ev.db")
        with pytest.raises(RuntimeError, match="No transaction in progress"):
            uow.add_events([])
