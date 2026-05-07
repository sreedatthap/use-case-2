import asyncio
import json
import os
import time
from typing import Any, Dict, List, Tuple

import portalocker
import psycopg

from core.base_agent import BaseAgent

STATE_FILE = "data/system_state.json"


class StateWriteAgent(BaseAgent):
    """
    Dual-write agent: system_state.json (UI) + PostgreSQL (escalation/analytics).
    Uses an internal queue for batched, locked JSON writes.
    """

    def __init__(self):
        super().__init__("state_write", "NATS subscriber + dual-write (JSON+PostgreSQL)")
        self.update_queue: asyncio.Queue = asyncio.Queue()

    async def _persistent_writer(self) -> None:
        """Consume the queue and perform batched, locked writes every 0.5 seconds."""
        while self.running:
            try:
                updates: List[Tuple[str, Dict[str, Any]]] = []
                # Wait for at least one update
                update = await self.update_queue.get()
                updates.append(update)

                # Batching window: wait 0.5s for more updates
                await asyncio.sleep(0.5)
                while not self.update_queue.empty():
                    updates.append(self.update_queue.get_nowait())

                # Perform a single locked write for all collected updates
                self._apply_batch_to_json(updates)
                
                for _ in range(len(updates)):
                    self.update_queue.task_done()
            except Exception as e:
                self.log.error("Batch write thread failed", context=str(e))

    def _apply_batch_to_json(self, updates: List[Tuple[str, Dict[str, Any]]]) -> None:
        """Atomic synchronous write to system_state.json using a temporary file."""
        tmp_path = f"{STATE_FILE}.tmp"
        try:
            # 1. Read current state (Shared Lock)
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                portalocker.lock(f, portalocker.LOCK_SH)
                state = json.load(f)
                portalocker.unlock(f)

            # 2. Apply updates in memory
            for tid, fields in updates:
                if tid in state:
                    state[tid].update(fields)

            # 3. Write to temporary file
            with open(tmp_path, "w", encoding="utf-8") as f:
                json.dump(state, f, indent=2)

        except Exception as e:
            self.log.error(f"JSON data prep failed: {e}")
            return

        # 4. Atomic Rename with Retries (Robust for Windows file locks)
        for attempt in range(5):
            try:
                os.replace(tmp_path, STATE_FILE)
                self.log.action("Batch write applied (Atomic)", context=f"{len(updates)} updates")
                return
            except PermissionError:
                # File is likely being read by the Dashboard
                time.sleep(0.1)
            except Exception as e:
                self.log.error(f"JSON replace failed: {e}")
                break
                
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except Exception:
                pass

    async def _ensure_transaction_exists(self, tid: str, db: psycopg.AsyncConnection) -> bool:
        """Ensure transaction exists in PostgreSQL. Insert from system_state.json if not."""
        try:
            async with db.cursor() as cur:
                await cur.execute(
                    "SELECT secondary_transaction_id FROM transactions WHERE secondary_transaction_id = %s",
                    (tid,),
                )
                if await cur.fetchone():
                    return True

            # Transaction doesn't exist — insert from system_state.json
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                portalocker.lock(f, portalocker.LOCK_SH)
                state = json.load(f)
                portalocker.unlock(f)

            if tid not in state:
                self.log.warning(f"Txn {tid} not found in system_state.json — cannot seed DB")
                return False

            data = state[tid]
            async with db.cursor() as cur:
                await cur.execute(
                    """INSERT INTO transactions
                       (distributor_id, retailer_id, sku_name, transaction_date,
                        secondary_gross_value, secondary_tax_amount, secondary_net_value,
                        product_category_snapshot, secondary_transaction_id)
                       VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                       ON CONFLICT (secondary_transaction_id) DO NOTHING""",
                    (
                        data.get("distributor_id"),
                        data.get("retailer_id"),
                        data.get("sku_name"),
                        data.get("transaction_date"),
                        data.get("gross_value") or data.get("secondary_gross_value", 0),
                        data.get("tax_amount") or data.get("secondary_tax_amount", 0),
                        data.get("net_value") or data.get("secondary_net_value", 0),
                        data.get("product_category_snapshot"),
                        tid,
                    ),
                )
                await db.commit()
                self.log.info(f"DB INSERT: Transaction {tid} seeded into PostgreSQL")
                return True

        except Exception as e:
            self.log.error(f"ensure_transaction_exists failed for {tid}: {e}")
            await db.rollback()
            return False

    async def handle_parsed_reply(self, msg: Any, db: psycopg.AsyncConnection) -> None:
        """Update both JSON state and DB when a reply is parsed."""
        try:
            d = json.loads(msg.data)
            tid = d.get("transaction_id")
            if not tid:
                return

            # Queue JSON update
            await self.update_queue.put((
                tid,
                {
                    "reply_status": True,
                    "reply_content": d.get("raw_reply"),
                    "promised_date": d.get("date"),
                    "replied_at": d.get("received_at"),
                }
            ))

            # Persistent DB update
            if await self._ensure_transaction_exists(tid, db):
                await db.execute(
                    """INSERT INTO payment_replies
                       (transaction_id, retailer_id, distributor_id,
                        reply_received_at, promised_payment_date, raw_reply)
                       SELECT %s, retailer_id, distributor_id, %s, %s, %s
                       FROM transactions WHERE secondary_transaction_id = %s
                       ON CONFLICT DO NOTHING""",
                    (tid, d.get("received_at"), d.get("date"), d.get("raw_reply"), tid),
                )
                await db.commit()
                self.log.action("Reply persisted to DB", context=f"txn={tid}")
        except Exception as e:
            self.log.error("Failed to handle parsed reply", context=str(e))
            await db.rollback()

    async def handle_reminder_sent(self, msg: Any, db: psycopg.AsyncConnection) -> None:
        """Update state when a reminder or escalation is sent."""
        try:
            d = json.loads(msg.data)
            tid = d.get("transaction_id")
            if not tid:
                return

            is_escalation = d.get("escalation", False)
            sent_at = d.get("sent_at")
            is_dispatched = d.get("delivery_status") == "dispatched"

            # JSON update
            json_update = {"mail_status": is_dispatched}
            if sent_at and is_dispatched:
                json_update["mail_sent_at"] = sent_at
                if is_escalation:
                    json_update["escalation_sent_at"] = sent_at
            await self.update_queue.put((tid, json_update))

            if not is_dispatched:
                return

            # DB update
            if await self._ensure_transaction_exists(tid, db):
                if is_escalation:
                    await db.execute(
                        "UPDATE transactions SET escalation_sent_at = %s WHERE secondary_transaction_id = %s",
                        (sent_at, tid),
                    )
                else:
                    await db.execute(
                        "UPDATE transactions SET reminder_sent_at = %s WHERE secondary_transaction_id = %s",
                        (sent_at, tid),
                    )
                await db.commit()
                self.log.action("DB status updated", context=f"txn={tid} type={'escalation' if is_escalation else 'reminder'}")
        except Exception as e:
            self.log.error("Failed to handle sent reminder", context=str(e))
            await db.rollback()

    async def start(self) -> None:
        """Start the state write agent and its subscribers."""
        await super().start()
        
        if not self.nc:
            raise RuntimeError("NATS connection not established")

        # Start background JSON writer
        asyncio.create_task(self._persistent_writer())

        try:
            dsn = os.getenv("POSTGRES_DSN", "").strip()
            async with await psycopg.AsyncConnection.connect(dsn) as db:
                sub_p = await self.nc.subscribe("reply.parsed", queue="state_writer")
                sub_s = await self.nc.subscribe("reminder.sent", queue="state_writer")
                
                self.log.info("Subscribed to reply.parsed and reminder.sent")

                # Process messages
                async def process_p():
                    async for m in sub_p.messages:
                        await self.handle_parsed_reply(m, db)

                async def process_s():
                    async for m in sub_s.messages:
                        await self.handle_reminder_sent(m, db)

                await asyncio.gather(process_p(), process_s())
        except Exception as e:
            self.log.error("State writer execution failed", context=str(e))
            raise
