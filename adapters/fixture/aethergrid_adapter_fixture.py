"""Standalone installed fixture. No AetherGrid imports or network effects."""
VERSION = "1.0.0"

def transform(data: bytes) -> bytes:
    return bytes(x ^ 0xA5 for x in data)
