#!/usr/bin/env python3
"""
Base Tracker - Pair Listener
============================
Real-time monitoring of PairCreated events on Base L2 network.

This script connects to a Base node via WebSocket and listens for
new liquidity pair creation events from Uniswap V2-style DEXes.

Usage:
    python pair_listener.py

Requirements:
    - Python 3.10+
    - websockets, python-dotenv
    - Valid Alchemy/Infura WSS endpoint in .env file

Author: CryptoCrazy Quant Team
"""

import asyncio
import json
import logging
import sys
from datetime import datetime
from typing import Optional, Any

import websockets
from websockets.exceptions import (
    ConnectionClosed,
    ConnectionClosedError,
    ConnectionClosedOK,
)

from config import (
    BASE_WSS_URL,
    UNISWAP_V2_FACTORY,
    PAIR_CREATED_TOPIC,
    RECONNECT_DELAY,
    MAX_RECONNECT_ATTEMPTS,
    PING_INTERVAL,
    PING_TIMEOUT,
    RECV_TIMEOUT,
    LOG_LEVEL,
    LOG_FORMAT,
    LOG_DATE_FORMAT,
)
from utils import decode_address_from_topic, decode_address_from_data, format_address_short


# ===========================================
# LOGGING SETUP
# ===========================================

logging.basicConfig(
    level=getattr(logging, LOG_LEVEL.upper(), logging.INFO),
    format=LOG_FORMAT,
    datefmt=LOG_DATE_FORMAT,
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler("pair_listener.log", encoding="utf-8"),
    ],
)
logger = logging.getLogger(__name__)


# ===========================================
# SUBSCRIPTION PAYLOAD
# ===========================================

def build_subscription_payload(
    factory_address: str,
    event_topic: str,
    request_id: int = 1,
) -> dict[str, Any]:
    """
    Build the JSON-RPC subscription payload for eth_subscribe logs.
    
    Args:
        factory_address: The contract address to monitor
        event_topic: The event signature hash to filter
        request_id: JSON-RPC request ID
        
    Returns:
        Formatted JSON-RPC subscription request
    """
    return {
        "jsonrpc": "2.0",
        "id": request_id,
        "method": "eth_subscribe",
        "params": [
            "logs",
            {
                "address": factory_address,
                "topics": [event_topic],
            },
        ],
    }


# ===========================================
# EVENT PROCESSING
# ===========================================

def process_pair_created_event(log_data: dict[str, Any]) -> Optional[dict[str, str]]:
    """
    Process a PairCreated event log and extract token addresses.
    
    PairCreated Event Structure:
        - topics[0]: Event signature hash
        - topics[1]: Token0 address (indexed, 32-byte padded)
        - topics[2]: Token1 address (indexed, 32-byte padded)
        - data: Contains pair address and pair count (non-indexed)
    
    Args:
        log_data: The raw log data from the WebSocket message
        
    Returns:
        Dictionary with token0, token1, pair addresses and tx hash,
        or None if parsing fails
    """
    try:
        topics = log_data.get("topics", [])
        data = log_data.get("data", "")
        tx_hash = log_data.get("transactionHash", "unknown")
        block_number = log_data.get("blockNumber", "unknown")
        
        # Validate we have enough topics
        if len(topics) < 3:
            logger.warning(f"Insufficient topics in log: {len(topics)}")
            return None
        
        # Decode indexed parameters (Token0, Token1) from topics
        token0 = decode_address_from_topic(topics[1])
        token1 = decode_address_from_topic(topics[2])
        
        # Decode non-indexed parameter (Pair address) from data
        # In Uniswap V2, data contains: pair address (32 bytes) + pair count (32 bytes)
        pair_address = decode_address_from_data(data, offset=0)
        
        return {
            "token0": token0,
            "token1": token1,
            "pair": pair_address,
            "tx_hash": tx_hash,
            "block": block_number,
            "timestamp": datetime.now().isoformat(),
        }
        
    except Exception as e:
        logger.error(f"Error processing event: {e}")
        return None


def display_new_pair(pair_info: dict[str, str]) -> None:
    """
    Display formatted information about a newly created pair.
    
    Args:
        pair_info: Dictionary containing pair details
    """
    token0_short = format_address_short(pair_info["token0"])
    token1_short = format_address_short(pair_info["token1"])
    pair_short = format_address_short(pair_info["pair"])
    
    print("\n" + "=" * 70)
    print(f"🚨 NOVO PAR DETECTADO!")
    print("=" * 70)
    print(f"  Token0:  {pair_info['token0']}")
    print(f"  Token1:  {pair_info['token1']}")
    print(f"  Pair:    {pair_info['pair']}")
    print(f"  TxHash:  {pair_info['tx_hash']}")
    print(f"  Block:   {pair_info['block']}")
    print(f"  Time:    {pair_info['timestamp']}")
    print("=" * 70 + "\n")
    
    # Compact log format
    logger.info(
        f"🚨 NOVO PAR: {token0_short} / {token1_short} | "
        f"Pair: {pair_short} | Hash: {pair_info['tx_hash'][:18]}..."
    )


# ===========================================
# WEBSOCKET LISTENER
# ===========================================

async def listen() -> None:
    """
    Main WebSocket listener coroutine.
    
    Establishes connection to Base network, subscribes to PairCreated events,
    and processes incoming logs. Implements automatic reconnection on failure.
    """
    reconnect_count = 0
    subscription_id: Optional[str] = None
    
    while True:
        try:
            logger.info(f"Connecting to Base network...")
            logger.debug(f"WSS URL: {BASE_WSS_URL[:50]}...")
            
            # Configure WebSocket connection with ping/pong for keepalive
            async with websockets.connect(
                BASE_WSS_URL,
                ping_interval=PING_INTERVAL,
                ping_timeout=PING_TIMEOUT,
                close_timeout=10,
            ) as ws:
                
                logger.info("✅ WebSocket connected successfully")
                reconnect_count = 0  # Reset on successful connection
                
                # Build and send subscription request
                subscription_payload = build_subscription_payload(
                    factory_address=UNISWAP_V2_FACTORY,
                    event_topic=PAIR_CREATED_TOPIC,
                )
                
                logger.debug(f"Sending subscription: {json.dumps(subscription_payload)}")
                await ws.send(json.dumps(subscription_payload))
                
                # Wait for subscription confirmation
                response = await asyncio.wait_for(ws.recv(), timeout=30)
                response_data = json.loads(response)
                
                if "result" in response_data:
                    subscription_id = response_data["result"]
                    logger.info(f"✅ Subscribed to PairCreated events (ID: {subscription_id})")
                    logger.info(f"📡 Monitoring factory: {UNISWAP_V2_FACTORY}")
                    logger.info("Waiting for new pairs...\n")
                elif "error" in response_data:
                    error = response_data["error"]
                    logger.error(f"Subscription failed: {error}")
                    raise Exception(f"Subscription error: {error}")
                
                # Main message loop
                while True:
                    try:
                        # Receive with timeout to allow periodic checks
                        message = await asyncio.wait_for(
                            ws.recv(),
                            timeout=RECV_TIMEOUT,
                        )
                        
                        data = json.loads(message)
                        
                        # Process subscription messages
                        if "params" in data and "result" in data["params"]:
                            log_result = data["params"]["result"]
                            
                            # Process the PairCreated event
                            pair_info = process_pair_created_event(log_result)
                            
                            if pair_info:
                                display_new_pair(pair_info)
                                
                                # TODO: Here you can add callbacks for:
                                # - Honeypot check
                                # - Token analysis
                                # - Auto-buy logic
                                # await on_new_pair(pair_info)
                        
                        elif "result" in data:
                            # Subscription confirmation (already handled)
                            pass
                        else:
                            logger.debug(f"Unhandled message type: {data}")
                    
                    except asyncio.TimeoutError:
                        # No message received within timeout, connection is still alive
                        # The websockets library handles ping/pong automatically
                        logger.debug("Timeout waiting for message, connection still active")
                        continue
                
        except ConnectionClosedOK:
            logger.info("WebSocket closed gracefully")
            break
            
        except ConnectionClosedError as e:
            logger.warning(f"WebSocket connection closed with error: {e}")
            
        except ConnectionClosed as e:
            logger.warning(f"WebSocket connection closed: {e}")
            
        except asyncio.TimeoutError:
            logger.error("Connection timeout")
            
        except Exception as e:
            logger.error(f"Unexpected error: {type(e).__name__}: {e}")
        
        # Reconnection logic
        reconnect_count += 1
        
        if MAX_RECONNECT_ATTEMPTS > 0 and reconnect_count >= MAX_RECONNECT_ATTEMPTS:
            logger.error(f"Max reconnection attempts ({MAX_RECONNECT_ATTEMPTS}) reached. Exiting.")
            break
        
        logger.info(f"Reconnecting in {RECONNECT_DELAY} seconds... (attempt {reconnect_count})")
        await asyncio.sleep(RECONNECT_DELAY)


# ===========================================
# ENTRY POINT
# ===========================================

def main() -> None:
    """
    Main entry point for the pair listener.
    """
    print("""
    ╔══════════════════════════════════════════════════════════════╗
    ║           BASE TRACKER - Pair Listener v1.0                  ║
    ║              Real-time DEX Pair Monitoring                   ║
    ╚══════════════════════════════════════════════════════════════╝
    """)
    
    logger.info("Starting Base Tracker Pair Listener...")
    logger.info(f"Factory: {UNISWAP_V2_FACTORY}")
    logger.info(f"Event: PairCreated ({PAIR_CREATED_TOPIC[:18]}...)")
    
    try:
        asyncio.run(listen())
    except KeyboardInterrupt:
        logger.info("\n👋 Shutting down gracefully...")
        print("\nListener stopped by user.")
    except Exception as e:
        logger.critical(f"Fatal error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
