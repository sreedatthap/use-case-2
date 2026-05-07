#!/usr/bin/env python3
"""
Performance testing script to validate 60-second dispatch requirement
"""

import asyncio
import json
import time
import os
from datetime import datetime, timezone, timedelta
from dotenv import load_dotenv

import nats

load_dotenv()

IST = timezone(timedelta(hours=5, minutes=30))
NATS_URL = os.getenv("NATS_URL", "nats://localhost:4222")
STATE_FILE = "data/system_state.json"


async def load_test_data():
    """Load test transaction data."""
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            state = json.load(f)
        
        # Filter for today's transactions
        today = datetime.now(IST)
        target_date = (today - timedelta(days=45)).strftime("%Y-%m-%d")
        target_date_alt = (today - timedelta(days=45)).strftime("%d/%m/%Y")
        
        test_transactions = []
        for txn_id, data in state.items():
            if data.get("transaction_date") in [target_date, target_date_alt]:
                if not data.get("mail_status", False):  # Only test unsent emails
                    test_transactions.append({
                        "txn_id": txn_id,
                        "retailer_id": data.get("retailer_id"),
                        "distributor_id": data.get("distributor_id"),
                        "sku_name": data.get("sku_name"),
                        "net_value": data.get("net_value", 0)
                    })
        
        return test_transactions
    except Exception as e:
        print(f"Error loading test data: {e}")
        return []


async def test_bulk_dispatch_performance(transaction_count=50):
    """Test bulk dispatch performance with varying loads."""
    print(f"🚀 Starting performance test with {transaction_count} transactions...")
    
    # Load test data
    test_data = await load_test_data()
    if len(test_data) < transaction_count:
        print(f"⚠️ Only {len(test_data)} transactions available, using all of them")
        transaction_count = len(test_data)
    
    test_data = test_data[:transaction_count]
    
    # Group by distributor
    distributors = {}
    for tx in test_data:
        dist_id = tx["distributor_id"]
        if dist_id not in distributors:
            distributors[dist_id] = []
        distributors[dist_id].append(tx)
    
    print(f"📊 Found {len(distributors)} distributors with transactions")
    
    # Test performance
    start_time = time.time()
    
    try:
        nc = await nats.connect(NATS_URL)
        publish_tasks = []
        
        for dist_id, transactions in distributors.items():
            # Group transactions by retailer (simplified grouping)
            retailer_groups = {}
            for tx in transactions:
                retailer_id = tx["retailer_id"]
                if retailer_id not in retailer_groups:
                    retailer_groups[retailer_id] = []
                retailer_groups[retailer_id].append(tx)
            
            # Publish dispatch messages for each retailer group
            for retailer_id, tx_group in retailer_groups.items():
                tids = [tx["txn_id"] for tx in tx_group]
                payload = {
                    "secondary_transaction_id": str(tids[0]),
                    "retailer_id": retailer_id,
                    "distributor_id": dist_id,
                    "additional_transactions": [str(t) for t in tids[1:]],
                    "dispatch_batch_id": f"{tids[0]}_{datetime.now(IST).strftime('%Y%m%d%H%M%S')}",
                }
                
                task = nc.publish("reminder.due", json.dumps(payload).encode("utf-8"))
                publish_tasks.append(task)
        
        # Execute all publishes in parallel
        await asyncio.gather(*publish_tasks)
        await nc.flush()
        await nc.close()
        
        total_time = time.time() - start_time
        
        print("\n📈 Performance Results:")
        print(f"   - Total transactions: {transaction_count}")
        print(f"   - Distributors: {len(distributors)}")
        # Count total retailer groups
        total_retailer_groups = 0
        for dist_id, transactions in distributors.items():
            retailer_groups = {}
            for tx in transactions:
                retailer_id = tx["retailer_id"]
                if retailer_id not in retailer_groups:
                    retailer_groups[retailer_id] = []
                retailer_groups[retailer_id].append(tx)
            total_retailer_groups += len(retailer_groups)
        
        print(f"   - Retailer groups: {total_retailer_groups}")
        print(f"   - Total time: {total_time:.3f} seconds")
        print(f"   - Rate: {transaction_count/total_time:.1f} transactions/second")
        
        # Check 60-second requirement
        if total_time <= 60:
            print(f"✅ PASSED: Dispatch completed in {total_time:.3f}s (≤ 60s)")
        else:
            print(f"❌ FAILED: Dispatch took {total_time:.3f}s (> 60s)")
        
        return total_time <= 60
        
    except Exception as e:
        print(f"❌ Performance test failed: {e}")
        return False


async def test_scalability():
    """Test scalability with different loads."""
    print("\n🔬 Testing scalability across different loads...")
    
    test_sizes = [10, 25, 50, 100, 200]
    results = []
    
    for size in test_sizes:
        print(f"\nTesting {size} transactions...")
        passed = await test_bulk_dispatch_performance(size)
        results.append({"transactions": size, "passed": passed})
        
        # Wait between tests
        await asyncio.sleep(2)
    
    print("\n📊 Scalability Results:")
    for result in results:
        status = "✅" if result["passed"] else "❌"
        print(f"   {status} {result['transactions']} transactions")
    
    return results


async def monitor_system_performance():
    """Monitor system performance during dispatch."""
    print("\n🔍 Monitoring system performance...")
    
    # Monitor NATS connection
    try:
        nc = await nats.connect(NATS_URL)
        start_time = time.time()
        
        # Test connection latency
        for i in range(10):
            await nc.publish("test.performance", f"test_{i}".encode())
            await nc.flush()
        
        latency = (time.time() - start_time) / 10
        await nc.close()
        
        print(f"   - NATS latency: {latency*1000:.2f}ms per message")
        
        if latency < 0.01:  # 10ms
            print("   ✅ NATS performance is excellent")
        elif latency < 0.05:  # 50ms
            print("   ⚠️ NATS performance is acceptable")
        else:
            print("   ❌ NATS performance needs optimization")
            
    except Exception as e:
        print(f"   ❌ Error monitoring NATS: {e}")


async def main():
    """Main performance testing function."""
    print("🎯 Email Dispatch Performance Testing Suite")
    print("=" * 50)
    
    # Check if system is ready
    print("🔧 Checking system readiness...")
    try:
        nc = await nats.connect(NATS_URL)
        await nc.close()
        print("   ✅ NATS connection successful")
    except Exception as e:
        print(f"   ❌ NATS connection failed: {e}")
        return
    
    # Load test data availability
    test_data = await load_test_data()
    print(f"   📊 Available test transactions: {len(test_data)}")
    
    if len(test_data) == 0:
        print("   ⚠️ No test data available. Please reset mail status first.")
        return
    
    # Run performance tests
    await monitor_system_performance()
    await test_bulk_dispatch_performance(min(50, len(test_data)))
    await test_scalability()
    
    print("\n🏁 Performance testing completed!")


if __name__ == "__main__":
    asyncio.run(main())
