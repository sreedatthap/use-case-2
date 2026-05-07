"""
Migration script to add escalation_sent_at column to transactions table.
Run this if the database was created before this column was added.
"""
import os
import psycopg
from dotenv import load_dotenv

load_dotenv()

def migrate():
    """Add escalation_sent_at column if it doesn't exist."""
    dsn = os.getenv("POSTGRES_DSN")
    
    try:
        with psycopg.connect(dsn) as conn:
            with conn.cursor() as cur:
                # Check if column exists
                cur.execute("""
                    SELECT column_name 
                    FROM information_schema.columns 
                    WHERE table_name = 'transactions' 
                    AND column_name = 'escalation_sent_at'
                """)
                
                if cur.fetchone():
                    print("✓ Column escalation_sent_at already exists")
                    return
                
                # Add the column
                print("Adding escalation_sent_at column...")
                cur.execute("""
                    ALTER TABLE transactions 
                    ADD COLUMN IF NOT EXISTS escalation_sent_at TIMESTAMPTZ
                """)
                conn.commit()
                print("✓ Column escalation_sent_at added successfully")
                
    except Exception as e:
        print(f"✗ Migration failed: {e}")
        raise

if __name__ == "__main__":
    migrate()
