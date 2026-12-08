# N051: Paper trades

SPEC §21. Depends on: N044 (I bought), N046 (model portfolio).

Migration `026_paper_positions.sql` (`positions.paper`). A Paper switch in `BuyDialog`; `paper` on `POST /positions/quick` and `POST /positions`; `paper` in the position JSON; a Paper tag on bought and sold cards. `GET /journal/stats` counts real trades only (`?paper=true` for paper). New `api/paper.py` (`GET /paper/summary`) and `components/strategies/PaperRecord.tsx` on the model portfolio page. Position alerts say "(paper)". The weekly review counts paper trades apart.

Tests: the flag round-trips, the journal never mixes the two, the record compares against model trades over the same dates, alert text, migration, a paper buy before the migration is refused, the switch, the tags, the record card.

## Notes for the planner
- `db.has_column` is new: Vercel can serve before the drain adds the column, so reads fall back and a paper buy gets a 409 until then.
- A paper buy of a starred stock counts as "bought" in the skipped-ideas log (§20.1): you acted on the idea.
