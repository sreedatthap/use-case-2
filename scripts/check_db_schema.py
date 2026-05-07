#!/usr/bin/env python3
"""
Script to check database schema for transactions table
"""

import os
import psycopg
from dotenv import load_dotenv

load_dotenv()

def main():
    print("Checking database schema...")
    
    try:
        with psycopg.connect(os.getenv("POSTGRES_DSN")) as conn:
            with conn.cursor() as cur:
                # Get table schema
                cur.execute("""
                    SELECT column_name, data_type, is_nullable
                    FROM information_schema.columns 
                    WHERE table_name = 'transactions'
                    ORDER BY ordinal_position
                """)
                columns = cur.fetchall()
                
                print("Transactions table columns:")
                for col in columns:
                    print(f"  - {col[0]} ({col[1]}) {'NULL' if col[2] == 'YES' else 'NOT NULL'}")
                
                # Get some sample data
                cur.execute("""
                    SELECT secondary_transaction_id, transaction_date
                    FROM transactions 
                    WHERE DATE(transaction_date) = '2026-03-21'
                    LIMIT 5
                """)
                samples = cur.fetchall()
                print("\nSample transactions for 2026-03-21:")
                for sample in samples:
                    print(f"  - {sample[0]}: {sample[1]}")
        
    except Exception as e:
        print(f"ERROR: {e}")

if __name__ == "__main__":
    main()
