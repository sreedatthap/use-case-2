import asyncio
import json
import os
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any, Dict, Optional

import nats
from dotenv import load_dotenv

from agents.logger import AgentLogger

load_dotenv()
IST = timezone(timedelta(hours=5, minutes=30))


class BaseAgent:
    """
    Base class for all agents providing shared functionality for NATS connectivity,
    heartbeats, and state management.
    """

    def __init__(self, name: str, description: str):
        self.name = name
        self.description = description
        self.nc: Optional[nats.NATS] = None
        self.running = False
        self.last_heartbeat: Optional[str] = None
        self.log = AgentLogger(name)
        self.checkpoint_file = f"data/checkpoints/{name}_checkpoint.json"
        
        # Ensure checkpoints directory exists
        Path("data/checkpoints").mkdir(parents=True, exist_ok=True)

    async def connect_nats(self) -> None:
        """Connect to NATS message bus using environment configuration."""
        nats_url = os.getenv("NATS_URL", "nats://localhost:4222")
        try:
            # Increase timeout and add basic reconnect logic for local network latency
            self.nc = await nats.connect(
                nats_url,
                connect_timeout=10,
                max_reconnect_attempts=5,
                reconnect_time_wait=2
            )
            self.log.info(f"Connected to NATS at {nats_url}")
        except Exception as e:
            self.log.error(f"Failed to connect to NATS: {e}")
            raise

    async def _heartbeat_loop(self) -> None:
        """Background loop to publish agent heartbeats to NATS."""
        while self.running:
            try:
                await asyncio.sleep(60)
                self.last_heartbeat = datetime.now(IST).isoformat()
                self.log.info(f"[HB] {self.name.replace('_', ' ').title()} heartbeat")
                
                if self.nc:
                    payload = {
                        "agent": self.name,
                        "timestamp": self.last_heartbeat,
                        "status": "active"
                    }
                    await self.nc.publish(
                        f"agent.heartbeat.{self.name}",
                        json.dumps(payload).encode()
                    )
            except Exception as e:
                self.log.error(f"Heartbeat failure: {e}")

    def save_checkpoint(self, data: Dict[str, Any]) -> None:
        """Persist agent state to a JSON checkpoint file."""
        try:
            with open(self.checkpoint_file, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
        except Exception as e:
            self.log.error(f"Checkpoint save failed: {e}")

    def load_checkpoint(self) -> Dict[str, Any]:
        """Recover agent state from its JSON checkpoint file."""
        try:
            if os.path.exists(self.checkpoint_file):
                with open(self.checkpoint_file, "r", encoding="utf-8") as f:
                    return json.load(f)
        except Exception as e:
            self.log.error(f"Checkpoint load failed: {e}")
        return {}

    async def start(self) -> None:
        """Initialize and start the agent's core loops."""
        self.running = True
        self.log.start(context=self.description)
        await self.connect_nats()
        
        # Start heartbeat in background
        asyncio.create_task(self._heartbeat_loop())

    async def stop(self) -> None:
        """Gracefully stop the agent and close connections."""
        self.running = False
        self.log.info(f"{self.name.replace('_', ' ').title()} agent stopping")
        
        if self.nc:
            await self.nc.close()
            self.nc = None
