import pandas as pd
import json
from pathlib import Path

DATASET_PATH = "uploads/Secondary_Sales_UC-2.xlsx"
STATE_FILE = "data/system_state.json"

def build_system_state():
    """Build system_state.json from Secondary_Sales_UC-2.xlsx dataset."""
    print(f"Loading dataset from {DATASET_PATH}...")
    df = pd.read_excel(DATASET_PATH)
    df = df.rename(columns={
        'transaction_id': 'secondary_transaction_id',
        'sku_category': 'product_category_snapshot',
        'net_amount': 'secondary_net_value',
        'gross_amount': 'secondary_gross_value',
        'tax_amount': 'secondary_tax_amount'
    })
    
    print(f"Dataset loaded: {len(df)} transactions, {len(df.columns)} columns")
    print(f"Columns: {df.columns.tolist()}")
    
    state = {}
    for _, row in df.iterrows():
        tid = str(row['secondary_transaction_id'])
        state[tid] = {
            'distributor_id': str(row['distributor_id']),
            'retailer_id': str(row['retailer_id']),
            'sku_id': str(row['sku_id']) if pd.notna(row['sku_id']) else None,
            'sku_name': str(row['sku_name']),
            'product_category_snapshot': str(row['product_category_snapshot']),
            'total_stocks': int(row['total_stocks']) if pd.notna(row['total_stocks']) else 0,
            'unit_stock_cost': float(row['unit_stock_cost']) if pd.notna(row['unit_stock_cost']) else 0.0,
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
    
    print(f"OK Built system_state.json with {len(state)} transactions")
    return state

if __name__ == "__main__":
    build_system_state()
