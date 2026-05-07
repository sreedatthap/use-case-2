"""
Main Entry Point - Single Command to Run Entire System
Production-grade, fault-tolerant, always-on multi-agent system.
"""

import asyncio
import signal
import selectors

from core.orchestrator import Orchestrator


def create_loop():
    """Windows-compatible event loop for async database drivers."""
    return asyncio.SelectorEventLoop(selectors.SelectSelector())


async def main():
    """Main entry point."""
    # Signal handling for graceful shutdown
    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except NotImplementedError:
            # signal.add_signal_handler is not implemented on Windows
            pass

    orchestrator = Orchestrator()
    try:
        # Start in a task
        _ = asyncio.create_task(orchestrator.start())
        
        # Wait for stop event or task completion
        await stop_event.wait()
        print("\nShutdown signal received...")
    except Exception as e:
        print(f"Error during execution: {e}")
    finally:
        await orchestrator.stop()


if __name__ == "__main__":
    asyncio.run(main(), loop_factory=create_loop)
