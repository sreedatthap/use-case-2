import logging
from datetime import datetime, timedelta, timezone

# IST timezone
IST = timezone(timedelta(hours=5, minutes=30))


class AgentLogger:
    """Standardized logger for all agents with consistent IST timestamps and event types."""

    def __init__(self, agent_name: str):
        self.agent_name = agent_name
        self.logger = logging.getLogger(agent_name)

        # Custom formatter with IST timestamps
        class ISTFormatter(logging.Formatter):
            def format(self, record):
                # Convert to IST
                dt = datetime.fromtimestamp(record.created, tz=timezone.utc).astimezone(IST)
                ist_time = dt.strftime("%Y-%m-%d %H:%M:%S")

                # Format: [IST] [AGENT] [EVENT_TYPE] message
                event_type = getattr(record, "event_type", "INFO").upper()
                context = getattr(record, "context", "")

                if context:
                    return f"{ist_time} [{self.agent_name}] [{event_type}] {record.getMessage()} | {context}"
                return f"{ist_time} [{self.agent_name}] [{event_type}] {record.getMessage()}"

            def __init__(self, agent_name):
                super().__init__()
                self.agent_name = agent_name

        formatter = ISTFormatter(agent_name)

        # Ensure logs directory exists
        import os
        os.makedirs("logs", exist_ok=True)

        # File handler
        file_handler = logging.FileHandler(f"logs/{agent_name}.log")
        file_handler.setFormatter(formatter)

        # Console handler
        console_handler = logging.StreamHandler()
        console_handler.setFormatter(formatter)

        self.logger.addHandler(file_handler)
        self.logger.addHandler(console_handler)
        self.logger.setLevel(logging.INFO)

    def start(self, context: str = ""):
        """Log agent start event."""
        self.logger.info("Agent started", extra={"event_type": "START", "context": context})

    def stop(self, context: str = ""):
        """Log agent stop event."""
        self.logger.info("Agent stopped", extra={"event_type": "STOP", "context": context})

    def action(self, message: str, context: str = ""):
        """Log action event."""
        self.logger.info(message, extra={"event_type": "ACTION", "context": context})

    def error(self, message: str, context: str = "", exc_info: bool = False):
        """Log error event."""
        self.logger.error(
            message, extra={"event_type": "ERROR", "context": context}, exc_info=exc_info
        )

    def warning(self, message: str, context: str = ""):
        """Log warning event."""
        self.logger.warning(message, extra={"event_type": "WARNING", "context": context})

    def info(self, message: str, context: str = ""):
        """Log general info (minimal use)."""
        self.logger.info(message, extra={"event_type": "INFO", "context": context})
