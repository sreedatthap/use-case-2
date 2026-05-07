import asyncio
import json
import os
import smtplib
import time
from datetime import datetime
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Any, Dict, List, Tuple

import portalocker
from jinja2 import Environment, FileSystemLoader

from core.base_agent import IST, BaseAgent

# ─── Constants ────────────────────────────────────────────────────────────────
CACHE_TTL = 30          # seconds to cache system_state
MAX_RETRIES = 2         # per-email retry attempts
SMTP_TIMEOUT = 25       # seconds per SMTP connection
DEDUP_WINDOW = 90       # seconds — ignore duplicate msg_id


class EmailDispatchAgent(BaseAgent):
    """
    High-throughput email dispatch agent.
    All emails for a batch are dispatched concurrently using asyncio.to_thread.
    """

    def __init__(self):
        super().__init__("email_dispatch", "parallel SMTP dispatch — high-throughput")
        self.jinja = Environment(loader=FileSystemLoader("templates"), autoescape=True)
        self._state_cache: Dict[str, Any] = {"data": None, "ts": 0.0}
        self._processed: Dict[str, float] = {}
        self._active_tasks: set[asyncio.Task] = set()

    def _get_smtp_credentials(self) -> Tuple[str, int, str, str]:
        """Fetch SMTP settings from environment."""
        return (
            os.getenv("SMTP_HOST", "smtp.gmail.com"),
            int(os.getenv("SMTP_PORT", "587")),
            os.getenv("SMTP_SENDER_EMAIL", ""),
            os.getenv("SMTP_APP_PASSWORD", ""),
        )

    def _load_state(self) -> Dict[str, Any]:
        """Load and cache system state with locking and TTL."""
        now = time.time()
        if self._state_cache["data"] and (now - self._state_cache["ts"]) < CACHE_TTL:
            return self._state_cache["data"]

        try:
            with open("data/system_state.json", "r", encoding="utf-8") as f:
                portalocker.lock(f, portalocker.LOCK_SH)
                state = json.load(f)
                portalocker.unlock(f)
            self._state_cache = {"data": state, "ts": now}
            return state
        except Exception as e:
            self.log.error(f"State load failed: {e}")
            return self._state_cache.get("data") or {}

    def _send_one_email_sync(self, to_addr: str, subject: str, html: str) -> Tuple[bool, str]:
        """Synchronous SMTP delivery logic intended for execution in a thread."""
        host, port, sender, password = self._get_smtp_credentials()
        if not sender or not to_addr:
            return False, "Missing sender or recipient address"

        msg = MIMEMultipart("alternative")
        msg["Subject"] = subject
        msg["From"] = sender
        msg["To"] = to_addr
        msg_id = f"<{time.time():.0f}.{id(msg)}@{host}>"
        msg["Message-ID"] = msg_id
        msg.attach(MIMEText(html, "html", "utf-8"))

        for attempt in range(1, MAX_RETRIES + 2):
            try:
                with smtplib.SMTP(host, port, timeout=SMTP_TIMEOUT) as smtp:
                    smtp.ehlo()
                    if port == 587:
                        smtp.starttls()
                        smtp.ehlo()
                    if password and host not in ("localhost", "127.0.0.1", "mailpit"):
                        smtp.login(sender, password)
                    
                    smtp.sendmail(sender, [to_addr], msg.as_string())
                    return True, f"OK · {host} · MsgID: {msg_id}"
            except Exception as e:
                detail = f"Attempt {attempt} failed: {e}"
                if attempt <= MAX_RETRIES:
                    time.sleep(2 ** (attempt - 1))
                else:
                    return False, detail
        return False, "Max retries exceeded"

    async def handle_reminder(self, payload: Dict[str, Any]) -> None:
        """Process a single reminder/escalation dispatch request."""
        t0 = time.time()
        msg_id = payload.get("dispatch_batch_id") or payload.get("secondary_transaction_id")
        
        # Deduplication
        if (t0 - self._processed.get(msg_id, 0.0)) < DEDUP_WINDOW:
            return

        state = self._load_state()
        txn_id = payload.get("secondary_transaction_id")
        all_ids = [txn_id] + [str(x) for x in payload.get("additional_transactions", [])]

        if txn_id not in state:
            return

        main_txn = state[txn_id]
        is_escalation = payload.get("escalation", False)
        to_addr = os.getenv("RETAILER_EMAIL", "")

        if not to_addr:
            self.log.error("RETAILER_EMAIL not set")
            return

        # Render template
        template_name = "escalation_email.html" if is_escalation else "reminder_email.html"
        subject_prefix = "ESCALATION: " if is_escalation else ""
        subject = (f"{subject_prefix}Payment Follow-up — {main_txn.get('distributor_id')} "
                   f"· {main_txn.get('transaction_date')} [{txn_id}]")

        try:
            items: List[Dict[str, Any]] = []
            total = 0.0
            for tid in all_ids:
                d = state.get(tid)
                if d:
                    items.append({
                        "sku_name": d.get("sku_name", "N/A"),
                        "secondary_gross_value": d.get("gross_value", 0.0),
                        "secondary_tax_amount": d.get("tax_amount", 0.0),
                        "secondary_net_value": d.get("net_value", 0.0),
                    })
                    total += d.get("net_value", 0.0)

            tpl = self.jinja.get_template(template_name)
            html = tpl.render(
                retailer_id=main_txn.get("retailer_id", ""),
                distributor_id=main_txn.get("distributor_id", ""),
                transaction_date=main_txn.get("transaction_date", ""),
                items=items,
                total_payable=total,
                transaction_id=txn_id,
                all_transaction_ids=all_ids,
            )
        except Exception as e:
            self.log.error(f"Template rendering failed: {e}")
            return

        # Parallel dispatch
        success, detail = await asyncio.to_thread(self._send_one_email_sync, to_addr, subject, html)
        elapsed = round(time.time() - t0, 3)

        if success:
            self._processed[msg_id] = time.time()
            self._state_cache["ts"] = 0.0  # Invalidate cache
            
            self.log.action(f"Delivered to {to_addr}", context=f"txn={txn_id} t={elapsed}s")
            
            if self.nc:
                event = {
                    "transaction_id": txn_id,
                    "sent_at": datetime.now(IST).isoformat(),
                    "escalation": is_escalation,
                    "grouped_transactions": all_ids,
                    "delivery_status": "dispatched",
                }
                # Publish for each ID in the batch
                for tid in all_ids:
                    e = event.copy()
                    e["transaction_id"] = tid
                    await self.nc.publish("reminder.sent", json.dumps(e).encode())
        else:
            self.log.error(f"Delivery FAILED for {txn_id}", context=detail)
            if self.nc:
                for tid in all_ids:
                    await self.nc.publish("reminder.sent", json.dumps({
                        "transaction_id": tid,
                        "delivery_status": "failed",
                        "error_reason": detail
                    }).encode())

    async def start(self) -> None:
        """Start the dispatch agent and listen for reminder requests."""
        await super().start()
        
        if not self.nc:
            raise RuntimeError("NATS connection not established")

        sub = await self.nc.subscribe("reminder.due")
        self.log.info("Listening on reminder.due")

        async for msg in sub.messages:
            try:
                payload = json.loads(msg.data)
                task = asyncio.create_task(self.handle_reminder(payload))
                self._active_tasks.add(task)
                task.add_done_callback(self._active_tasks.discard)
            except Exception as e:
                self.log.error(f"Failed to process NATS message: {e}")
