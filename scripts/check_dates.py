import json
from datetime import datetime, timedelta, timezone

# Load system state
with open('data/system_state.json', 'r') as f:
    data = json.load(f)

# Get target date (Today - 45 days)
IST = timezone(timedelta(hours=5, minutes=30))
today = datetime.now(IST)
target_date = (today - timedelta(days=45)).strftime('%Y-%m-%d')

print(f"Today: {today.strftime('%Y-%m-%d')}")
print(f"Target date (Today-45): {target_date}")

# Check available dates
dates = set()
count_target = 0
for tid, record in data.items():
    transaction_date = record['transaction_date']
    dates.add(transaction_date)
    
    # Check if this transaction matches target date
    # Convert transaction_date to standard format for comparison
    try:
        if '/' in transaction_date:
            # Format: DD/MM/YYYY
            dt = datetime.strptime(transaction_date, '%d/%m/%Y')
        else:
            # Format: YYYY-MM-DD
            dt = datetime.strptime(transaction_date, '%Y-%m-%d')
        
        if dt.strftime('%Y-%m-%d') == target_date:
            count_target += 1
    except Exception:
        pass

print(f"\nAvailable date formats (sample): {sorted(list(dates))[:10]}")
print(f"Total unique dates: {len(dates)}")
print(f"Transactions for target date {target_date}: {count_target}")

if count_target == 0:
    print("\nNo transactions found for target date!")
    print("This explains why the UI is blank.")
    print("The dashboard filters for transactions exactly 45 days ago.")
