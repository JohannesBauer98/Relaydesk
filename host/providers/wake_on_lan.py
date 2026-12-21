import ipaddress
import socket

from .base import Machine, field


class WakeOnLan(Machine):
    fields = {"mac", "broadcast"}
    actions = ("wake",)

    def __init__(self, config):
        mac = field(config, "mac", r"(?:[a-fA-F0-9]{2}:){5}[a-fA-F0-9]{2}")
        self.mac = bytes.fromhex(mac.replace(":", ""))
        if self.mac[0] & 1 or not any(self.mac):
            raise ValueError("Expected a unicast MAC address")
        self.address = str(ipaddress.IPv4Address(field(config, "broadcast")))

    def status(self):
        return "unknown"

    def _perform(self, action):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.settimeout(3)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            sock.sendto(b"\xff" * 6 + self.mac * 16, (self.address, 9))
