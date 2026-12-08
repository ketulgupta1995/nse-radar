-- skip-if-column: positions.paper
-- N051 (SPEC §21): a position can be a paper trade, practice with no money at risk.
ALTER TABLE positions ADD COLUMN paper INTEGER NOT NULL DEFAULT 0
