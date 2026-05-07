import pandas as pd
import json
from pathlib import Path

DATASET_PATH = "uploads/Secondary_Sales_UC2.xlsx"
STATE_FILE = "data/system_state.json"

def build_system_state():
    """Build system_state.json from Secondary_Sales_UC2.xlsx dataset."""
    print(f"Loading dataset from {DATASET_PATH}...")
    df = pd.read_excel(DATASET_PATH)
    
    print(f"Dataset loaded: {len(df)} transactions, {len(df.columns)} columns")
    print(f"Columns: {df.columns.tolist()}")
    
    state = {}
    for _, row in df.iterrows():
        tid = str(row['secondary_transaction_id'])
        state[tid] = {
            'distributor_id': row['distributor_id'],
            'retailer_id': row['retailer_id'],
            'sku_name': row['sku_name'],
            'product_category_snapshot': row['product_category_snapshot'],
            'transaction_date': str(row['transaction_date']),
            'net_value': float(row['secondary_net_value']),
            'gross_value': float(row['secondary_gross_value']),
            'tax_amount': float(row['secondary_tax_amount']),
            'reply_status': False,
            'mail_status': False
        }
    
    # Write to system_state.json
    Path(STATE_FILE).parent.mkdir(exist_ok=True)
    with open(STATE_FILE, 'w', encoding='utf-8') as f:
        json.dump(state, f, indent=2)
    
    print(f"✓ Built system_state.json with {len(state)} transactions")
    return state

if __name__ == "__main__":
    build_system_state()
