from agents.reply_monitor_agent import clean_body


def test_clean_body():
    assert clean_body("test\n> wrote:") == "test"
    assert clean_body(None) == ""
