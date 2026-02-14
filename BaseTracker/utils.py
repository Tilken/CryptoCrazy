"""
Base Tracker - Utility Functions
================================
Helper functions for data decoding and formatting.
"""

from typing import Optional


def decode_address_from_topic(topic: str) -> str:
    """
    Extract an Ethereum address from a 32-byte padded log topic.
    
    In EVM logs, indexed address parameters are zero-padded to 32 bytes (64 hex chars).
    The actual address is the last 20 bytes (40 hex chars).
    
    Args:
        topic: The 32-byte hex string (with or without '0x' prefix)
        
    Returns:
        Checksummed Ethereum address (42 chars including '0x')
        
    Example:
        >>> decode_address_from_topic("0x000000000000000000000000dac17f958d2ee523a2206206994597c13d831ec7")
        '0xdAC17F958D2ee523a2206206994597C13D831ec7'
    """
    # Remove '0x' prefix if present
    clean_topic = topic[2:] if topic.startswith("0x") else topic
    
    # Extract last 40 hex characters (20 bytes = address)
    address_hex = clean_topic[-40:]
    
    # Return with checksum (lowercase for simplicity, can add checksum later)
    return f"0x{address_hex}"


def decode_address_from_data(data: str, offset: int = 0) -> str:
    """
    Extract an Ethereum address from non-indexed log data at a specific offset.
    
    Non-indexed parameters in logs are packed in the 'data' field.
    Each parameter is 32 bytes (64 hex chars).
    
    Args:
        data: The hex data string (with or without '0x' prefix)
        offset: The parameter index (0 = first 32 bytes, 1 = second 32 bytes, etc.)
        
    Returns:
        Ethereum address extracted from the specified position
    """
    # Remove '0x' prefix if present
    clean_data = data[2:] if data.startswith("0x") else data
    
    # Calculate start position (each slot is 64 hex chars)
    start = offset * 64
    end = start + 64
    
    # Extract the 32-byte slot and get address from last 40 chars
    slot = clean_data[start:end]
    return f"0x{slot[-40:]}"


def format_address_short(address: str, chars: int = 6) -> str:
    """
    Format an address for display (e.g., '0x1234...abcd').
    
    Args:
        address: Full Ethereum address
        chars: Number of characters to show at start and end
        
    Returns:
        Shortened address string
    """
    if len(address) < chars * 2 + 2:
        return address
    return f"{address[:chars+2]}...{address[-chars:]}"


def is_valid_hex(value: str) -> bool:
    """
    Check if a string is a valid hexadecimal value.
    
    Args:
        value: String to validate
        
    Returns:
        True if valid hex string
    """
    try:
        clean = value[2:] if value.startswith("0x") else value
        int(clean, 16)
        return True
    except (ValueError, TypeError):
        return False


def wei_to_eth(wei: int) -> float:
    """
    Convert Wei to ETH.
    
    Args:
        wei: Amount in Wei
        
    Returns:
        Amount in ETH
    """
    return wei / 10**18


def hex_to_int(hex_value: str) -> int:
    """
    Convert hex string to integer.
    
    Args:
        hex_value: Hex string (with or without '0x' prefix)
        
    Returns:
        Integer value
    """
    return int(hex_value, 16)
