#!/usr/bin/env python3
"""
Script to reset mail send, mail reply, and related dates for transactions on 2026-03-21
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
TARGET_DATE = "2026-03-21"

def main():
    print(f"Resetting mail status for transactions on {TARGET_DATE}...")
    
    try:
        with psycopg.connect(os.getenv("POSTGRES_DSN")) as conn:
            with conn.cursor() as cur:
                # Get all transactions on target date
                cur.execute("""
                    SELECT secondary_transaction_id, escalation_sent_at, reminder_sent_at
                    FROM transactions 
                    WHERE DATE(transaction_date) = %s
                    ORDER BY secondary_transaction_id
                """, (TARGET_DATE,))
                target_txns = cur.fetchall()
                
                print(f"Found {len(target_txns)} transactions on {TARGET_DATE}")
                
                # Reset database fields
                cur.execute("""
                    UPDATE transactions 
                    SET escalation_sent_at = NULL, 
                        reminder_sent_at = NULL
                    WHERE DATE(transaction_date) = %s
                """, (TARGET_DATE,))
                db_updated = cur.rowcount
                print(f"✓ Reset {db_updated} transactions in database")
                
                # Delete payment replies for these transactions
                cur.execute("""
                    DELETE FROM payment_replies 
                    WHERE transaction_id IN (
                        SELECT secondary_transaction_id 
                        FROM transactions 
                        WHERE DATE(transaction_date) = %s
                    )
                """, (TARGET_DATE,))
                replies_deleted = cur.rowcount
                print(f"✓ Deleted {replies_deleted} payment replies")
                
                conn.commit()
        
        # Update system_state.json
        if os.path.exists(STATE_FILE):
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                portalocker.lock(f, portalocker.LOCK_SH)
                state = json.load(f)
                portalocker.unlock(f)
        else:
            print("ERROR: system_state.json not found!")
            return
        
        updated_count = 0
        for txn_id, escalation_sent_at, reminder_sent_at in target_txns:
            if txn_id in state:
                # Reset all mail-related fields
                state[txn_id].update({
                    "mail_status": False,
                    "mail_sent_at": None,
                    "escalation_sent_at": None,
                    "reminder_sent_at": None,
                    "reply_status": False,
                    "reply_content": None,
                    "replied_at": None,
                    "promised_date": None
                })
                updated_count += 1
                print(f"✓ Reset transaction {txn_id} in system_state.json")
            else:
                print(f"⚠ Transaction {txn_id} not found in system_state.json")
        
        if updated_count > 0:
            # Save updated state
            with open(STATE_FILE, "w", encoding="utf-8") as f:
                portalocker.lock(f, portalocker.LOCK_EX)
                json.dump(state, f, indent=2)
                portalocker.unlock(f)
            
            print(f"✅ Successfully reset {updated_count} transactions in system_state.json")
        else:
            print("ℹ️ No transactions found to reset in system_state.json")
        
        print(f"\n🎉 Reset completed for {TARGET_DATE}!")
        print(f"   - Database: {db_updated} transactions reset")
        print(f"   - Payment replies: {replies_deleted} deleted") 
        print(f"   - JSON state: {updated_count} transactions updated")
        
    except Exception as e:
        print(f"ERROR: {e}")
        return

if __name__ == "__main__":
    main()
