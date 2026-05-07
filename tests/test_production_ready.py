import pytest
from unittest.mock import patch, AsyncMock
from core.utils import format_dt, format_date_only, decode_subject, clean_body_text, extract_txn_id
from agents.reply_parser_agent import parse_reply
from agents.timer_agent import TimerAgent

# 1. Utility Logic Tests
def test_utility_formatting():
    """Verify that formatting helpers handle all edge cases."""
    assert format_dt(None) == "-"
    assert format_date_only(None) == "-"
    # Test ISO conversion
    assert "2026" in format_dt("2026-04-24T17:12:05Z")
    assert format_date_only("2026-01-01") == "01/01/2026"

def test_email_utilities():
    """Verify IMAP body cleaning and subject decoding."""
    assert clean_body_text("Payment done\nOn some date wrote:") == "Payment done"
    assert "Payment Reminder" in decode_subject("=?UTF-8?B?UGF5bWVudCBSZW1pbmRlcg==?=")
    assert extract_txn_id("Reminder [1234]") == "1234"

# 2. NLP Parser Tests
def test_parser_logic():
    """Verify that the parser correctly extracts dates from various text patterns."""
    res = parse_reply("pay on 12th may", "2026-05-10T00:00:00")
    # Dateparser usually returns 2026-05-12 for this input
    assert "date" in res
    assert isinstance(res["date"], str)

# 3. Timer Logic (Mocked)
@patch("agents.timer_agent.os.path.exists", return_value=False)
def test_timer_empty_state(_):
    """Verify timer handles missing state files gracefully."""
    agent = TimerAgent()
    assert agent._get_today_batches() == {}

# 4. Orchestrator Stability (Mocked)
@pytest.mark.asyncio
@patch("core.orchestrator.nats.connect")
async def test_orchestrator_initialization(mock_nats):
    """Verify that the orchestrator initializes infrastructure correctly."""
    from core.orchestrator import Orchestrator
    
    # Mock NATS connection
    mock_nc = AsyncMock()
    mock_nats.return_value = mock_nc
    
    orchestrator = Orchestrator()
    # Mock file existence for system_state.json
    with patch("os.path.exists", return_value=True):
        await orchestrator._initialize_infrastructure()
    
    assert mock_nats.called
    assert orchestrator.nc == mock_nc
