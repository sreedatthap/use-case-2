import asyncio
import json
import os
from datetime import datetime, timedelta

import pandas as pd
import psycopg

from core.base_agent import IST, BaseAgent

DATASET_PATH = "uploads/Secondary_Sales_UC2.xlsx"


class IngestionAgent(BaseAgent):
    """Single-source dataset ingestion agent - loads Secondary_Sales_UC2.xlsx on startup."""

    def __init__(self):
        super().__init__("ingestion", "single-source dataset loader")

    async def load_dataset(self) -> None:
        """Load ALL transactions from Secondary_Sales_UC2.xlsx and publish to NATS."""
        try:
            # Wait for Excel file to exist
            while not os.path.exists(DATASET_PATH):
                self.log.warning(f"Excel file not found at {DATASET_PATH}, waiting...")
                await asyncio.sleep(10)
            
            self.log.info(f"Loading dataset from {DATASET_PATH}...")
            df = pd.read_excel(DATASET_PATH)

            # Filter for valid transactions
            df = df[df["secondary_transaction_id"].notna()]

            # Calculate target date: Today - 45 days for reference
            today = datetime.now(IST)
            target_date = (today - timedelta(days=45)).strftime("%Y-%m-%d")
            self.log.info(f"Target date (Today-45): {target_date}")

            self.log.info(f"Dataset loaded: {len(df)} total transactions")

            for _, row in df.iterrows():
                entry = {
                    "distributor_id": row["distributor_id"],
                    "retailer_id": row["retailer_id"],
                    "sku_name": row["sku_name"],
                    "product_category_snapshot": row["product_category_snapshot"],
                    "secondary_transaction_id": str(row["secondary_transaction_id"]),
                    "transaction_date": str(row["transaction_date"]),
                    "secondary_net_value": float(row["secondary_net_value"]),
                    "secondary_gross_value": float(row["secondary_gross_value"]),
                    "secondary_tax_amount": float(row["secondary_tax_amount"]),
                    "target_date": target_date,
                }
                if self.nc:
                    await self.nc.publish("transaction.ingested", json.dumps(entry).encode())

            self.log.info(f"[OK] Published {len(df)} transactions to NATS")

            # Save checkpoint
            self.save_checkpoint({
                "loaded_at": datetime.now(IST).isoformat(),
                "count": len(df),
                "target_date": target_date
            })

        except Exception as e:
            self.log.error(f"Dataset load failed: {e}")
            raise

    async def initialize_database(self) -> None:
        """Initialize PostgreSQL database with dataset schema."""
        try:
            dsn = os.getenv("POSTGRES_DSN")
            if not dsn:
                raise ValueError("POSTGRES_DSN not configured")

            async with await psycopg.AsyncConnection.connect(dsn) as conn:
                async with conn.cursor() as cur:
                    # Create tables if not exist
                    await cur.execute("""
                        CREATE TABLE IF NOT EXISTS transactions (
                            secondary_transaction_id VARCHAR PRIMARY KEY,
                            distributor_id VARCHAR,
                            retailer_id VARCHAR,
                            sku_name VARCHAR,
                            product_category_snapshot VARCHAR,
                            transaction_date DATE,
                            secondary_gross_value DECIMAL,
                            secondary_net_value DECIMAL,
                            secondary_tax_amount DECIMAL,
                            reminder_sent_at TIMESTAMP,
                            escalation_sent_at TIMESTAMP,
                            reminder_count INTEGER DEFAULT 0
                        )
                    """)

                    await cur.execute("""
                        CREATE TABLE IF NOT EXISTS payment_replies (
                            id SERIAL PRIMARY KEY,
                            transaction_id VARCHAR,
                            retailer_id VARCHAR,
                            distributor_id VARCHAR,
                            reply_received_at TIMESTAMP,
                            promised_payment_date DATE,
                            raw_reply TEXT,
                            created_at TIMESTAMP DEFAULT NOW()
                        )
                    """)

                    await conn.commit()
                    self.log.info("[OK] Database initialized")
        except Exception as e:
            self.log.error(f"Database initialization failed: {e}")
            raise

    async def start(self) -> None:
        """Start the ingestion agent."""
        await super().start()

        try:
            # Initialize database
            await self.initialize_database()

            # Load and publish dataset
            await self.load_dataset()

            self.log.info("[OK] Ingestion Agent active - dataset loaded")

            # Keep alive
            while self.running:
                await asyncio.sleep(1)

        except Exception as e:
            self.log.error("Ingestion Agent execution failed", context=str(e))
            raise
