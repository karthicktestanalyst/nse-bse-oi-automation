# Daily OI starter

Private repository. Set main as default branch. Scheduled for 19:15 India time on weekdays. Run Daily OI manually in check-bot mode to verify credentials or draft mode after publication. Both manual modes prevent sending. A skipped run creates no artifact.

Set Actions secrets TELEGRAM_BOT_TOKEN, TELEGRAM_BOT_ID and TELEGRAM_CHAT_ID. Keep ENABLE_BOT_DELIVERY unset until the PDF has been checked. A repository variable of that name set to true permits one standard PDF on scheduled runs. Delete the variable to stop posting. No scheduled retries. Reruns skip posting. Receipts do not persist across independent hosted machines.

This starter uses the installed standard generator. It does not collect external cash flow and market context JSON or BSE participant Table 2, which may leave fields and scores incomplete. It does not recreate the custom 15-page and 21-page reports, workbook or HTML message series. Missing NSE files and blocked downloads both cause skips. Check source availability, score inputs, previous session, languages and fonts before enabling delivery.

Keep credentials out of Git. Use read-only workflow permissions and protect main where available. Review edits to workflows and scripts before merging. Do not run untrusted code with bot credentials.
