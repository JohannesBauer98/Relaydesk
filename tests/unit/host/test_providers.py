"""Offline checks for provider wire formats, state gates and fixed operations."""

import json
import os
import subprocess
import unittest
from unittest.mock import call, patch

from host.providers import build

UUID = "12345678-1234-1234-1234-123456789abc"
EC2 = dict(provider="aws", instance="i-0123456789abcdef0", region="eu-central-1")
PVE = dict(
    provider="proxmox",
    host="cluster.local",
    node="n1",
    vmid="100",
    token_env="PVE_TOKEN",
)
VSPHERE = dict(
    provider="vsphere", host="vc.local", vm="vm-42", credentials_env="VC_LOGIN"
)
WOL = dict(provider="wol", mac="02:00:00:00:00:01", broadcast="192.168.1.255")


class Providers(unittest.TestCase):
    @patch.dict(os.environ, BMC_LOGIN="example:test")
    @patch("host.providers.base.HTTPSConnection")
    def test_redfish(self, connect):
        machine = build(
            dict(
                provider="redfish",
                host="bmc.example.com",
                system="System.Embedded.1",
                credentials_env="BMC_LOGIN",
            )
        )
        conn = connect.return_value
        response = conn.getresponse.return_value
        response.status = 200
        response.read.side_effect = [
            b'{"PowerState":"Off"}',
            b"",
            b'{"PowerState":"On"}',
        ]
        machine.perform("start")
        self.assertEqual(
            conn.request.call_args.args,
            (
                "POST",
                "/redfish/v1/Systems/System.Embedded.1/Actions/ComputerSystem.Reset",
            ),
        )
        self.assertEqual(
            json.loads(conn.request.call_args.kwargs["body"]), {"ResetType": "On"}
        )
        with self.assertRaises(RuntimeError):
            machine.perform("start")
        with self.assertRaises(ValueError):
            machine.perform("shutdown")
        self.assertEqual(conn.request.call_count, 3)

    @patch.dict(os.environ, BMC_PASSWORD="sample-password")
    @patch("host.providers.base.subprocess.run")
    def test_ipmi(self, run):
        machine = build(
            dict(
                provider="ipmi",
                host="ipmi.example.com",
                username="relaydesk",
                password_env="BMC_PASSWORD",
            )
        )
        run.return_value.stdout = b"Chassis Power is off"
        machine.perform("start")
        args = run.call_args.args[0]
        self.assertIn("lanplus", args)
        self.assertEqual(args[-3:], ("chassis", "power", "on"))
        self.assertNotIn("sample-password", args)
        self.assertEqual(
            run.call_args.kwargs["env"]["IPMITOOL_PASSWORD"], "sample-password"
        )
        run.return_value.stdout = b"Chassis Power is on"
        with self.assertRaises(RuntimeError):
            machine.perform("start")
        with self.assertRaises(ValueError):
            machine.perform("shutdown")
        self.assertEqual(run.call_count, 3)

    def test_bad_config(self):
        for config in [
            dict(provider="shell"),
            dict(WOL, action=["wake"]),
            dict(VSPHERE, password="example"),
            dict(provider="hyperv", uuid="*"),
            dict(provider="tart", name="--help"),
            dict(EC2, instance="i-12345678;whoami"),
            dict(VSPHERE, vm="vm-4/../vm-5"),
            dict(PVE, host="vc.local@other"),
            dict(PVE, vmid="10?q"),
            dict(WOL, mac="ff:ff:ff:ff:ff:ff"),
        ]:
            with self.subTest(config=config), self.assertRaises(ValueError):
                build(config)

    def test_wol(self):
        vm = build(WOL)
        self.assertEqual(vm.status(), "unknown")
        with patch("host.providers.wake_on_lan.socket.socket") as sock:
            with self.assertRaises(ValueError):
                vm.perform("shutdown")
            sock.assert_not_called()
            vm.perform("wake")
            sock.return_value.__enter__.return_value.sendto.assert_called_once_with(
                bytes.fromhex("ff" * 6 + "020000000001" * 16), ("192.168.1.255", 9)
            )

    @patch("host.providers.base.run")
    def test_local_cli(self, run):
        for provider, state, action, argv in [
            ("parallels", "suspended", "resume", ("prlctl", "resume", UUID)),
            ("parallels", "running", "suspend", ("prlctl", "suspend", UUID)),
            (
                "libvirt",
                "State: shut off\nManaged save: yes",
                "resume",
                ("virsh", "start", UUID),
            ),
            ("libvirt", "State: running", "suspend", ("virsh", "managedsave", UUID)),
        ]:
            with self.subTest(provider=provider):
                run.return_value = ("{" + UUID + "} " + state) if provider == "parallels" else state
                build(dict(provider=provider, uuid=UUID)).perform(action)
                run.assert_called_with(*argv)

    @patch("host.providers.base.run")
    def test_hyperv(self, run):
        vm = build(dict(provider="hyperv", uuid=UUID))
        run.return_value = "Saved"
        vm.perform("resume")
        self.assertIn("Start-VM", run.call_args.args[-1])
        self.assertIn(UUID, run.call_args.args[-1])
        run.return_value = "Running"
        vm.perform("suspend")
        self.assertIn("Save-VM", run.call_args.args[-1])

    @patch("host.providers.base.subprocess.Popen")
    @patch("host.providers.base.run")
    def test_tart(self, run, launch):
        vm = build(dict(provider="tart", name="test-vm"))
        run.return_value = '{"State":"stopped"}'
        launch.return_value.wait.side_effect = subprocess.TimeoutExpired("tart", 1)
        vm.perform("start")
        self.assertEqual(
            launch.call_args.args[0],
            ["tart", "run", "test-vm", "--no-graphics", "--suspendable"],
        )
        launch.return_value.poll.return_value = None
        with self.assertRaises(RuntimeError):
            vm.perform("start")
        launch.assert_called_once()
        run.return_value = '{"State":"running"}'
        vm.perform("suspend")
        run.assert_called_with("tart", "suspend", "test-vm")
        run.return_value = '{"State":"suspended"}'
        launch.return_value.poll.return_value = 0
        launch.return_value.wait.side_effect = None
        with self.assertRaisesRegex(RuntimeError, "exited during startup"):
            vm.perform("resume")

    @patch("host.providers.base.run")
    def test_cloud(self, run):
        aws = build(EC2)
        run.return_value = "stopped"
        aws.perform("start")
        run.assert_called_with(
            "aws",
            "ec2",
            "start-instances",
            "--region",
            EC2["region"],
            "--instance-ids",
            EC2["instance"],
        )
        run.return_value = "pending"
        with self.assertRaises(RuntimeError):
            aws.perform("shutdown")
        self.assertEqual(run.call_args.args[2], "describe-instances")
        azure = build(
            dict(provider="azure", subscription=UUID, group="billing", name="vm1")
        )
        run.return_value = json.dumps(
            {"instanceView": {"statuses": [{"code": "PowerState/running"}]}}
        )
        azure.perform("shutdown")
        self.assertEqual(run.call_args.args[1:3], ("vm", "deallocate"))
        self.assertIn("--no-wait", run.call_args.args)

    @patch.dict(os.environ, PVE_TOKEN="example")
    @patch("host.providers.base.HTTPSConnection")
    def test_proxmox(self, connect):
        vm = build(PVE)
        conn = connect.return_value
        response = conn.getresponse.return_value
        response.status = 200
        response.read.side_effect = [
            b'{"data":{"status":"running","qmpstatus":"paused"}}',
            b'{"data":"UPID"}',
        ]
        vm.perform("resume")
        conn.request.assert_called_with(
            "POST",
            "/api2/json/nodes/n1/qemu/100/status/resume",
            headers={"Authorization": "PVEAPIToken=example"},
        )
        for code in (302, 403):
            response.status = code
            with self.assertRaises(RuntimeError):
                vm.perform("shutdown")
            self.assertEqual(conn.request.call_args.args[0], "GET")

    @patch.dict(os.environ, VC_LOGIN="example:test")
    @patch("host.providers.vsphere.VSphere._request")
    def test_vsphere(self, request):
        vm = build(VSPHERE)
        request.side_effect = ["s1", {"state": "POWERED_ON"}, None, "s2", None, None]
        vm.perform("shutdown")
        self.assertIn(
            call(
                "POST",
                "/api/vcenter/vm/vm-42/guest/power?action=shutdown",
                {"vmware-api-session-id": "s2"},
            ),
            request.call_args_list,
        )
        request.assert_called_with(
            "DELETE", "/api/session", {"vmware-api-session-id": "s2"}
        )

    @patch("host.providers.base.subprocess.run")
    def test_permission_and_timeout(self, run):
        for error in [PermissionError(), subprocess.TimeoutExpired("aws", 20)]:
            run.side_effect = error
            with self.assertRaises(type(error)):
                build(EC2).perform("start")
            self.assertEqual(run.call_args.kwargs["timeout"], 20)
            self.assertNotIn("shell", run.call_args.kwargs)
            self.assertEqual(run.call_args.args[0][2], "describe-instances")

    @patch("host.providers.base.run")
    def test_unknown_inventory_never_dispatches_start(self, run):
        for config, output in [
            (dict(provider="parallels", uuid=UUID), "other stopped\ninvalid"),
            (dict(provider="azure", subscription=UUID, group="billing", name="vm1"),
             '{"instanceView":{"statuses":[{"code":"ProvisioningState/succeeded"}]}}'),
        ]:
            run.reset_mock()
            run.return_value = output
            with self.assertRaisesRegex(RuntimeError, "state changed"):
                build(config).perform("start")
            run.assert_called_once()

    def test_missing_implementation_or_password_cannot_dispatch(self):
        from host.providers.base import Machine

        with self.assertRaises(NotImplementedError):
            Machine().perform("start")
        with self.assertRaises(NotImplementedError):
            Machine()._perform("start")
        machine = build(
            dict(
                provider="ipmi",
                host="machine",
                username="test",
                password_env="BMC_PASSWORD",
            )
        )
        with (
            patch.dict(os.environ, BMC_PASSWORD=""),
            patch("host.providers.base.run") as run,
            self.assertRaisesRegex(ValueError, "password"),
        ):
            machine.status()
        run.assert_not_called()

    def test_proxmox_lock_overrides_stale_status(self):
        machine = build(PVE)
        for lock, expected in [("suspended", "suspended"), ("backup", "transitioning")]:
            with patch.object(
                machine, "_call", return_value=dict(lock=lock, status="running")
            ):
                self.assertEqual(machine.status(), expected)
