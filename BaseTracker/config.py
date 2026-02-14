"""
Base Tracker - Configuration Module
===================================
Centralized configuration for the Base L2 pair monitoring system.
"""

import os
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# ===========================================
# NETWORK CONFIGURATION
# ===========================================

# WebSocket URL for Base Mainnet
BASE_WSS_URL: str = os.getenv("BASE_WSS_URL", "")

if not BASE_WSS_URL:
    raise ValueError(
        "BASE_WSS_URL not configured. "
        "Copy .env.example to .env and add your Alchemy/Infura WSS URL."
    )

# ===========================================
# CONTRACT ADDRESSES (Base Network)
# ===========================================

# Uniswap V2 Factory on Base
UNISWAP_V2_FACTORY: str = "0x8909Dc15e40173Ff4699343b6eB8132c65e18eC6"

# Additional DEX Factories on Base (for future expansion)
DEX_FACTORIES: dict[str, str] = {
    "uniswap_v2": "0x8909Dc15e40173Ff4699343b6eB8132c65e18eC6",
    # "aerodrome": "0x...",  # Add more as needed
    # "baseswap": "0x...",
}

# ===========================================
# EVENT SIGNATURES (Keccak256 Hashes)
# ===========================================

# PairCreated(address indexed token0, address indexed token1, address pair, uint256)
PAIR_CREATED_TOPIC: str = "0x0d3648bd0f6ba80134a33ba9275ac585d9d315f0ad8355cddefde31afa28d0e9"

# ===========================================
# CONNECTION SETTINGS
# ===========================================

# Delay between reconnection attempts (seconds)
RECONNECT_DELAY: int = int(os.getenv("RECONNECT_DELAY_SECONDS", "5"))

# Maximum reconnection attempts (0 = infinite)
MAX_RECONNECT_ATTEMPTS: int = int(os.getenv("MAX_RECONNECT_ATTEMPTS", "0"))

# WebSocket ping interval to keep connection alive (seconds)
PING_INTERVAL: int = 30

# WebSocket ping timeout (seconds)
PING_TIMEOUT: int = 10

# Message receive timeout (seconds) - triggers ping if no message received
RECV_TIMEOUT: int = 60

# ===========================================
# LOGGING
# ===========================================

LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")
LOG_FORMAT: str = "%(asctime)s | %(levelname)-8s | %(message)s"
LOG_DATE_FORMAT: str = "%Y-%m-%d %H:%M:%S"
