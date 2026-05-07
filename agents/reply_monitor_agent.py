import asyncio
import email
import email.utils
import imaplib
import json
import os
from datetime import datetime
from typing import Any, Dict, List, Set

from core.base_agent import IST, BaseAgent
from core.utils import clean_body_text, decode_subject, extract_txn_id


class ReplyMonitorAgent(BaseAgent):
    """
    Monitors an IMAP inbox for payment reminder replies.
    Uses threaded polling to avoid blocking the event loop.
    """

    def __init__(self):
        super().__init__("reply_monitor", "threaded IMAP polling for incoming replies")
        self.processed_emails: Set[str] = set()

    def _extract_body(self, msg: email.message.Message) -> str:
        """Helper to recursively extract plain text from email parts."""
        try:
            if msg.is_multipart():
                for part in msg.walk():
                    if part.get_content_type() == "text/plain":
                        payload = part.get_payload(decode=True)
                        if payload:
                            return payload.decode(errors="replace")
            else:
                payload = msg.get_payload(decode=True)
                if payload:
                    return payload.decode(errors="replace")
        except Exception:
            pass
        return ""

    def _poll_imap_sync(self) -> List[Dict[str, Any]]:
        """Synchronous IMAP polling logic for execution in a thread."""
        captured_replies: List[Dict[str, Any]] = []
        host = os.getenv("IMAP_HOST")
        user = os.getenv("IMAP_USER")
        pw = os.getenv("IMAP_PASS")
        port = int(os.getenv("IMAP_PORT", "993"))

        if not all([host, user, pw]):
            self.log.error("IMAP credentials missing")
            return []

        mail = None
        try:
            if port == 993:
                mail = imaplib.IMAP4_SSL(host, port)
            else:
                mail = imaplib.IMAP4(host, port)
            
            mail.login(user, pw)
            mail.select("INBOX")

            # Search for relevant subjects only
            status, msg_ids = mail.search(
                None,
                '(OR SUBJECT "Payment Reminder" (OR SUBJECT "ESCALATION" SUBJECT "WARNING"))',
            )
            
            if status != "OK" or not msg_ids[0]:
                return []

            for msg_id in msg_ids[0].split():
                try:
                    _, data = mail.fetch(msg_id, "(BODY.PEEK[])")
                    if not data or not data[0]:
                        continue

                    msg = email.message_from_bytes(data[0][1])
                    mid = msg.get("Message-ID") or f"no-id-{msg_id}"
                    uid = f"{msg_id}_{mid}"
                    
                    if uid in self.processed_emails:
                        continue

                    # Decode Subject using utility
                    subject = decode_subject(msg.get("Subject", ""))
                    
                    # Ignore bounces and auto-replies
                    subj_lower = subject.lower()
                    if any(x in subj_lower for x in ["undeliverable", "returned", "failure", "out of office", "auto-reply", "rejected"]):
                        continue
                        
                    txn_id = extract_txn_id(subject)
                    
                    if not txn_id:
                        continue

                    # Extract Timestamp
                    received_at = datetime.now(IST).isoformat()
                    date_header = msg.get("Date")
                    if date_header:
                        try:
                            received_at = email.utils.parsedate_to_datetime(date_header).isoformat()
                        except Exception:
                            pass

                    # Extract and Clean Body using utility
                    body = self._extract_body(msg)
                    clean_body = clean_body_text(body)

                    captured_replies.append({
                        "transaction_id": txn_id,
                        "raw_reply": clean_body,
                        "received_at": received_at,
                    })
                    self.processed_emails.add(uid)
                    self.log.info(f"Captured reply for txn {txn_id}")
                except Exception as e:
                    self.log.error(f"Failed to process email {msg_id}: {e}")
        except Exception as e:
            self.log.error(f"IMAP poll failed: {e}")
        finally:
            if mail:
                try:
                    mail.logout()
                except Exception:
                    pass
        return captured_replies

    async def start(self) -> None:
        """Start the monitor agent and periodic polling loop."""
        await super().start()
        
        poll_interval = int(os.getenv("IMAP_POLL_SECONDS", "30"))
        self.log.info(f"Reply Monitor active ({poll_interval}s interval)")

        while self.running:
            try:
                # Poll IMAP in a thread to keep event loop free
                replies = await asyncio.to_thread(self._poll_imap_sync)
                
                if self.nc:
                    for r in replies:
                        await self.nc.publish("reply.monitored", json.dumps(r).encode())
                
                await asyncio.sleep(poll_interval)
            except Exception as e:
                self.log.error(f"Monitoring cycle failed: {e}")
                await asyncio.sleep(poll_interval)
