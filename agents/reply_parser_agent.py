import json
import re
from datetime import datetime, timedelta
from typing import Any, Dict, List, Tuple

import dateparser
import requests

from core.base_agent import IST, BaseAgent

# ─── Constants ────────────────────────────────────────────────────────────────
DUCKLING_URL = "http://duckling:8000"


def is_split_payment(text: str) -> bool:
    """Detect if the reply indicates a split payment plan."""
    text_lower = text.lower()
    has_multiple_days = len(re.findall(r"\b\d+\s*days?\b", text_lower)) > 1
    has_absolute_and_relative = (
        len(re.findall(r"\d{1,2}(?:st|nd|rd|th)?\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)", text_lower)) > 0
        and "days" in text_lower
    )
    has_split_keywords = any(
        word in text_lower for word in ["half", "partial", "remaining", "balance", "rest", "next"]
    )
    return (has_multiple_days or has_absolute_and_relative) and has_split_keywords


def extract_day_durations_with_context(text: str) -> List[Tuple[int, bool]]:
    """
    Extract durations like 'in 10 days' or 'next 5 days'.
    Returns list of (days: int, is_relative: bool).
    is_relative = True if it uses keywords like 'next', 'additional', etc.
    """
    patterns = [
        (r"(?:next|additional|another|extra)\s+(\d+)\s*days?", True),
        (r"(?:in|within|after)\s+(\d+)\s*days?", False),
        (r"\b(\d+)\s*days?\b", False),
    ]
    results: List[Tuple[int, bool]] = []
    seen_indices: set[int] = set()

    for pattern, is_relative in patterns:
        for match in re.finditer(pattern, text.lower()):
            if match.start() not in seen_indices:
                results.append((int(match.group(1)), is_relative))
                seen_indices.add(match.start())
    return results


def parse_reply(text: str, received_at_str: str) -> Dict[str, Any]:
    """
    Primary parsing logic for extracting payment promises.
    Uses Duckling, Regex, and Dateparser.
    """
    res: Dict[str, Any] = {"is_split_payment": is_split_payment(text)}
    
    # 1. Attempt Duckling
    try:
        reftime = int(datetime.fromisoformat(received_at_str).timestamp() * 1000)
        resp = requests.post(
            f"{DUCKLING_URL}/parse",
            data={"locale": "en_IN", "text": text, "dims": '["time","duration","amount-of-money"]', "reftime": reftime},
            timeout=5,
        )
        entities = resp.json()
        for e in entities:
            if e["dim"] == "time":
                res["date"] = e["value"]["value"][:10]
            if e["dim"] == "duration":
                val = e["value"]
                if val.get("unit") == "day":
                    res["days"] = val["value"]
                elif "normalized" in val:
                    res["days"] = round(val["normalized"]["value"] / 86400)
            if e["dim"] == "amount-of-money":
                res["amount"] = e["value"]["value"]
    except Exception:
        pass

    # 2. Split Payment Analysis
    days_with_context = extract_day_durations_with_context(text)
    if days_with_context:
        if len(days_with_context) > 1:
            first_days, _ = days_with_context[0]
            total_days = first_days
            for days, is_relative in days_with_context[1:]:
                if is_relative:
                    total_days += days
                else:
                    total_days = max(total_days, days)
            res["days"] = total_days
        else:
            res["days"] = days_with_context[0][0]

    # 3. Fallback to Dateparser
    if "date" not in res and "days" not in res:
        # Clean noise for dateparser
        clean_text = text.lower()
        noise_prefixes = [
            "i will pay remaining amount on",
            "i will pay remaining on",
            "pat remaining on",
            "pay remaining on",
            "promise to pay on",
            "will pay on",
            "payment on",
            "pay on",
            "amount on",
            "paid on",
        ]
        for noise in noise_prefixes:
            clean_text = clean_text.replace(noise, "")
        
        # Strip general "on " at the start if it remains
        clean_text = re.sub(r"^\s*on\s+", "", clean_text)
        
        parsed_date = dateparser.parse(
            clean_text.strip(),
            settings={
                "PREFER_DATES_FROM": "future",
                "RELATIVE_BASE": datetime.fromisoformat(received_at_str).replace(tzinfo=None),
                "DATE_ORDER": "DMY", # Common in India/Europe
            }
        )
        if parsed_date:
            res["date"] = parsed_date.strftime("%Y-%m-%d")

    return res


class ReplyParserAgent(BaseAgent):
    """Event-driven reply parsing agent."""

    def __init__(self):
        super().__init__("reply_parser", "natural language payment promise extractor")

    async def handle_reply_monitor(self, msg: Any) -> None:
        """Handle incoming reply notifications and publish parsed results."""
        try:
            d = json.loads(msg.data)
            text = d.get("raw_reply", "")
            received_at = d.get("received_at", datetime.now(IST).isoformat())

            if not text:
                return

            parsed = parse_reply(text, received_at)
            
            # Resolve relative days to absolute date
            final_date = parsed.get("date")
            if not final_date and "days" in parsed:
                base_dt = datetime.fromisoformat(received_at)
                final_date = (base_dt + timedelta(days=parsed["days"])).strftime("%Y-%m-%d")

            if final_date:
                event = {
                    "transaction_id": d.get("transaction_id"),
                    "raw_reply": text,
                    "received_at": received_at,
                    "date": final_date,
                    "is_split": parsed.get("is_split_payment", False),
                }
                if self.nc:
                    await self.nc.publish("reply.parsed", json.dumps(event).encode())
                self.log.action("Reply parsed", context=f"date={final_date} txn={d.get('transaction_id')}")
            else:
                self.log.warning("No date extracted from reply", context=text[:50])

        except Exception as e:
            self.log.error(f"Reply handling failed: {e}")

    async def start(self) -> None:
        """Start the parser agent and subscribe to reply.monitored."""
        await super().start()
        
        if not self.nc:
            raise RuntimeError("NATS connection failed")

        sub = await self.nc.subscribe("reply.monitored")
        self.log.info("Listening on reply.monitored")

        async for msg in sub.messages:
            await self.handle_reply_monitor(msg)
