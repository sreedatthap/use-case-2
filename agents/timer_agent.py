import asyncio
import json
import os
from datetime import datetime, timedelta
from typing import Dict, List, Tuple, Optional

import portalocker

from core.base_agent import IST, BaseAgent

# ─── Constants ────────────────────────────────────────────────────────────────
STATE_FILE = "data/system_state.json"
CONFIG_FILE = "data/trigger_config.json"
T45_CHECKPOINT_FILE = "data/checkpoints/t45_daily_checkpoint.json"
TRIGGER_CHECKPOINT = "data/checkpoints/last_trigger.json"
CHECK_INTERVAL = 1  # seconds


class TimerAgent(BaseAgent):
    """
    Timer agent: Orchestrates auto-triggers and daily data recalculations.
    Ensures high-precision firing of automated payment reminders.
    """

    def __init__(self):
        super().__init__("timer", f"{CHECK_INTERVAL}s interval + daily T-30 recalculation")
        self.t45_last_check: Optional[str] = None

    def _get_today_batches(self) -> Dict[Tuple[str, str], List[str]]:
        """Identify pending (unsent) transactions exactly 45 days old."""
        if not os.path.exists(STATE_FILE):
            return {}

        try:
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                portalocker.lock(f, portalocker.LOCK_SH)
                state = json.load(f)
                portalocker.unlock(f)
        except Exception as e:
            self.log.error(f"Failed to load state: {e}")
            return {}

        today = datetime.now(IST)
        target_dt = (today - timedelta(days=30)).date()

        batches: Dict[Tuple[str, str], List[str]] = {}
        for tid, d in state.items():
            if d.get("mail_status"):
                continue  # Skip already sent
            
            try:
                txn_dt = datetime.strptime(d.get("transaction_date", ""), "%d/%m/%Y").date()
                # Strict EXACT T-30 match based on physical system clock
                if txn_dt == target_dt:
                    key = (d.get("distributor_id", "N/A"), d.get("retailer_id", "N/A"))
                    batches.setdefault(key, []).append(tid)
            except Exception:
                pass

        return batches

    async def _daily_t45_recalculation(self) -> None:
        """One-per-day update of the target_date field in system_state.json."""
        today = datetime.now(IST).strftime("%Y-%m-%d")

        # Check if already run today
        checkpoint = self.load_checkpoint()
        if checkpoint.get("last_run_date") == today:
            return

        self.log.info(f"Starting daily T-30 recalculation for {today}")

        try:
            with open(STATE_FILE, "r+", encoding="utf-8") as f:
                portalocker.lock(f, portalocker.LOCK_EX)
                state = json.load(f)
                
                today_dt = datetime.now(IST)
                target_date = (today_dt - timedelta(days=30)).strftime("%Y-%m-%d")
                
                for tid in state:
                    state[tid]["target_date"] = target_date

                f.seek(0)
                f.truncate()
                json.dump(state, f, indent=2)
                portalocker.unlock(f)

            self.save_checkpoint({
                "last_run_date": today,
                "transactions_updated": len(state),
                "target_date": target_date,
                "timestamp": datetime.now(IST).isoformat(),
            })
            self.log.action("T-30 recalculation completed", context=f"target={target_date}")
        except Exception as e:
            self.log.error(f"T-30 recalculation failed: {e}")

    async def _check_auto_trigger(self) -> None:
        """Verify if current time matches configured trigger and publish events."""
        if not os.path.exists(CONFIG_FILE) or not self.nc:
            return

        try:
            with open(CONFIG_FILE, "r") as f:
                cfg = json.load(f)
            
            if not cfg.get("auto_enabled") or not cfg.get("trigger_time"):
                return

            # Normalize trigger time to HH:MM (24h)
            now = datetime.now(IST)
            now_hhmm = now.strftime("%H:%M")
            trigger_time_str = cfg["trigger_time"].strip().upper()
            
            try:
                trigger_dt = datetime.strptime(trigger_time_str, "%I:%M %p")
                trigger_hhmm = trigger_dt.strftime("%H:%M")
            except ValueError:
                trigger_hhmm = trigger_time_str  # Assume already 24h

            if now_hhmm != trigger_hhmm:
                return

            # Idempotency check: once per calendar minute
            minute_key = now.strftime("%Y-%m-%d %H:%M")
            if os.path.exists(TRIGGER_CHECKPOINT):
                with open(TRIGGER_CHECKPOINT, "r") as f:
                    if json.load(f).get("last_trigger_minute") == minute_key:
                        return

            distributors = cfg.get("selected_distributors", [])
            batches = self._get_today_batches()
            
            publish_count = 0
            for (did, rid), tids in batches.items():
                if did in distributors:
                    payload = {
                        "secondary_transaction_id": tids[0],
                        "retailer_id": rid,
                        "distributor_id": did,
                        "additional_transactions": tids[1:],
                        "auto_trigger": True,
                    }
                    await self.nc.publish("reminder.due", json.dumps(payload).encode())
                    publish_count += 1

            if publish_count > 0:
                self.log.action("Auto-trigger FIRED", context=f"batches={publish_count}")
                with open(TRIGGER_CHECKPOINT, "w") as f:
                    json.dump({"last_trigger_minute": minute_key}, f)
        except Exception as e:
            self.log.error(f"Auto-trigger check failed: {e}")

    async def start(self) -> None:
        """Start the timer agent and its internal cycles."""
        await super().start()
        
        self.log.info("Timer Agent active")

        while self.running:
            try:
                t0 = datetime.now(IST)
                
                # Midnight T-30 Recalculation
                current_date = t0.strftime("%Y-%m-%d")
                if self.t45_last_check != current_date:
                    if t0.hour == 0 and t0.minute < 5:
                        await self._daily_t45_recalculation()
                        self.t45_last_check = current_date

                # Check Alarm
                await self._check_auto_trigger()

                elapsed = (datetime.now(IST) - t0).total_seconds()
                await asyncio.sleep(max(0, CHECK_INTERVAL - elapsed))
            except Exception as e:
                self.log.error(f"Timer cycle error: {e}")
                await asyncio.sleep(CHECK_INTERVAL)
