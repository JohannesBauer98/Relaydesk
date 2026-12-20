"""One local, operator-approved target per adapter. No server-provided arguments."""

import base64
import ipaddress
import json
import os
import re
import socket
import ssl
import subprocess
import uuid
from http.client import HTTPSConnection


def field(config, name, pattern=r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}"):
    value = config.get(name)
    if not isinstance(value, str) or not re.fullmatch(pattern, value):
        raise ValueError(f"Invalid target field: {name}")
    return value


def run(*args, **extra_env):
    return (
        subprocess.run(
            args,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            check=True,
            timeout=20,
            env=dict(
                os.environ,
                LC_ALL="C",
                AWS_PAGER="",
                AWS_CLI_AUTO_PROMPT="off",
                **extra_env,
            ),
        )
        .stdout.decode("utf8")
        .strip()
    )


class Machine:
    actions = ("start", "resume", "suspend", "shutdown")

    def perform(self, action):
        if action not in self.actions:
            raise ValueError("Unsupported power action")
        expected = {
            "start": "off",
            "resume": "suspended",
            "suspend": "running",
            "shutdown": "running",
        }
        if action != "wake" and self.status() != expected[action]:
            raise RuntimeError("Target state changed")
        self._perform(action)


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


class LocalVM(Machine):
    fields = {"uuid"}

    def __init__(self, config):
        self.vm = str(uuid.UUID(field(config, "uuid")))


class Parallels(LocalVM):
    def status(self):
        # Include stopped and suspended VMs, matching only the approved UUID.
        listing = run("prlctl", "list", "-a", "--no-header", "-o", "uuid,status")
        state = "unknown"
        for line in listing.splitlines():
            parts = line.split()
            if len(parts) == 2 and parts[0].strip("{}").lower() == self.vm:
                state = parts[1]
                break
        return {
            "stopped": "off",
            "running": "running",
            "suspended": "suspended",
            "paused": "suspended",
        }.get(state.lower(), "unknown")

    def _perform(self, action):
        run("prlctl", "stop" if action == "shutdown" else action, self.vm)


class HyperV(LocalVM):
    def _invoke(self, operation):
        # Both the cmdlet and the canonical GUID are independent of server input.
        return run(
            "powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            "$ErrorActionPreference='Stop'; "
            f"$vm=Get-VM -Id '{self.vm}'; " + operation,
        )

    def status(self):
        state = self._invoke("$vm.State.ToString()")
        return {
            "Off": "off",
            "Running": "running",
            "Saved": "suspended",
            "Paused": "suspended",
        }.get(state, "unknown")

    def _perform(self, action):
        self._invoke(
            {
                "start": "$vm | Start-VM",
                "resume": "if ($vm.State -eq 'Paused') {$vm | Resume-VM} "
                "elseif ($vm.State -eq 'Saved') {$vm | Start-VM} else {throw 'State changed'}",
                "suspend": "$vm | Save-VM",
                "shutdown": "$vm | Stop-VM -Confirm:$false",
            }[action]
        )


class Libvirt(LocalVM):
    def status(self):
        info = run("virsh", "dominfo", self.vm)
        values = {
            k.strip(): v.strip()
            for k, v in (s.split(":", 1) for s in info.splitlines() if ":" in s)
        }
        if values.get("State") == "shut off":
            return {"yes": "suspended", "no": "off"}.get(
                values.get("Managed save"), "unknown"
            )
        return "running" if values.get("State") == "running" else "unknown"

    def _perform(self, action):
        op = {"resume": "start", "suspend": "managedsave"}.get(action, action)
        run("virsh", op, self.vm)


class Tart(Machine):
    fields = {"name"}
    actions = ("start", "resume", "suspend")

    def __init__(self, config):
        self.vm = field(config, "name")
        self.process = None

    def status(self):
        state = json.loads(run("tart", "get", self.vm, "--format", "json"))["State"]
        return {"running": "running", "stopped": "off", "suspended": "suspended"}.get(
            state, "unknown"
        )

    def _perform(self, action):
        if action == "suspend":
            run("tart", "suspend", self.vm)
            return
        if self.process is not None and self.process.poll() is None:
            raise RuntimeError("Tart already starting")
        # tart run owns the VM for its entire lifetime. It is not a one-shot CLI.
        self.process = subprocess.Popen(
            ["tart", "run", self.vm, "--no-graphics", "--suspendable"],
            start_new_session=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            self.process.wait(timeout=1)
        except subprocess.TimeoutExpired:
            return
        raise RuntimeError("Tart exited during startup")


class EC2(Machine):
    fields = {"region", "instance"}
    actions = ("start", "shutdown")

    def __init__(self, config):
        self.args = (
            "--region",
            field(config, "region"),
            "--instance-ids",
            field(config, "instance", r"i-(?:[a-f0-9]{8}|[a-f0-9]{17})"),
        )

    def status(self):
        state = run(
            "aws",
            "ec2",
            "describe-instances",
            *self.args,
            "--query",
            "Reservations[0].Instances[0].State.Name",
            "--output",
            "text",
        )
        return {
            "running": "running",
            "stopped": "off",
            "pending": "transitioning",
            "stopping": "transitioning",
        }.get(state, "unknown")

    def _perform(self, action):
        op = "start-instances" if action == "start" else "stop-instances"
        run("aws", "ec2", op, *self.args)


class Azure(Machine):
    fields = {"subscription", "group", "name"}
    actions = ("start", "shutdown")

    def __init__(self, config):
        self.args = (
            "--subscription",
            str(uuid.UUID(field(config, "subscription"))),
            "--resource-group",
            field(config, "group"),
            "--name",
            field(config, "name"),
            "--only-show-errors",
        )
        self.cli = "az.cmd" if os.name == "nt" else "az"

    def status(self):
        result = json.loads(
            run(self.cli, "vm", "get-instance-view", *self.args, "--output", "json")
        )
        for item in result["instanceView"]["statuses"]:
            if item["code"].startswith("PowerState/"):
                return {
                    "running": "running",
                    "stopped": "off",
                    "deallocated": "off",
                    "starting": "transitioning",
                    "deallocating": "transitioning",
                    "stopping": "transitioning",
                }.get(item["code"].split("/")[1], "unknown")
        return "unknown"

    def _perform(self, action):
        op = "start" if action == "start" else "deallocate"
        run(self.cli, "vm", op, *self.args, "--no-wait")


class Remote(Machine):
    def __init__(self, config):
        self.host = field(config, "host")
        self.ca = config.get("ca_file")

    def _request(self, method, path, headers, body=None):
        # No redirects, proxies, or insecure fallback for management credentials.
        conn = HTTPSConnection(
            self.host,
            self.port,
            timeout=8,
            context=ssl.create_default_context(cafile=self.ca),
        )
        try:
            if body is None:
                conn.request(method, path, headers=headers)
            else:
                conn.request(method, path, body=body, headers=headers)
            response = conn.getresponse()
            if response.status // 100 != 2:
                raise RuntimeError(f"Provider returned HTTP {response.status}")
            data = response.read(1048576)
            return json.loads(data) if data else None
        finally:
            conn.close()


class Proxmox(Remote):
    fields = {"host", "node", "vmid", "token_env", "ca_file"}
    port = 8006

    def __init__(self, config):
        super().__init__(config)
        node = field(config, "node")
        vm = field(config, "vmid", r"[1-9][0-9]{2,8}")
        self.path = f"/api2/json/nodes/{node}/qemu/{vm}/status/"
        self.token_env = field(config, "token_env")

    def _call(self, method, op):
        headers = {"Authorization": "PVEAPIToken=" + os.environ[self.token_env]}
        return self._request(method, self.path + op, headers)["data"]

    def status(self):
        data = self._call("GET", "current")
        if data.get("lock"):
            return "suspended" if data["lock"] == "suspended" else "transitioning"
        return {"running": "running", "stopped": "off", "paused": "suspended"}.get(
            data.get("qmpstatus", data["status"]), "unknown"
        )

    def _perform(self, action):
        self._call("POST", action)


class VSphere(Remote):
    fields = {"host", "vm", "credentials_env", "ca_file"}
    port = 443

    def __init__(self, config):
        super().__init__(config)
        self.path = "/api/vcenter/vm/" + field(config, "vm", r"vm-[0-9]+")
        self.credentials_env = field(config, "credentials_env")

    def _call(self, method, path):
        creds = base64.b64encode(os.environ[self.credentials_env].encode()).decode()
        token = self._request(
            "POST", "/api/session", {"Authorization": "Basic " + creds}
        )
        headers = {"vmware-api-session-id": token}
        try:
            return self._request(method, self.path + path, headers)
        finally:
            self._request("DELETE", "/api/session", headers)

    def status(self):
        state = self._call("GET", "/power")["state"]
        return {
            "POWERED_ON": "running",
            "POWERED_OFF": "off",
            "SUSPENDED": "suspended",
        }.get(state, "unknown")

    def _perform(self, action):
        path = {
            "start": "/power?action=start",
            "resume": "/power?action=start",
            "shutdown": "/guest/power?action=shutdown",
            "suspend": "/power?action=suspend",
        }
        self._call("POST", path[action])


class Redfish(Remote):
    fields = {"host", "system", "credentials_env", "ca_file"}
    port = 443
    actions = ("start",)

    def __init__(self, config):
        super().__init__(config)
        self.path = "/redfish/v1/Systems/" + field(config, "system")
        self.credentials_env = field(config, "credentials_env")

    def _headers(self):
        creds = base64.b64encode(os.environ[self.credentials_env].encode()).decode()
        return {"Authorization": "Basic " + creds, "Content-Type": "application/json"}

    def status(self):
        data = self._request("GET", self.path, self._headers())
        return {
            "On": "running",
            "Off": "off",
            "PoweringOn": "transitioning",
            "PoweringOff": "transitioning",
        }.get(data.get("PowerState"), "unknown")

    def _perform(self, action):
        self._request(
            "POST",
            self.path + "/Actions/ComputerSystem.Reset",
            self._headers(),
            b'{"ResetType":"On"}',
        )


class IPMI(Machine):
    fields = {"host", "username", "password_env"}
    actions = ("start",)

    def __init__(self, config):
        self.args = (
            "ipmitool",
            "-I",
            "lanplus",
            "-C",
            "17",
            "-L",
            "OPERATOR",
            "-H",
            field(config, "host"),
            "-U",
            field(config, "username"),
            "-E",
            "chassis",
            "power",
        )
        self.password_env = field(config, "password_env")

    def _call(self, op):
        password = os.environ[self.password_env]
        if not password:
            raise ValueError("Missing IPMI password")
        return run(*self.args, op, IPMITOOL_PASSWORD=password, IPMI_PASSWORD=password)

    def status(self):
        return {"Chassis Power is on": "running", "Chassis Power is off": "off"}.get(
            self._call("status"), "unknown"
        )

    def _perform(self, action):
        self._call("on")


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
