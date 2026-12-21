from .azure import Azure
from .base import field
from .ec2 import EC2
from .hyperv import HyperV
from .ipmi import IPMI
from .libvirt import Libvirt
from .parallels import Parallels
from .proxmox import Proxmox
from .redfish import Redfish
from .tart import Tart
from .vsphere import VSphere
from .wake_on_lan import WakeOnLan

PROVIDERS = {
    "redfish": Redfish,
    "ipmi": IPMI,
    "parallels": Parallels,
    "hyperv": HyperV,
    "proxmox": Proxmox,
    "vsphere": VSphere,
    "azure": Azure,
    "aws": EC2,
    "wol": WakeOnLan,
    "tart": Tart,
    "libvirt": Libvirt,
}


def build(config):
    provider = field(config, "provider")
    if provider not in PROVIDERS:
        raise ValueError("Unknown provider")
    adapter = PROVIDERS[provider]
    if set(config) - adapter.fields - {"provider", "actions"}:
        raise ValueError("Unexpected target field")
    return adapter(config)
