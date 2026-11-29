import sqlite3
from pathlib import Path
from typing import Optional

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS fixtures (
    match_id TEXT NOT NULL,
    fixture_version_id TEXT NOT NULL,
    competition TEXT NOT NULL,
    season TEXT NOT NULL,
    home_team TEXT NOT NULL,
    away_team TEXT NOT NULL,
    kickoff_utc TEXT NOT NULL,
    kickoff_confidence TEXT NOT NULL CHECK (kickoff_confidence IN ('HIGH', 'LOW')),
    status TEXT NOT NULL,
    reg_home_goals INTEGER,
    reg_away_goals INTEGER,
    et_home_goals INTEGER,
    et_away_goals INTEGER,
    pen_home_goals INTEGER,
    pen_away_goals INTEGER,
    PRIMARY KEY (match_id, fixture_version_id)
);

CREATE TABLE IF NOT EXISTS forecasts (
    match_id TEXT NOT NULL,
    fixture_version_id TEXT NOT NULL,
    forecast_stage TEXT NOT NULL CHECK (forecast_stage IN ('T_MINUS_48H', 'T_MINUS_2H', 'T_MINUS_30M')),
    model_version TEXT NOT NULL,
    p_home REAL NOT NULL,
    p_draw REAL NOT NULL,
    p_away REAL NOT NULL,
    created_utc TEXT NOT NULL,
    PRIMARY KEY (match_id, fixture_version_id, forecast_stage)
);
"""


def get_connection(db_path: Optional[Path] = None) -> sqlite3.Connection:
    target = ":memory:" if db_path is None else str(db_path)
    conn = sqlite3.connect(target)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_SQL)
    return conn


def insert_forecast_idempotent(conn: sqlite3.Connection, row: dict) -> bool:
    cur = conn.execute(
        """
        INSERT OR IGNORE INTO forecasts (
            match_id, fixture_version_id, forecast_stage,
            model_version, p_home, p_draw, p_away, created_utc
        ) VALUES (
            :match_id, :fixture_version_id, :forecast_stage,
            :model_version, :p_home, :p_draw, :p_away, :created_utc
        )
        """,
        row,
    )
    conn.commit()
    return cur.rowcount == 1
