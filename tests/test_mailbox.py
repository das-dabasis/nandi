import unittest
from unittest.mock import patch

from genie_assistant.services.mailbox import mailbox_reply


class MailboxTests(unittest.TestCase):
    def test_explicit_commands_read_without_marking_seen(self):
        with patch.dict("os.environ", {
            "NANDI_MAIL_HOST": "mail.example.org",
            "NANDI_MAIL_ACCOUNT": "test@example.org",
            "NANDI_MAIL_APP_PASSWORD": "test-only",
        }), patch("genie_assistant.services.mailbox.imaplib.IMAP4_SSL") as connect:
            inbox = connect.return_value.__enter__.return_value
            inbox.select.return_value = ("OK", [])
            inbox.uid.side_effect = [
                ("OK", [b"1 2"]),
                ("OK", [(b"header", b"From: Editor\r\nSubject: Research\r\n\r\nNotes.")]),
            ]
            self.assertIsNone(mailbox_reply("Write an email to the editor"))
            connect.assert_not_called()
            self.assertIn("Notes.", mailbox_reply("Read my latest email"))
            inbox.select.assert_called_once_with("INBOX", readonly=True)
            inbox.uid.assert_called_with("fetch", b"2", "(BODY.PEEK[]<0.65536>)")
