"""Explicit inbox commands that do not require a language model."""
from email import policy
from email.parser import BytesParser
import imaplib
import os
import re
import ssl


def mailbox_reply(request: str) -> str | None:
    command = " ".join(request.casefold().split()).rstrip(".!?")
    match = re.fullmatch(
        r"(?:please )?(?:check|show|list) (?:my )?(?:(unread|recent) )?(?:mail|email|inbox)",
        command,
    )
    read_latest = bool(re.fullmatch(r"(?:please )?read (?:my |the )?(?:latest|newest) (?:mail|email|message)", command))
    if not match and not read_latest:
        return None
    host, account, password = (
        os.getenv("NANDI_MAIL_" + key, "").strip() for key in ("HOST", "ACCOUNT", "APP_PASSWORD")
    )
    if not all((host, account, password)):
        return "Set up an IMAP mailbox in Nandi’s private environment file before checking mail."
    unread_only = bool(match and match[1] == "unread")
    try:
        with imaplib.IMAP4_SSL(host, ssl_context=ssl.create_default_context(), timeout=12) as inbox:
            inbox.login(account, password)
            status, _ = inbox.select("INBOX", readonly=True)
            if status != "OK":
                return "The mail service did not let Nandi open the inbox."
            status, data = inbox.uid("search", None, "UNSEEN" if unread_only else "ALL")
            if status != "OK":
                return "The mail service could not list messages."
            lines = []
            for uid in reversed(data[0].split()[-(1 if read_latest else 5):]):
                query = "(BODY.PEEK[]<0.65536>)" if read_latest else "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT)])"
                status, parts = inbox.uid("fetch", uid, query)
                if status != "OK":
                    continue
                header = next((part[1] for part in parts if isinstance(part, tuple)), None)
                if header:
                    message = BytesParser(policy=policy.default).parsebytes(header)
                    sender = " ".join(str(message.get("From", "Unknown sender")).split())[:150]
                    subject = " ".join(str(message.get("Subject", "(no subject)")).split())[:200]
                    lines.append(f"{sender} — {subject}")
                    if read_latest:
                        body = message.get_body(preferencelist=("plain",))
                        excerpt = body.get_content().strip()[:2500] if body is not None else ""
                        return lines[0] + "\n\n" + (excerpt or "No plain-text excerpt is available.")
            if not lines:
                return "No readable unread messages." if unread_only else "No readable recent messages."
            return ("Recent unread mail\n" if unread_only else "Recent mail\n") + "\n".join(lines)
    except (imaplib.IMAP4.error, OSError, ValueError):
        return "Could not connect to the mailbox. Check the server settings and app password."
