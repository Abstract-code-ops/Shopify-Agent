"""Email the results and the end of a log, with files attached, to GMAIL_ADDRESS from itself.

    python scripts/email_me.py "Subject" run.log data/clothes/skipped.csv

The results are the log's lines that start with "Result: ". GMAIL_APP_PASSWORD is a
Google app password, not the account's own password; the spaces Google shows in it are ignored.
"""

import os
import smtplib
import sys
from email.message import EmailMessage
from pathlib import Path

LAST_LINES = 60
RESULT = "Result: "


def main(subject: str, log: str, *attachments: str) -> None:
    address = os.environ["GMAIL_ADDRESS"]
    message = EmailMessage()
    message["Subject"], message["From"], message["To"] = subject, address, address
    lines = Path(log).read_text(errors="replace").splitlines() if Path(log).exists() else []
    run = os.environ.get("RUN_URL", "")
    results = [line.removeprefix(RESULT) for line in lines if line.startswith(RESULT)]
    parts = [*(results or ["No results: it stopped early."]), "", run, "", "End of the log:", ""]
    message.set_content("\n".join(parts + lines[-LAST_LINES:]))
    for name in (log, *attachments):
        if Path(name).exists():
            message.add_attachment(
                Path(name).read_bytes(), maintype="text", subtype="plain", filename=Path(name).name
            )
    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as gmail:
        gmail.login(address, "".join(os.environ["GMAIL_APP_PASSWORD"].split()))
        gmail.send_message(message)


if __name__ == "__main__":
    main(*sys.argv[1:])
