"""Prepare this workspace's Android TLS trust and optional mobile application listener.

Only the public certificate is copied to Android; keys and Wi-Fi secrets stay local.
Restart Haven after running this, then rebuild the APK.
"""
import ipaddress
import json
import ssl
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def prepare(root=ROOT):
    root = Path(root)
    cert = root / 'data/device-tls/server.crt'
    # Derive the host from certificate SANs, never a stale default or a private header.
    decoded = ssl._ssl._test_decode_cert(str(cert))
    hosts = [value for kind, value in decoded.get('subjectAltName', []) if kind == 'IP Address']
    if len(hosts) != 1:
        raise ValueError('Provision a single LAN IP certificate in Haven Setup first')
    host = str(ipaddress.IPv4Address(hosts[0]))
    address = ipaddress.ip_address(host)
    if not address.is_private or address.is_loopback or address.is_unspecified or address.is_multicast:
        raise ValueError('Use a private LAN address')
    public = cert.read_text()
    if 'PRIVATE KEY' in public or 'BEGIN CERTIFICATE' not in public:
        raise ValueError('Expected a public certificate only')
    resource = root / 'android/app/src/main/res'
    (resource / 'raw').mkdir(parents=True, exist_ok=True)
    (resource / 'raw/haven_lan_ca.crt').write_text(public)
    security = ET.Element('network-security-config')
    base = ET.SubElement(security, 'base-config', {'cleartextTrafficPermitted': 'false'})
    anchors = ET.SubElement(base, 'trust-anchors')
    ET.SubElement(anchors, 'certificates', {'src': 'system'})
    domain = ET.SubElement(security, 'domain-config', {'cleartextTrafficPermitted': 'false'})
    ET.SubElement(domain, 'domain').text = host
    anchors = ET.SubElement(domain, 'trust-anchors')
    ET.SubElement(anchors, 'certificates', {'src': '@raw/haven_lan_ca'})
    ET.indent(security)
    ET.ElementTree(security).write(resource / 'xml/network_security_config.xml', encoding='utf-8', xml_declaration=True)
    config = root / 'data/mobile/endpoint.json'
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(json.dumps({'host': host, 'port': 8770}) + '\n')
    config.chmod(0o600)
    (root / 'src/mobileEndpoint.generated.json').write_text(json.dumps({'url': f'https://{host}:8770'}) + '\n')
    print(f'Mobile application address: https://{host}:8770')
    print('Restart Haven and rebuild the APK. Certificate verification remains enabled.')
    return host


if __name__ == '__main__':
    prepare()
