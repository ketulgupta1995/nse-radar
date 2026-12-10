-- N065 (SPEC §23.6): each NSE sector's equal-weight daily return and member count, built by sector_snapshot.
CREATE TABLE IF NOT EXISTS sector_lines(sector TEXT NOT NULL, day INTEGER NOT NULL, ret REAL, n INTEGER, PRIMARY KEY(sector, day));
