"""Network classification for public MCP quotas only. Never use this for authentication."""
import asyncio
import logging
from ipaddress import ip_address, ip_network

import httpx

# Only the two ranges listed for connectors at https://platform.claude.com/docs/en/api/ip-addresses
CLAUDE = (ip_network("160.79.104.0/21"), ip_network("153.61.216.0/21"))
CHATGPT_URL = "https://openai.com/chatgpt-connectors.json"
log = logging.getLogger(__name__)


def parse_prefixes(data):
    networks = []
    for row in data["prefixes"]:
        prefix = row.get("ipv4Prefix") or row.get("ipv6Prefix")
        network = ip_network(prefix)
        if not network.is_global or network.prefixlen < (16 if network.version == 4 else 32):
            raise ValueError("Unexpected connector prefix")
        networks.append(network)
    if not networks:
        raise ValueError("Empty connector list")
    return tuple(networks)


class ConnectorIPs:
    def __init__(self):
        self.chatgpt = ()

    def contains(self, address: str) -> bool:
        try:
            ip = ip_address(address)
        except ValueError:
            return False
        ip = getattr(ip, "ipv4_mapped", None) or ip
        return any(ip in net for net in CLAUDE) or any(ip in net for net in self.chatgpt)

    async def refresh(self):
        try:
            async with httpx.AsyncClient(timeout=5) as client:
                response = await client.get(CHATGPT_URL)
                response.raise_for_status()
                self.chatgpt = parse_prefixes(response.json())
        except Exception:
            # Keep failures in this optional feed out of the server lifespan task group.
            self.chatgpt = ()
            log.warning("ChatGPT connector list unavailable. Using standard limits for ChatGPT.", exc_info=True)

    async def watch(self):
        while True:
            await self.refresh()
            await asyncio.sleep(6 * 3600 if self.chatgpt else 300)
