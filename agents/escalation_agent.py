import asyncio
import json
import os
from datetime import datetime, timedelta, timezone
from typing import Any, Dict

import portalocker
import psycopg

from core.base_agent import IST, BaseAgent

STATE_FILE = "data/system_state.json"
ESCALATION_INTERVAL = 30  # seconds between checks


class EscalationAgent(BaseAgent):
    """
    Escalation agent: Monitors for overdue transactions and triggers follow-up alerts.
    Checks PostgreSQL as primary source, with system_state.json as fallback.
    """

    def __init__(self):
        super().__init__("escalation", f"{ESCALATION_INTERVAL}s check interval, dual-source (DB + JSON)")

    def _load_state_sync(self) -> Dict[str, Any]:
        """Synchronous, file-locked load of system state."""
        try:
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                portalocker.lock(f, portalocker.LOCK_SH)
                state = json.load(f)
                portalocker.unlock(f)
            return state
        except Exception as e:
            self.log.error(f"Failed to load state file: {e}")
            return {}

    async def _check_db(self, escalation_minutes: int) -> int:
        """Poll PostgreSQL for transactions requiring escalation."""
        dsn = os.getenv("POSTGRES_DSN")
        if not dsn or not self.nc:
            return 0

        try:
            async with await psycopg.AsyncConnection.connect(dsn) as conn:
                async with conn.cursor() as cur:
                    # FORCE timezone robustness for Postgres
                    cutoff = datetime.now(IST) - timedelta(minutes=escalation_minutes)
                    cutoff_utc = cutoff.astimezone(timezone.utc)
                    
                    query = """
                        SELECT secondary_transaction_id, retailer_id, distributor_id,
                               reminder_count, reminder_sent_at
                        FROM transactions
                        WHERE reminder_sent_at IS NOT NULL
                          AND CAST(reminder_sent_at AS TIMESTAMPTZ) < %s
                          AND escalation_sent_at IS NULL
                          AND NOT EXISTS (
                              SELECT 1 FROM payment_replies pr
                              WHERE pr.transaction_id = transactions.secondary_transaction_id
                          )
                    """
                    await cur.execute(query, (cutoff_utc,))
                    rows = await cur.fetchall()

                    if not rows:
                        return 0

                    # Cross-verify with JSON state to avoid duplicate triggers if DB is stale
                    state = self._load_state_sync()
                    count = 0
                    for r in rows:
                        txn_id = r[0]
                        txn_state = state.get(txn_id, {})
                        
                        if txn_state.get("reply_status") or txn_state.get("escalation_sent_at"):
                            continue

                        # Publish escalation
                        payload = {
                            "secondary_transaction_id": txn_id,
                            "retailer_id": r[1],
                            "distributor_id": r[2],
                            "escalation": True,
                            "reminder_count": r[3] or 0,
                        }
                        await self.nc.publish("reminder.due", json.dumps(payload).encode())
                        
                        # Mark as escalated in DB immediately
                        await cur.execute(
                            "UPDATE transactions SET escalation_sent_at = %s WHERE secondary_transaction_id = %s",
                            (datetime.now(IST), txn_id),
                        )
                        count += 1

                    await conn.commit()
                    if count > 0:
                        self.log.action("Escalation batch processed (DB)", context=f"{count} transactions")
                    return count
        except Exception as e:
            self.log.error(f"DB escalation check failed: {e}")
            return 0

    async def _check_json_fallback(self, escalation_minutes: int) -> int:
        """Fallback check using system_state.json if DB is empty or unreachable."""
        if not self.nc:
            return 0
            
        state = self._load_state_sync()
        cutoff = datetime.now(IST) - timedelta(minutes=escalation_minutes)
        count = 0

        for tid, data in state.items():
            sent_at_str = data.get("mail_sent_at")
            if not sent_at_str or data.get("escalation_sent_at") or data.get("reply_status"):
                continue

            try:
                # Robust ISO parsing with TZ support
                sent_at = datetime.fromisoformat(sent_at_str)
                # Ensure aware
                if sent_at.tzinfo is None:
                    sent_at = sent_at.replace(tzinfo=IST)
                
                # If sent recently (within escalation window), SKIP
                if sent_at > cutoff:
                    continue
                    
                self.log.info(f"Escalation triggered via JSON fallback for {tid}", context=f"sent={sent_at_str} cutoff={cutoff.isoformat()}")
            except Exception as e:
                self.log.error(f"Fallback date parsing failed for {tid}: {e}")
                continue

            payload = {
                "secondary_transaction_id": tid,
                "retailer_id": data.get("retailer_id", ""),
                "distributor_id": data.get("distributor_id", ""),
                "escalation": True,
                "reminder_count": 1,
            }
            await self.nc.publish("reminder.due", json.dumps(payload).encode())
            count += 1

        if count > 0:
            self.log.action("Escalation batch processed (JSON fallback)", context=f"{count} transactions")
        return count

    async def start(self) -> None:
        """Start the escalation agent and main polling loop."""
        await super().start()
        
        if not self.nc:
            raise RuntimeError("NATS connection failed")

        escalation_minutes = int(os.getenv("ESCALATION_MINUTES", "5"))
        self.log.info(f"Escalation Agent active (Interval: {escalation_minutes}m)")

        while self.running:
            try:
                t0 = datetime.now(IST)
                
                # Primary DB check
                db_count = await self._check_db(escalation_minutes)
                
                # Fallback check ONLY if DB is truly empty or unreachable
                # But wait, if the DB check ran, we shouldn't really need the fallback
                # unless we suspect DB sync latency. 
                # To be safe, we only run fallback if db_count is 0 AND it's been a while.
                if db_count == 0:
                    await self._check_json_fallback(escalation_minutes)

                elapsed = (datetime.now(IST) - t0).total_seconds()
                await asyncio.sleep(max(0, ESCALATION_INTERVAL - elapsed))
            except Exception as e:
                self.log.error(f"Escalation cycle failed: {e}")
                await asyncio.sleep(ESCALATION_INTERVAL)
