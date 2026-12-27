# Daily OI starter

Private repository. Keep main as the default branch. GitHub checks at 19:45, 20:15, 20:45 and 21:15 IST every calendar day, subject to Actions scheduling delays. Scheduled checks, webhook checks and current-day drafts wait until 19:45 IST. Weekend and holiday openings qualify when the official dated F&O reports and cash inputs are published. Closed days produce no PDF. The prior session search also includes weekend openings. Each scheduled check exits if the scheduled PDF for that IST date already exists. Run Daily OI manually in check-bot mode to verify credentials or draft mode after publication. Both manual modes prevent sending.

## Publication webhook

An authorized external publisher can POST a GitHub repository dispatch event. No NSE push subscription is required. With GitHub CLI signed in and authorized for this repository, run the following from this checkout.

```powershell
gh api --method POST 'repos/{owner}/{repo}/dispatches' -f event_type=nse-eod-published
```

The webhook requests a fresh check. It ignores payload dates and URLs, uses the current India date, and never sends Telegram messages. Webhook PDFs are separate from scheduled PDFs. The Actions job summary records readiness. Automatic schedule checks remain independent, so no external caller is necessary.

## Publication checks

The workflow requires a complete NSE participant CSV for the IST session and a parseable FII workbook whose internal heading matches its date. It checks the eight aggregate and instrument rows for index, Nifty, Bank Nifty and stock futures and options. NSE cash figures must reconcile before a PDF can be published. The previous comparison workbook must also match its own session. A failed validation cannot promote an earlier report.

The primary URL is https://nsearchives.nseindia.in/content/fo/fii_stats_DD-MMM-YYYY.xls. The second host is nsearchives.nseindia.com with the same file path. Month abbreviations are English. The dates come from the session clock, including across year boundaries. A missing file means waiting, not proof of a holiday or official finality.

Set Actions secrets TELEGRAM_BOT_TOKEN, TELEGRAM_BOT_ID and TELEGRAM_CHAT_ID. Keep ENABLE_BOT_DELIVERY false until the PDF has been checked. A repository variable of that name set to true permits one standard PDF on scheduled runs. Delete the variable to stop posting. Reruns skip posting. An artifact reserves each delivery date before upload across hosted runs. A reservation is an attempt, not proof of delivery. If it fails, check the group and job logs before manual recovery.

The standard generator checks provisional NSE cash flows for the current IST date. Missing or unreconciled cash inputs stop the run. Manual historical-test uses the 24 December 2026 NSE archives with known cash figures and checks for a score of -5. It cannot deliver. The daily runner does not collect supplementary VIX, GIFT or BSE Table 2 context. The review archive includes the standard PDF and a reports folder with the 15-page pre-trade report, 21-page calculation guide and 11-sheet Excel calculator. Both enhanced PDFs cover English, Tamil and Malayalam. The three files use one dated snapshot. Python checks both page counts. Node calculates Excel formula caches and checks the seven contributions, score, option levels and strike payouts against the snapshot. The hosted generator needs Chromium, Node and Python. Missing Sensex data is optional. Delivery settings and the standard Telegram PDF are unchanged. The additional files are for review only. Missing current NSE files and blocked downloads both cause skips. Check previous session, languages and fonts before enabling delivery.

## Repository safety

Windows users can install the checkout-specific guard with `python security/install_hooks.py`. It verifies a fixed Gitleaks release against its SHA-256 checksum. The hook checks outgoing history for credentials, blocks deletion of main, and rejects non-fast-forward updates to main. Install it in each new clone. Local hooks can be bypassed and do not protect web edits.

Repository security runs a read-only history scan on pushes and pull requests. No Telegram secrets are supplied to that job. A scan after a push cannot stop exposure of a committed credential. Revoke any leaked credential immediately, even if removed in a later commit.

GitHub Actions are restricted to GitHub-owned actions and full commit pins. Dependabot reviews Actions versions weekly. Review changes to the scripts, Gitleaks checksums and workflow files before merging. Keep credentials out of Git and review the reporting information in logs and PDFs before considering public visibility.
