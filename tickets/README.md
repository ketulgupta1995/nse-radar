# Ticket board (nse-radar)

nse-radar is the cloud copy of stock-tools (SPEC §17). The plan is written by Opus. **Sonnet implements one ticket per fresh session, one at a time, in number order** (number order satisfies the dependencies). Tickets marked **Opus + owner** are done interactively, not headless.

## How to run a ticket

```bash
cd ~/ketul/claude_projects/nse-radar
scripts/run-ticket.sh N002            # headless Sonnet; log in logs/
# or interactively: claude, then "Implement tickets/N002-....md. Follow AGENTS.md."
```
If a ticket goes wrong, `git revert HEAD` undoes its single commit, and an Opus session reviews the "Notes for the planner".

Status values: `todo` · `done` · `blocked` (add a reason).

| Ticket | Title | Depends on | Who | Status |
|---|---|---|---|---|
| N001 | Cloud spike: Turso driver and data sources from GitHub Actions | — | Opus + owner | done |
| N002 | Runtime modes and the Turso driver behind `db.connect()` | N001 | sonnet | done |
| N003 | Seed script and the owner's setup guide | N002 | sonnet | done |
| N004 | Thread-free job drain | N002 | sonnet | done |
| N005 | Kick the cloud worker, keep-alive, `/api/cloud/status` | N004 | sonnet | done |
| N006 | GitHub Actions workflows: ci, drain, daily | N005 | sonnet | done |
| N007 | Vercel entry point and config | N004 | sonnet | done |
| N008 | Password gate | N007 | sonnet | done |
| N009 | Make every Vercel route light | N007 | opus | done |
| N010 | AI by copy-prompt in the cloud | N007 | sonnet | done |
| N011 | Weekly encrypted backup from the cloud worker | N006 | sonnet | done |
| N012 | Phone shell: top bar, bottom tabs, More sheet, search | — | sonnet | done |
| N013 | DataTable shows rows as cards on a phone | N012 | sonnet | done |
| N014 | Dashboard, Alerts and Watchlist on a phone | N013 | sonnet | done |
| N015 | Stock page on a phone | N013 | sonnet | done |
| N016 | Screener and rule builder on a phone | N013 | sonnet | done |
| N017 | Portfolio, Journal and Track record on a phone | N013 | sonnet | done |
| N018 | Backtests on a phone | N013, N005 | sonnet | done |
| N019 | Jobs, Sources and Settings on a phone, plus "Cloud" | N013, N005, N008 | sonnet | done |
| N020 | Go live | N001–N011, N021 | Opus + owner | todo |
| N021 | Cloud gaps found by the route audit | N009, N005 | opus | done |
| N022 | Smart-money layers on the daily chart | — | sonnet | done |
| N023 | Swing-strategy indicators | — | sonnet | done |
| N024 | Swing strategies as backtest presets | N023 | sonnet | done |
| N025 | Swing radar | N024 | sonnet | done |
| N026 | Strategy trades on the stock chart | N024 | sonnet | done |
| N027 | Equal-weight benchmark and "where it worked" | — | sonnet | done |
| N028 | Walk-forward rotation over a batch | N027 | sonnet | done |
| N029 | NSE four-level classification | — | sonnet | done |
| N030 | Sector map | N029 | sonnet | done |
| N031 | Macro series: Nifty 50, India VIX, crude, USD/INR | — | sonnet | done |
| N032 | Research note (no Wikipedia) | N029, N030, N031 | sonnet | done |
| N033 | News tags and move since the headline | — | sonnet | done |
| N034 | Batch overview page | N024, N027, N028 | sonnet | done |
| N035 | Foundation: data layer, dark look, base components | — | sonnet → opus review | done |
| N036 | One strategy system: table, migration and API | N035 | sonnet → opus review | done |
| N037 | Track record per strategy and swing signal replay | N036 | sonnet → opus review | done |
| N038 | Fill the data gaps: NSE from the laptop, macro series | — | Opus + owner | todo |
| N039 | Precomputed stock summaries, regime and home snapshot | N037, N038 | sonnet → opus review | done |
| N040 | Stock decision page and side panel | N039 | sonnet → opus review | done |
| N041 | Alert modes, per-stock alerts and mode comparison | N039 | sonnet → opus review | done |
| N042 | Home: regime strip, plan and check, alert cards, leaders | N040, N041 | sonnet → opus review | done |
| N043 | Ideas page and New strategy | N040 | sonnet → opus review | done |
| N044 | My trades pipeline and "I bought" | N040 | sonnet → opus review | done |
| N045 | Markets page | N039 | sonnet → opus review | done |
| N046 | Strategies page and model portfolio | N037, N043 | sonnet → opus review | done |
| N047 | Six-page navigation and cleanup | N042–N046 | sonnet → opus review | done |
| N048 | Pre-deploy check on a local Turso, then deploy | N047 | Opus + owner | todo |
| N049 | Ideas you skipped (star log) | N044 | opus | done |
| N050 | Weekly review | N049 | opus | done |
| N051 | Paper trades | N044, N046 | opus | done |
| N052 | One yardstick for judging strategies | N027, N050 | sonnet → opus review | todo |
| N053 | Strategy search on the laptop | N052 | sonnet → opus review; first run Opus + owner | todo |
| N054 | Verdicts and switching strategies on evidence | N053 | sonnet → opus review | todo |
| N055 | Report card on ideas | N054 | sonnet → opus review | todo |
| N056 | Home: one next step, top 3 ideas | N055 | sonnet → opus review | todo |
| N057 | Quieter alerts | N056 | sonnet → opus review | todo |
| N058 | Paper buy in one tap and the order slip | N057 | sonnet → opus review | todo |
| N059 | Trust ladder | N058 | sonnet → opus review | todo |
| N060 | Evening build: ideas ready soon after NSE publishes | — | opus (inline) | done |
| N061 | Full history, weekly and monthly candles, 6M default | N052 (order) | sonnet → opus review | done |
| N062 | The decision: verdict, plan, holding and past ideas | N061 | sonnet → opus review | done |
| N063 | Decision card and the new page layout | N062 | sonnet → opus review | done |
| N064 | Plan and trade lines on the chart, and the Layers menu | N063 | sonnet → opus review | done |
| N065 | vs Nifty 500 and vs sector lines | N064 | sonnet → opus review | done |
| N066 | Screenshots on a database copy, then deploy | N061–N065 | Opus + owner | todo |

N012–N017 don't depend on the cloud tickets and can run while N001 waits on the owner.

N022–N033 port market-lab's daily-data features (SPEC §18). Implemented by Sonnet one at a time; an Opus session reviews each diff and commits it.


## The redesign (N035–N048, SPEC §19)

Decided in the 2026-12-06 design session. Built in full, deployed once (N048). For each "sonnet → opus review" ticket: a Sonnet session implements it (AGENTS.md, one commit), then an Opus session reviews that commit against the ticket and SPEC §19 and fixes or sends back what's wrong. The next ticket starts only after the review passes and all checks are green.


## Stock page: decide, then watch (N061–N066, SPEC §23)

Decided in the 2026-12-11 design session (mockups: https://claude.ai/artifact/BrnMbcYu9sf8k7ps9Thxu3). Built after N052 and before N053, same "sonnet → opus review" rule as §19; one deploy at N066.
