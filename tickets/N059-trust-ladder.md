# N059: Trust ladder

SPEC §22.8. Depends on: N058.

New `api/ladder.py` (`GET /ladder`), reusing `GET /paper/summary` logic for the paper-vs-model comparison. `LadderStrip` on Home under the next step card; a ladder section in the weekly review; Buy on idea cards from stage 2.

Tests: each stage's move-up rules at their boundaries; dropping back to stage 2 with the reason; paper and real never mixed; Buy visibility by stage.
