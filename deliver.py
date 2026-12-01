"""Sends the newest PDF(s) in the output folder to you on Telegram."""
import os
import sys
from pathlib import Path

import requests

token = os.environ.get("TELEGRAM_BOT_TOKEN")
chat_id = os.environ.get("TELEGRAM_CHAT_ID")
if not token or not chat_id:
    print("Telegram is not set up yet (missing TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID). Skipping delivery.")
    sys.exit(0)

pdfs = sorted(Path(__file__).parent.glob("output/*.pdf"))
if not pdfs:
    print("No new PDF in this run (probably a backup run that was skipped). Nothing to send.")
    sys.exit(0)

for pdf in pdfs:
    if pdf.stem.startswith("ideas"):
        caption = f"Your weekly Ideas edition ({pdf.stem[-10:]})"
    elif pdf.stem.startswith("demo"):
        caption = "Sample edition (layout test)"
    else:
        caption = f"Your morning paper ({pdf.stem[-10:]})"
    with open(pdf, "rb") as f:
        r = requests.post(f"https://api.telegram.org/bot{token}/sendDocument",
                          data={"chat_id": chat_id, "caption": caption},
                          files={"document": (pdf.name, f, "application/pdf")}, timeout=120)
    if r.status_code != 200:
        # Never print the token. Show only Telegram's own explanation.
        sys.exit(f"Telegram refused the file: {r.status_code} {r.json().get('description', '')}")
    print(f"Sent {pdf.name} to Telegram.")
