import asyncio
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Optional

import nats
from dotenv import load_dotenv

from agents.email_dispatch_agent import EmailDispatchAgent
from agents.escalation_agent import EscalationAgent
from agents.ingestion_agent import IngestionAgent
from agents.reply_monitor_agent import ReplyMonitorAgent
from agents.reply_parser_agent import ReplyParserAgent
from agents.state_write_agent import StateWriteAgent
from agents.timer_agent import TimerAgent

load_dotenv()
IST = timezone(timedelta(hours=5, minutes=30))
SYSTEM_STATE_PATH = "data/system_state.json"
MAX_AGENT_RESTARTS = 3
HEARTBEAT_TIMEOUT = 120  # seconds


class Orchestrator:
    """
    Central Orchestrator for the Multi-Agent System.
    Manages lifecycle, health monitoring, and auto-recovery of all platform components.
    """

    def __init__(self):
        self.nc: Optional[nats.NATS] = None
        self.agents: Dict[str, Any] = {}
        self.running = False
        self.health_registry: Dict[str, Dict[str, Any]] = {}
        self.restart_counts: Dict[str, int] = {}
        self.dashboard_process: Optional[subprocess.Popen] = None

    async def _initialize_infrastructure(self) -> None:
        """Connect to NATS and verify critical local assets."""
        self.nc = await nats.connect(os.getenv("NATS_URL", "nats://localhost:4222"))
        
        if not os.path.exists(SYSTEM_STATE_PATH):
            raise FileNotFoundError(f"Missing critical system state: {SYSTEM_STATE_PATH}")
            
        Path("logs").mkdir(exist_ok=True)
        Path("data/checkpoints").mkdir(parents=True, exist_ok=True)

    async def register_agent(self, name: str, agent_instance: Any) -> None:
        """Add an agent to the management pool."""
        self.agents[name] = agent_instance
        self.health_registry[name] = {
            "status": "stopped",
            "last_heartbeat": None,
        }
        self.restart_counts[name] = 0

    async def _start_agent_with_recovery(self, name: str) -> None:
        """Launch an agent and monitor for crashes/restarts."""
        agent = self.agents[name]
        
        while self.running and self.restart_counts[name] < MAX_AGENT_RESTARTS:
            try:
                self.health_registry[name]["status"] = "starting"
                await agent.start()
                self.health_registry[name]["status"] = "running"
                break
            except Exception as e:
                self.restart_counts[name] += 1
                print(f"[ERROR] {name} agent failed (Attempt {self.restart_counts[name]}/{MAX_AGENT_RESTARTS}): {e}")
                
                if self.restart_counts[name] >= MAX_AGENT_RESTARTS:
                    self.health_registry[name]["status"] = "failed"
                    break
                await asyncio.sleep(2)

    async def _monitor_heartbeats(self) -> None:
        """Subscribe to agent heartbeats and update health registry."""
        if not self.nc:
            return

        async def _hb_handler(msg: Any):
            try:
                data = json.loads(msg.data)
                name = data.get("agent")
                if name in self.health_registry:
                    self.health_registry[name]["last_heartbeat"] = data.get("timestamp")
                    self.health_registry[name]["status"] = "active"
            except Exception:
                pass

        for name in self.agents:
            await self.nc.subscribe(f"agent.heartbeat.{name}", cb=_hb_handler)

    async def _health_check_loop(self) -> None:
        """Periodic watchdog to restart silent or failed agents."""
        while self.running:
            await asyncio.sleep(60)
            now = datetime.now(IST)
            
            for name, health in self.health_registry.items():
                last_hb_str = health.get("last_heartbeat")
                if not last_hb_str:
                    continue

                try:
                    last_hb = datetime.fromisoformat(last_hb_str)
                    if (now - last_hb).total_seconds() > HEARTBEAT_TIMEOUT:
                        print(f"[WATCHDOG] Agent {name} is SILENT. Attempting restart...")
                        asyncio.create_task(self._start_agent_with_recovery(name))
                except Exception:
                    pass

    async def start_dashboard(self) -> None:
        """Launch the Streamlit UI as a managed subprocess."""
        try:
            cmd = [
                sys.executable, "-m", "streamlit", "run", "dashboard.py",
                "--server.port", "8501", "--server.address", "0.0.0.0"
            ]
            self.dashboard_process = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            print(f"[OK] Dashboard started (PID: {self.dashboard_process.pid})")
        except Exception as e:
            print(f"[ERROR] Failed to launch dashboard: {e}")

    async def start(self) -> None:
        """Main entry point: Orchestrate full system boot."""
        self.running = True
        print("Initializing Orchestrator...")
        await self._initialize_infrastructure()

        # Register Agents
        await self.register_agent("ingestion", IngestionAgent())
        await self.register_agent("state_write", StateWriteAgent())
        await self.register_agent("email_dispatch", EmailDispatchAgent())
        await self.register_agent("reply_monitor", ReplyMonitorAgent())
        await self.register_agent("reply_parser", ReplyParserAgent())
        await self.register_agent("escalation", EscalationAgent())
        await self.register_agent("timer", TimerAgent())

        # Start components
        await self._monitor_heartbeats()
        await self.start_dashboard()
        
        tasks = [asyncio.create_task(self._start_agent_with_recovery(name)) for name in self.agents]
        tasks.append(asyncio.create_task(self._health_check_loop()))
        
        print(f"[SYSTEM ACTIVE] {len(self.agents)} agents registered.")
        await asyncio.gather(*tasks, return_exceptions=True)

    async def stop(self) -> None:
        """Gracefully shut down all agents and the dashboard."""
        self.running = False
        print("Shutting down Orchestrator...")

        if self.dashboard_process:
            self.dashboard_process.terminate()
            print("Dashboard stopped.")

        for name, agent in self.agents.items():
            try:
                await agent.stop()
                print(f"Agent {name} stopped.")
            except Exception:
                pass

        if self.nc:
            await self.nc.close()
