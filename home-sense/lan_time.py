"""Authenticated, local-only clock bootstrap for ESP TLS on offline routers."""
import hashlib
import hmac
import socket
import time
from pathlib import Path


def load_key(path):
    for line in Path(path).read_text().splitlines():
        name, sep, value = line.partition('=')
        if sep and name == 'HAVEN_LOCAL_TIME_KEY':
            key = bytes.fromhex(value.strip())
            if len(key) != 32:break
            return key.hex()
    raise ValueError('Saved LAN time key must contain 32 bytes')


def reply(packet, key_hex, now=None):
    if len(packet) != 11 or not packet.startswith(b'HT1'):return None
    key = bytes.fromhex(key_hex() if callable(key_hex) else key_hex)
    if len(key) != 32:raise ValueError('LAN time key must contain 32 bytes')
    message = packet + int(time.time() if now is None else now).to_bytes(8, 'big')
    return message + hmac.new(key, message, hashlib.sha256).digest()


def serve(host: str, key_hex: str, port: int = 8767):
    reply(b'HT1'+bytes(8),key_hex) # Validate before binding.
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind((host, port))
        while True:
            packet, peer = sock.recvfrom(64)
            try:message = reply(packet,key_hex)
            except (ValueError,TypeError):continue
            if message is not None:sock.sendto(message,peer)
