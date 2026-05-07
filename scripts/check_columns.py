import json

# Load system state
with open('data/system_state.json', 'r') as f:
    data = json.load(f)

# Get a sample record to see available columns
sample_record = next(iter(data.values()))
print("Available columns in system_state.json:")
for col in sample_record.keys():
    print(f"  - {col}")

print(f"\nTotal records: {len(data)}")
