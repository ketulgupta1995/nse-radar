# Running the NSE laptop relay

You need the relay only while NSE refuses GitHub's computers. On 2026-12-08 a test from GitHub got answers from NSE again, so normally the cloud does this work and the relay stays unused.

The relay fetches the data the cloud gets from NSE's website (the source called **NSE website data**, internally `nse_api`): company announcements, quarterly results, the board-meeting calendar, splits and bonuses, and NSE's company classification. Daily prices and the index come from NSE's archive site and are not part of the relay.

## When you need it

Signs:

- **Settings → Sources**, card *NSE website data*: it says "Paused: NSE website data refused (HTTP 403 …)" and the Enabled box is unticked. The cloud pauses the source by itself after a refusal.
- **Settings → Jobs**: `announcements.nse_api.*`, `quarters.nse_api` and `events.nse_api` finish with the message "source disabled" for days.
- The newest announcements and results on a stock page are several days old.

First try the cloud again: click **Re-enable** on the card. If the source pauses itself again within a day, NSE is still refusing the cloud, so use the relay.

## One-time setup

The relay runs in WSL (Ubuntu) on your laptop, from the repo folder `~/ketul/claude_projects/nse-radar`. Everything it needs is already set up there. On a new laptop:

1. Clone the repo and run `./start.sh --dev` once, then Ctrl+C. This creates the Python environment in `backend/.venv`.
2. Create `.env.local` in the repo folder with two lines: `TURSO_DATABASE_URL=…` and `TURSO_AUTH_TOKEN=…`. Copy the values from the Turso dashboard or from the GitHub repo secrets of the same name. The relay reads only these two keys from the file.
3. Make sure `TURSO_DATABASE_URL` and `TURSO_AUTH_TOKEN` are **not** set in your shell. If they are, the relay refuses to start, so your local database can't be mixed up with Turso.

Your local `data/stock.db` gets the same rows as Turso, so development data stays current too.

## Run it

Open the WSL terminal and run:

```bash
cd ~/ketul/claude_projects/nse-radar
backend/.venv/bin/python scripts/nse_relay.py
```

It fetches only what is due, on the same timing as the cloud jobs: the calendar and announcements daily, results, classification, splits and bonuses weekly. It writes only rows Turso is missing or holds with different values. A run with nothing due takes seconds and writes nothing, so running it twice is harmless.

**How long it takes:** about 2 seconds per stock per kind of data, because the relay is deliberately polite to NSE. A day's announcements for 500 stocks take about 20 minutes. The first run after a long gap takes longer: results and classification come on top.

| Option | What it does |
| --- | --- |
| *(none)* | Every kind of data that is due |
| `--only quarters` | One kind of data: `events`, `announcements`, `quarters`, `actions` or `classification`. Repeat it for more than one |
| `--limit 20` | At most 20 stocks per kind of data: a quick test |
| `--force` | Fetch again even when not due yet |
| `--local-only` | Write only `data/stock.db`, never Turso |

A quick test that touches nothing in the cloud:

```bash
backend/.venv/bin/python scripts/nse_relay.py --only events --limit 2 --local-only
```

**Reading the output.** Ignore the `HTTP Request` lines. At the end it prints one line per kind of data:

```
announcements: 500 due, 498 ok, 2 not found, 0 failed, rows written {'turso': 41, 'local': 41}
```

"Not found" means NSE has nothing for that stock, which is normal. "Failed" above a handful, or a final `stopped: …` line, means NSE refused or something broke (see Troubleshooting).

To keep a log, add `>> logs/nse_relay.log 2>&1` to the end of the command.

## Check it worked

- **Settings → Sources**, card *NSE website data*: the line "Laptop relay: last run … · N ok · N failed" shows the time of your run. If the run stopped, the line ends with "stopped: …" and the reason.
- Open a stock that reported results or announced something in the last few days. Its newest announcement and quarter should be there.
- The cloud picks the new rows up by itself in the next daily run (summaries, alerts, strategies). There is nothing to trigger.

## Run it every day (optional)

Only while the cloud source stays paused. In the WSL terminal run `crontab -e` and add this line (every day at 21:00):

```
0 21 * * * cd ~/ketul/claude_projects/nse-radar && backend/.venv/bin/python scripts/nse_relay.py >> logs/nse_relay.log 2>&1
```

WSL runs cron only while Ubuntu is open, and the laptop must be awake. If a day is missed, the next run catches up, because it fetches whatever is due. Running it by hand whenever you sit down works just as well.

Remove the line again with `crontab -e` once the cloud works again.

## Switching the cloud source on and off

The Enabled box on **Settings → Sources → NSE website data** controls whether the cloud fetches from NSE's website. The relay works whatever the box says.

- **Cloud works:** keep it ticked. No relay needed.
- **Cloud refused:** the cloud unticks it by itself and shows the reason. Run the relay until the cloud works again.
- **Trying the cloud again:** click **Re-enable** every week or so. If it stays enabled through the next day's jobs, stop the relay and remove the cron line.

## Troubleshooting

| What you see | What to do |
| --- | --- |
| `stopped: … refused` or HTTP 403 | NSE is blocking your home connection too, usually for a few hours after many requests. Wait 3–4 hours and run it again. |
| "unset TURSO_DATABASE_URL / TURSO_AUTH_TOKEN" | Those keys are set in your shell. Run `unset TURSO_DATABASE_URL TURSO_AUTH_TOKEN` and try again. |
| ".env.local has no Turso URL/token" | Add both keys to `.env.local` (One-time setup, step 2), or use `--local-only`. |
| Turso auth error | The token expired. Make a new one in the Turso dashboard and put it in `.env.local` and the GitHub secret `TURSO_AUTH_TOKEN`. |
| Run interrupted (Ctrl+C, laptop slept) | Run it again. Whatever was written stays, and it carries on with what is still due. |
| Log shows `nseindia.com` 301 then `nseindia.in` 200 | Normal: NSE moved its website to `www.nseindia.in` and redirects. |

For anything else, keep the output and open a Claude Code session in the repo folder.
