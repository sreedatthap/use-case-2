import re
import email.header
from datetime import datetime, timezone, timedelta
from typing import Optional

# IST Timezone
IST = timezone(timedelta(hours=5, minutes=30))


def format_dt(iso_str: Optional[str]) -> str:
    """Format ISO datetime string to human-readable IST format."""
    if not iso_str:
        return "-"
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        return dt.astimezone(IST).strftime("%Y-%m-%d %H:%M:%S")
    except (ValueError, TypeError):
        return "-"


def format_date_only(date_str: Optional[str]) -> str:
    """Format YYYY-MM-DD to DD/MM/YYYY."""
    if not date_str:
        return "-"
    try:
        dt = datetime.strptime(date_str, "%Y-%m-%d")
        return dt.strftime("%d/%m/%Y")
    except (ValueError, TypeError):
        return str(date_str)


def decode_subject(subject_raw: str) -> str:
    """Decode RFC 2047 encoded email subjects."""
    if not subject_raw:
        return ""
    try:
        decoded_parts = email.header.decode_header(subject_raw)
        subject = ""
        for part, encoding in decoded_parts:
            if isinstance(part, bytes):
                subject += part.decode(encoding or "utf-8", errors="replace")
            else:
                subject += part or ""
        return subject
    except Exception:
        return str(subject_raw)


def clean_body_text(body: str) -> str:
    """
    Strip quoted text and attribution blocks from email body.
    Keeps only the original reply content.
    """
    attribution_patterns = [
        re.compile(r"^On\s+.*wrote:\s*$", re.IGNORECASE),
        re.compile(r"^-+Original Message-+$", re.IGNORECASE),
        re.compile(r"^From:\s+.*", re.IGNORECASE),
        re.compile(r"^Sent:\s+.*", re.IGNORECASE),
        re.compile(r"^To:\s+.*", re.IGNORECASE),
        re.compile(r"^Subject:\s+.*", re.IGNORECASE),
    ]
    
    lines = body.splitlines()
    clean_lines = []

    for i, line in enumerate(lines):
        stripped = line.strip()
        if not stripped:
            continue

        is_attribution = any(p.match(stripped) for p in attribution_patterns)
        if not is_attribution and stripped.startswith("On "):
            # Check if "wrote:" appears in next few lines
            for j in range(i, min(i + 5, len(lines))):
                if "wrote:" in lines[j].lower():
                    is_attribution = True
                    break

        if is_attribution:
            break

        content = stripped.lstrip(">").strip()
        
        # Aggressive garbage filtering for mock artifacts, bounced emails, and HTML noise
        if not content:
            continue
            
        lower_content = content.lower()
        if any(garbage in lower_content for garbage in [
            "@contextscope", "xmlns", "doctype html", "urn:schemas", 
            "auto-reply", "undeliverable", "postmaster"
        ]):
            continue
            
        clean_lines.append(content)

    return " ".join(clean_lines)[:500]


def extract_txn_id(subject: str) -> Optional[str]:
    """Extract transaction ID from subject line brackets, e.g. '[1234]'."""
    match = re.search(r"\[(\d{5,10})\]", subject)
    if match:
        return match.group(1).strip()
    return None
