import asyncio
import json
import os
from datetime import datetime, timedelta

import pandas as pd
import psycopg

from core.base_agent import IST, BaseAgent

DATASET_PATH = "uploads/Secondary_Sales_UC-2.xlsx"


class IngestionAgent(BaseAgent):
    """Single-source dataset ingestion agent - loads Secondary_Sales_UC-2.xlsx on startup."""

    def __init__(self):
        super().__init__("ingestion", "single-source dataset loader")

    async def load_dataset(self) -> None:
        """Load ALL transactions from Secondary_Sales_UC-2.xlsx and publish to NATS."""
        try:
            # Wait for Excel file to exist
            while not os.path.exists(DATASET_PATH):
                self.log.warning(f"Excel file not found at {DATASET_PATH}, waiting...")
                await asyncio.sleep(10)
            
            self.log.info(f"Loading dataset from {DATASET_PATH}...")
            df = pd.read_excel(DATASET_PATH)
            df = df.rename(columns={
                'transaction_id': 'secondary_transaction_id',
                'sku_category': 'product_category_snapshot',
                'net_amount': 'secondary_net_value',
                'gross_amount': 'secondary_gross_value',
                'tax_amount': 'secondary_tax_amount'
            })

            # Filter for valid transactions
            df = df[df["secondary_transaction_id"].notna()]

            today = datetime.now(IST)
            target_date = (today - timedelta(days=30)).strftime("%Y-%m-%d")
            self.log.info(f"Target date (Today-30): {target_date}")

            self.log.info(f"Dataset loaded: {len(df)} total transactions")

            for _, row in df.iterrows():
                entry = {
                    "distributor_id": str(row["distributor_id"]),
                    "retailer_id": str(row["retailer_id"]),
                    "sku_id": str(row.get("sku_id", "")) if pd.notna(row.get("sku_id")) else None,
                    "sku_name": str(row.get("sku_name", "")),
                    "product_category_snapshot": str(row.get("product_category_snapshot", "")),
                    "total_stocks": int(row.get("total_stocks", 0)) if pd.notna(row.get("total_stocks")) else 0,
                    "unit_stock_cost": float(row.get("unit_stock_cost", 0.0)) if pd.notna(row.get("unit_stock_cost")) else 0.0,
                    "secondary_transaction_id": str(row["secondary_transaction_id"]),
                    "transaction_date": str(row["transaction_date"]),
                    "secondary_net_value": float(row["secondary_net_value"]) if pd.notna(row["secondary_net_value"]) else 0.0,
                    "secondary_gross_value": float(row["secondary_gross_value"]) if pd.notna(row["secondary_gross_value"]) else 0.0,
                    "secondary_tax_amount": float(row["secondary_tax_amount"]) if pd.notna(row["secondary_tax_amount"]) else 0.0,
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
