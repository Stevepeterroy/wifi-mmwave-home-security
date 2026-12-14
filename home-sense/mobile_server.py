"""Optional authenticated HTTPS application listener, separate from ESP transport."""
import ipaddress
import json
import ssl
from pathlib import Path
from tls_server import DeviceTLSServer


def endpoint(root):
    path = Path(root) / 'data/mobile/endpoint.json'
    if not path.exists():
        return None
    config = json.loads(path.read_text())
    host = str(ipaddress.IPv4Address(config['host']))
    address = ipaddress.ip_address(host)
    if not address.is_private or address.is_loopback or address.is_unspecified or address.is_multicast:
        raise ValueError('Mobile access requires a private LAN IPv4 address')
    return {'host': host, 'port': 8770}


def create_server(root, handler, auth):
    config = endpoint(root)
    if config is None:
        return None
    if not auth.enrolled:
        raise ValueError('Create a workspace password locally before enabling mobile access')
    folder = Path(root) / 'data/device-tls'
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(folder / 'server.crt', folder / 'server.key')
    class MobileHandler(handler):
        # This host is accepted only by the mobile listener.
        extra_allowed_hosts = {f"{config['host']}:{config['port']}"}
    return DeviceTLSServer((config['host'], config['port']), MobileHandler, context)
