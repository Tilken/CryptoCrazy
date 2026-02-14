#!/usr/bin/env python3
"""
Base Tracker - Connection Test
==============================
Simple script to verify WebSocket connection to Base network.

Usage:
    python test_connection.py
"""

import asyncio
import json
import sys

import websockets

from config import BASE_WSS_URL, UNISWAP_V2_FACTORY


async def test_connection() -> bool:
    """
    Test WebSocket connection and basic RPC functionality.
    
    Returns:
        True if connection successful, False otherwise
    """
    print("=" * 60)
    print("BASE TRACKER - Connection Test")
    print("=" * 60)
    print(f"\nTesting connection to: {BASE_WSS_URL[:50]}...")
    
    try:
        async with websockets.connect(
            BASE_WSS_URL,
            ping_interval=20,
            ping_timeout=10,
            close_timeout=5,
        ) as ws:
            print("✅ WebSocket connected!\n")
            
            # Test 1: Get chain ID
            print("Test 1: Getting Chain ID...")
            await ws.send(json.dumps({
                "jsonrpc": "2.0",
                "id": 1,
                "method": "eth_chainId",
                "params": [],
            }))
            
            response = await asyncio.wait_for(ws.recv(), timeout=10)
            data = json.loads(response)
            
            if "result" in data:
                chain_id = int(data["result"], 16)
                expected_chain_id = 8453  # Base Mainnet
                
                if chain_id == expected_chain_id:
                    print(f"   ✅ Chain ID: {chain_id} (Base Mainnet)")
                else:
                    print(f"   ⚠️  Chain ID: {chain_id} (Expected: {expected_chain_id})")
            else:
                print(f"   ❌ Error: {data.get('error', 'Unknown')}")
                return False
            
            # Test 2: Get latest block
            print("\nTest 2: Getting latest block...")
            await ws.send(json.dumps({
                "jsonrpc": "2.0",
                "id": 2,
                "method": "eth_blockNumber",
                "params": [],
            }))
            
            response = await asyncio.wait_for(ws.recv(), timeout=10)
            data = json.loads(response)
            
            if "result" in data:
                block_number = int(data["result"], 16)
                print(f"   ✅ Latest block: {block_number:,}")
            else:
                print(f"   ❌ Error: {data.get('error', 'Unknown')}")
                return False
            
            # Test 3: Check Factory contract code
            print(f"\nTest 3: Verifying Factory contract...")
            await ws.send(json.dumps({
                "jsonrpc": "2.0",
                "id": 3,
                "method": "eth_getCode",
                "params": [UNISWAP_V2_FACTORY, "latest"],
            }))
            
            response = await asyncio.wait_for(ws.recv(), timeout=10)
            data = json.loads(response)
            
            if "result" in data:
                code = data["result"]
                if code and code != "0x":
                    print(f"   ✅ Factory has contract code ({len(code)//2 - 1} bytes)")
                else:
                    print(f"   ⚠️  Factory has no code (may be wrong address)")
            else:
                print(f"   ❌ Error: {data.get('error', 'Unknown')}")
                return False
            
            # Test 4: Test subscription capability
            print("\nTest 4: Testing subscription capability...")
            await ws.send(json.dumps({
                "jsonrpc": "2.0",
                "id": 4,
                "method": "eth_subscribe",
                "params": ["newHeads"],
            }))
            
            response = await asyncio.wait_for(ws.recv(), timeout=10)
            data = json.loads(response)
            
            if "result" in data:
                sub_id = data["result"]
                print(f"   ✅ Subscription works (ID: {sub_id})")
                
                # Unsubscribe
                await ws.send(json.dumps({
                    "jsonrpc": "2.0",
                    "id": 5,
                    "method": "eth_unsubscribe",
                    "params": [sub_id],
                }))
                await asyncio.wait_for(ws.recv(), timeout=5)
                print("   ✅ Unsubscribe works")
            else:
                print(f"   ❌ Subscription failed: {data.get('error', 'Unknown')}")
                return False
            
            print("\n" + "=" * 60)
            print("✅ ALL TESTS PASSED - Ready to run pair_listener.py")
            print("=" * 60)
            return True
            
    except asyncio.TimeoutError:
        print("\n❌ Connection timeout - Check your WSS URL")
        return False
        
    except websockets.exceptions.InvalidURI:
        print("\n❌ Invalid WebSocket URL - Check BASE_WSS_URL in .env")
        return False
        
    except websockets.exceptions.InvalidHandshake as e:
        print(f"\n❌ Handshake failed - Check API key: {e}")
        return False
        
    except Exception as e:
        print(f"\n❌ Connection failed: {type(e).__name__}: {e}")
        return False


def main() -> None:
    """Main entry point."""
    try:
        success = asyncio.run(test_connection())
        sys.exit(0 if success else 1)
    except KeyboardInterrupt:
        print("\n\nTest cancelled.")
        sys.exit(1)


if __name__ == "__main__":
    main()
