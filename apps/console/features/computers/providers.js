export const guides = {
  parallels: {
    name: "Parallels Desktop",
    key: "billing",
    config: { uuid: "11111111-1234-1234-1234-111111111111", actions: ["resume", "suspend"] },
    setup: "Use an edition with `prlctl` under the VM owner's account. Find UUIDs with `prlctl list -a`.",
    operations: "`start`, `resume`, `suspend`, `shutdown` (normal stop). Restrict actions to guest capabilities, especially for macOS on Apple silicon.",
  },
  hyperv: {
    name: "Hyper-V",
    key: "win-lab",
    config: { uuid: "22222222-1234-1234-1234-222222222222" },
    setup: "Install the local Hyper-V PowerShell module. Check `Get-VM | Select-Object Name,Id,State` using Windows PowerShell under the broker identity.",
    operations: "`start`, `resume` (start saved state or resume pause), `suspend` (save), `shutdown` (Stop-VM without force).",
  },
  proxmox: {
    name: "Proxmox VE",
    key: "invoices",
    config: { host: "pve.example.com", node: "pve1", vmid: "101", token_env: "PVE_TOKEN" },
    setup: "QEMU VMs on HTTPS port 8006. Set the named environment variable to `user@realm!tokenid=secret`. Scope the token and its owner to VM.Audit and VM.PowerMgmt on the target. Update the node after migration.",
    operations: "`start`, `resume`, `suspend` (in-memory pause, RAM remains allocated), `shutdown`.",
  },
  vsphere: {
    name: "VMware vSphere",
    key: "reports",
    config: { host: "vc.example.com", vm: "vm-123", credentials_env: "VC_LOGIN" },
    setup: "vCenter HTTPS port 443 with the modern /api endpoint. Use the VM managed object ID. Set the named environment variable to `username:password` with read access and only required power permissions.",
    operations: "`start`, `resume`, `suspend`, `shutdown` via guest power, requiring working VMware Tools. Each query opens and closes a session.",
  },
  azure: {
    name: "Microsoft Azure",
    key: "cloud-win",
    config: { subscription: "33333333-1234-1234-1234-333333333333", group: "billing", name: "win11", actions: ["start"] },
    setup: "Install Azure CLI and sign in with a service identity. On an eligible host, run `az login --identity`. Grant read, instance view and start permissions on this VM. Add deallocate only for shutdown. Verify with `az vm get-instance-view -g billing -n win11` using your resource group and VM name.",
    operations: "`start`, `shutdown` (deallocate). Both submit asynchronously. Deallocation releases compute capacity. Ephemeral storage can be lost.",
  },
  aws: {
    name: "AWS EC2",
    key: "cloud-linux",
    config: { region: "eu-central-1", instance: "i-0123456789abcdef0", actions: ["start", "shutdown"] },
    setup: "AWS CLI v2 using an instance role or dedicated AWS profile. Verify account and region. Allow DescribeInstances and scope StartInstances and optional StopInstances to the instance ARN. Use stoppable EBS-backed instances.",
    operations: "`start`, `shutdown` (stop, never terminate). Instance-store data can be lost. Dedicated Hosts, disks and other resources may still incur charges.",
  },
  wol: {
    name: "Wake-on-LAN",
    key: "office",
    config: { mac: "02:00:00:00:00:01", broadcast: "192.168.1.255" },
    setup: "Enable hardware and firmware support. Run on the same broadcast domain. Set the NIC's unicast MAC and the actual subnet's IPv4 broadcast address.",
    operations: "`wake` sends a magic packet over UDP port 9. There is no power telemetry, so status stays unknown. Only a worker check-in can confirm success. Use a separate broker from capacity-limited VM pools.",
  },
  redfish: {
    name: "Redfish",
    key: "rack-server",
    config: { host: "bmc.example.com", system: "System.Embedded.1", credentials_env: "BMC_LOGIN" },
    setup: "Use an isolated management network and a dedicated account with system read and power permissions. Set the named variable to `username:password`. Use the ComputerSystem ID from `/redfish/v1/Systems`. Requires Basic authentication over HTTPS port 443.",
    operations: "`start` from Off using ComputerSystem.Reset with ResetType On. Requires the standard action URI under the system resource.",
  },
  ipmi: {
    name: "IPMI",
    key: "lab-server",
    config: { host: "ipmi.example.com", username: "relaydesk", password_env: "BMC_PASSWORD" },
    setup: "Install ipmitool. Use a dedicated operator account on an isolated management network. Set the named variable to its password. Requires LANplus and cipher suite 17.",
    operations: "`start` from chassis power off. Power is read before issuing a power-on command.",
  },
  tart: {
    name: "Tart",
    key: "mac-lab",
    config: { name: "sonoma" },
    setup: "Local suspendable VM on a compatible Apple silicon Mac. Check `tart get NAME --format json` with the VM owner's account.",
    operations: "`start`, `resume` launch a long-lived headless `tart run --suspendable` process. `suspend` saves state. Avoid service policies that kill child VMs on broker restart.",
  },
  libvirt: {
    name: "libvirt",
    key: "local-linux",
    config: { uuid: "44444444-1234-1234-1234-444444444444" },
    setup: "Configure the service account's default virsh connection. Check `virsh dominfo UUID`. Use a persistent domain with managed-save support.",
    operations: "`start`, `resume` (start restores managed save), `suspend` (managedsave), `shutdown`. Manually paused domains require operator intervention.",
  },
};

export const providers = Object.fromEntries(
  Object.entries(guides).map(([id, guide]) => [id, guide.name]),
);

export function hostExample(provider) {
  const { key, config } = guides[provider];
  return { targets: { [key]: { provider, ...config } } };
}
