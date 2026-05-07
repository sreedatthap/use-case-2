# Payment Reminder System

A comprehensive automated payment reminder system built with Python, NATS messaging, and PostgreSQL. This system monitors transactions, sends automated reminder emails to retailers, processes replies, and manages escalations for overdue payments.

## Quick Start

### Manual Start
```powershell
# 1. Start Docker infrastructure
cd docker
docker-compose up -d
cd ..

# 2. Setup Python environment
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt

# 3. Start all agents + dashboard
python main.py
```

**Access Points:**
- Dashboard: http://localhost:8501
- Email Testing: http://localhost:8025 (Mailpit)
- NATS Monitoring: http://localhost:8222

---

## Prerequisites

- **Python 3.10+** - Core runtime environment
- **Docker Desktop** - Infrastructure services
- **Git** - Version control (optional)

---

## System Architecture

```
┌─────────────┐     ┌─────────────┐     ┌─────────────────┐
│  Dashboard  │────▶│    NATS     │◀────│   Agents       │
│  (Streamlit)│     │  (Messaging)│     │                 │
└─────────────┘     └──────┬──────┘     │ • State Write   │
                           │            │ • Email         │
                           ▼            │ • Reply Mon     │
                    ┌─────────────┐     │ • Reply Parser  │
                    │  PostgreSQL │     │ • Timer         │ 
                    │   (Data)    │     │ • Warning       │
                    └─────────────┘     │ • Escalation    │
                           ▲            │ • Ingestion     │
                           │            └─────────────────┘
                    ┌─────────────┐
                    │  JSON State │
                    │ system_state│
                    └─────────────┘
```

---

## Detailed Setup Guide

### Step 1: Docker Infrastructure

Start the required services:
```powershell
cd docker
docker-compose up -d
```

**Services Started:**
| Service | Ports | Purpose |
|---------|-------|---------|
| PostgreSQL | 5432 | Database for transactions |
| NATS | 4222, 8222 | Message broker (monitoring at http://localhost:8222) |
| Duckling | 8000 | Date/time parsing AI |
| Mailpit | 1025, 8025 | SMTP/IMAP testing (UI at http://localhost:8025) |

**Verify Services:**
```powershell
docker-compose ps
docker-compose logs -f nats
```

### Step 2: Python Environment

```powershell
# Create virtual environment
python -m venv venv

# Activate (Windows PowerShell)
.\venv\Scripts\Activate.ps1

# Install dependencies
pip install -r requirements.txt
```

**Key Packages:**
- `streamlit` - Dashboard UI
- `nats-py` - Messaging
- `psycopg[binary]` - PostgreSQL async driver
- `pandas`, `duckdb` - Data processing
- `portalocker` - File locking (Windows compatibility)

### Step 3: Environment Configuration

Create `.env` file in project root:
```env
# Database
POSTGRES_DSN=postgresql://postgres:postgres@localhost:5432/payment_agents

# NATS Messaging
NATS_URL=nats://localhost:4222

# Duckling AI Parser
DUCKLING_URL=http://localhost:8000

# Email (SMTP via Mailpit)
SMTP_HOST=localhost
SMTP_PORT=1025
FROM_EMAIL=noreply@example.com

# IMAP (Mailpit)
IMAP_HOST=localhost
IMAP_PORT=1143
IMAP_USER=admin
IMAP_PASS=admin

# Retailer Email Mapping
RETAILER_EMAIL_MAP={"R001": "retailer1@example.com", "R002": "retailer2@example.com"}
DEFAULT_RECIPIENT=noreply1@example.com

# Timing Configuration
ESCALATION_MINUTES=5
WARNING_MINUTES=1
```

### Step 4: Start Agents

Each agent runs independently. Use the master launcher or start individually:

**Master Launcher (Recommended):**
```powershell
python run_all_agents.py
```

**Individual Agents:**
```powershell
# Terminal 1: State Write Agent
python agents/state_write_agent.py

# Terminal 2: Email Dispatch Agent  
python agents/email_dispatch_agent.py

# Terminal 3: Reply Monitor Agent
python agents/reply_monitor_agent.py

# Terminal 4: Reply Parser Agent
python agents/reply_parser_agent.py

# Terminal 5: Timer Agent (Optional)
python agents/timer_agent.py

# Terminal 6: Warning Agent (Optional)
python agents/warning_agent.py

# Terminal 7: Ingestion Agent (Optional)
python agents/ingestion_agent.py

# Terminal 8: Escalation Agent (Optional)
python agents/escalation_agent.py
```

### Step 5: Start Dashboard

```powershell
# In new terminal
.\venv\Scripts\Activate.ps1
streamlit run dashboard.py
```

**Access:** http://localhost:8501

---

## Core Features

### Automated Email Reminders
- Sends reminder emails 45 days after transaction dates
- Supports grouped transactions (multiple reminders in one email)
- Template-based HTML emails with retailer details

### Reply Processing
- Monitors IMAP inbox for retailer replies
- AI-powered date extraction using Duckling
- Handles complex payment承诺 patterns:
  - "Will pay in 10 days"
  - "Payment on 25th April"
  - "Half in 5 days, remaining in 15 days"
  - "By month end"
  - "Before 5th of next month"

### Escalation System
- **5-minute escalation**: Follow-up email if no reply
- **1-minute warning**: Final warning after escalation
- Supports grouped transaction escalations

### Real-time Dashboard
- Filter by Distributor → Retailer → Transaction Date
- View pending transactions and send manual reminders
- Monitor incoming replies with IST timestamps
- Real-time status updates

---

## Testing the System

### 1. Upload Test Data
Place Excel file in `uploads/` folder with columns:
- `distributor_id`
- `retailer_id` 
- `sku_name`
- `product_category_snapshot`
- `secondary_transaction_id`
- `transaction_date`
- `secondary_gross_value`
- `secondary_tax_amount`
- `secondary_net_value`

### 2. Send Test Email
1. Open dashboard: http://localhost:8501
2. Select Distributor and Retailer
3. Select Transaction Date
4. Check transactions and click "APPROVE & SEND SELECTED"
5. Verify email at: http://localhost:8025

### 3. Simulate Reply
1. In Mailpit, click "Compose"
2. Send reply with transaction ID in subject
3. Include payment承诺 text like "Will pay on 20th April"
4. Check dashboard "Incoming Feed" for parsed reply

---

## Project Structure

```
payment-reminder-system/
├── agents/                 # Background agent scripts
│   ├── state_write_agent.py      # Database & JSON state updates
│   ├── email_dispatch_agent.py   # Sends reminder emails
│   ├── reply_monitor_agent.py    # IMAP monitoring
│   ├── reply_parser_agent.py     # AI-powered reply parsing
│   ├── timer_agent.py           # Scheduled reminders
│   ├── warning_agent.py         # Warning emails
│   ├── escalation_agent.py      # Escalation handling
│   ├── ingestion_agent.py       # File watching
│   └── sheet_builder_agent.py   # Excel generation
├── data/                   # System state
│   └── system_state.json
├── docker/                 # Infrastructure
│   ├── docker-compose.yml
│   └── postgres-init.sql
├── logs/                   # Agent logs
├── outputs/                # Generated Excel files
├── templates/              # Email templates
│   ├── reminder_email.html
│   ├── escalation_email.html
│   └── warning_email.html
├── uploads/                # Incoming Excel files
├── dashboard.py            # Streamlit UI
├── run_all_agents.py       # Master launcher
├── start_system.bat        # Windows quick start
├── requirements.txt        # Python dependencies
└── .env                    # Environment variables
```

---

## Configuration Options

### Timing Settings
- `ESCALATION_MINUTES`: Time before escalation (default: 5)
- `WARNING_MINUTES`: Time after escalation for warning (default: 1)

### Email Templates
Customize templates in `templates/` folder:
- `reminder_email.html` - Initial reminder
- `escalation_email.html` - Escalation notice  
- `warning_email.html` - Final warning

### Database Schema
The system automatically creates tables:
- `transactions` - Payment transaction records
- `payment_replies` - Retailer response data

---

## Troubleshooting

### Common Issues

**Port Already in Use**
```powershell
netstat -ano | findstr :8501
taskkill /PID <PID> /F
```

**Database Connection Failed**
- Verify PostgreSQL: `docker-compose ps`
- Check logs: `docker-compose logs postgres`
- Verify `.env` credentials

**NATS Connection Failed**
- Check NATS monitoring: http://localhost:8222
- Verify container: `docker-compose ps`

**File Locking Errors (Windows)**
- Ensure `portalocker` is installed
- State write agent has retry logic built-in

**Agent Crashes**
- Check logs in `logs/` folder
- Restart specific agent individually

### Service URLs
- **Dashboard**: http://localhost:8501
- **Mailpit (Email UI)**: http://localhost:8025
- **NATS Monitoring**: http://localhost:8222
- **Duckling Parser**: http://localhost:8000

---

## Stopping the System

### Quick Stop
```powershell
# Stop all Python processes
Get-Process python | Stop-Process -Force

# Stop Docker services
cd docker
docker-compose down
```

### Graceful Stop
1. Press `Ctrl+C` in each agent terminal
2. Stop dashboard: `Ctrl+C` in Streamlit terminal
3. Stop Docker: `docker-compose down`

### Full Reset (Clears Data)
```powershell
cd docker
docker-compose down -v
```

---

## Agent Communication Flow

```
Timer Agent ──► reminder.due ──► Email Dispatch ──► reminder.sent ──► State Write
     │                                                           │
     ▼                                                           ▼
Escalation ◄─── no reply ◄─── Reply Monitor ◄─── reply.received ◄─── Retailer Reply
     │                                                           │
     ▼                                                           ▼
Warning ◄─── escalation ◄─── Reply Parser ◄─── reply.parsed ◄─── State Write
```

**Message Channels:**
- `reminder.due` - Trigger email sending
- `reminder.sent` - Email sent notification
- `reply.received` - New email reply detected
- `reply.parsed` - Reply processed with extracted data

---

## Advanced Features

### Grouped Transactions
- Combines multiple transactions for same retailer
- Single email with all pending items
- Unified reply processing

### AI-Powered Date Parsing
- Duckling integration for natural language processing
- Handles complex date expressions
- Multi-language support (configured for English)

### Real-time State Management
- JSON state file for dashboard visibility
- PostgreSQL for persistent storage
- File locking for concurrent access

### Automated Escalation
- Configurable timing thresholds
- Template-based escalation emails
- Warning system for final notices

---

## Contributing

1. Fork the repository
2. Create feature branch: `git checkout -b feature-name`
3. Commit changes: `git commit -m 'Add feature'`
4. Push to branch: `git push origin feature-name`
5. Submit pull request

---

## License

This project is licensed under the Apache License 2.0 - see the LICENSE file for details.

---

## Support

For issues or questions:
1. Check agent logs in `logs/` folder
2. Verify all Docker services are healthy
3. Check environment configuration
4. Review troubleshooting section above

**System Requirements:**
- Windows 10/11 or Linux/macOS
- 8GB+ RAM recommended
- 2GB+ disk space for Docker containers

---

*Built with ❤️ using Python, NATS, PostgreSQL, and Streamlit*
