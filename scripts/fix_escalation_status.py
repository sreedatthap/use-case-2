#!/usr/bin/env python3
"""
Script to retroactively update escalation status in system_state.json
for transactions that were escalated but not reflected in the UI.
"""

import json
import os
import portalocker
import psycopg
from datetime import timezone, timedelta
from dotenv import load_dotenv

load_dotenv()

IST = timezone(timedelta(hours=5, minutes=30))
STATE_FILE = "data/system_state.json"

def main():
    print("Starting escalation status fix...")
    
    # Connect to database to get escalated transactions
    try:
        with psycopg.connect(os.getenv("POSTGRES_DSN")) as conn:
            with conn.cursor() as cur:
                # Get all transactions that have escalation_sent_at but not in system_state.json
                cur.execute("""
                    SELECT secondary_transaction_id, escalation_sent_at 
                    FROM transactions 
                    WHERE escalation_sent_at IS NOT NULL
                    ORDER BY escalation_sent_at
                """)
                escalated_txns = cur.fetchall()
                
                print(f"Found {len(escalated_txns)} escalated transactions in database")
                
                # Load current system state
                if os.path.exists(STATE_FILE):
                    with open(STATE_FILE, "r", encoding="utf-8") as f:
                        portalocker.lock(f, portalocker.LOCK_SH)
                        state = json.load(f)
                        portalocker.unlock(f)
                else:
                    print("ERROR: system_state.json not found!")
                    return
                
                updated_count = 0
                for txn_id, escalation_sent_at in escalated_txns:
                    if txn_id in state:
                        # Check if escalation_sent_at is already in the state
                        if not state[txn_id].get("escalation_sent_at"):
                            state[txn_id]["escalation_sent_at"] = escalation_sent_at.isoformat()
                            updated_count += 1
                            print(f"✓ Updated transaction {txn_id} with escalation_sent_at: {escalation_sent_at}")
                    else:
                        print(f"⚠ Transaction {txn_id} not found in system_state.json")
                
                if updated_count > 0:
                    # Save updated state
                    with open(STATE_FILE, "w", encoding="utf-8") as f:
                        portalocker.lock(f, portalocker.LOCK_EX)
                        json.dump(state, f, indent=2)
                        portalocker.unlock(f)
                    
                    print(f"✅ Successfully updated {updated_count} transactions in system_state.json")
                else:
                    print("ℹ️ All escalated transactions already have escalation_sent_at in system_state.json")
                
    except Exception as e:
        print(f"ERROR: {e}")
        return

if __name__ == "__main__":
    main()
