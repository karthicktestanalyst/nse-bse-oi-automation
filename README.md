# Daily OI starter

Private repository. Set main as default branch. Scheduled for 19:15 India time on weekdays. Run Daily OI manually in check-bot mode to verify credentials or draft mode after publication. Both manual modes prevent sending. A skipped run creates no artifact.

Set Actions secrets TELEGRAM_BOT_TOKEN, TELEGRAM_BOT_ID and TELEGRAM_CHAT_ID. Keep ENABLE_BOT_DELIVERY false until the PDF has been checked. A repository variable of that name set to true permits one standard PDF on scheduled runs. Delete the variable to stop posting. No scheduled retries. Reruns skip posting. An artifact reserves each delivery date before upload across hosted runs. A reservation is an attempt, not proof of delivery. If it fails, check the group and job logs before manual recovery.

The standard generator checks provisional NSE cash flows for the current IST date. Missing or unreconciled cash inputs stop the run. Manual historical-test uses the 24 December 2026 NSE archives with known cash figures and checks for a score of -5. It cannot deliver. The daily runner does not collect supplementary VIX, GIFT or BSE Table 2 context. It does not recreate the separate 15-page and 21-page reports, workbook or HTML message series. Missing current NSE files and blocked downloads both cause skips. Check previous session, languages and fonts before enabling delivery.

Keep credentials out of Git. Use read-only workflow permissions and protect main where available. Review edits to workflows and scripts before merging. Do not run untrusted code with bot credentials.
