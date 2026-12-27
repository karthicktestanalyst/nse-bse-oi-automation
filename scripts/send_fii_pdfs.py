"""Send requested existing PDFs with the installed reporting bot."""
import argparse
from pathlib import Path
import nse_participant_oi_report as report

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check-only", action="store_true")
    parser.add_argument("files", nargs="*", type=Path)
    args = parser.parse_args()
    for path in args.files:
        with path.open("rb") as f:
            if path.suffix.lower() != ".pdf" or f.read(5) != b"%PDF-":
                raise SystemExit("Invalid PDF: " + path.name)
    key = report.bot_token()
    if not key:
        raise SystemExit("Telegram bot token is unavailable.")
    sender, group = report.verify_fii_bot(key, report.expected_identity()[0])
    print("Verified configured Telegram bot and destination.")
    for path in args.files:
        receipt = path.with_name("." + path.name + ".bot-receipt")
        if receipt.exists():
            mid = receipt.read_text().strip()
            if not mid.isdecimal():
                raise SystemExit("Invalid receipt. Check the group before retrying.")
            print("Already sent", path.name, "message ID", mid)
            continue
        if args.check_only:
            print("Checked PDF", path.name)
            continue
        mid, _, _ = report.send_document_to_telegram(path, "", report.expected_identity()[0])
        print("Sent", path.name, "message ID", mid, flush=True)
        receipt.write_text(str(mid), encoding="ascii")

if __name__ == "__main__":
    main()
