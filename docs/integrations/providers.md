# Power provider configuration

Run the host agent on an always-on broker with access to the target machines. Local hypervisors require a broker on that computer. For cloud or LAN brokers, use separate service identities and hosts per trust boundary. No Python provider packages are required. Install only the CLI tools needed by that host and use a trusted service account, working directory and PATH.

## Register and link

1. As an administrator open **Computers → Add host**, set capacity limits and create a token. Place it in `host.token` readable only by the broker account. On Unix use `chmod 600 host.token`. Keep both files out of source control.
2. Create `host.json` using **only** the entries applicable to that host from the example below. Replace every sample identifier. Protect the file against unauthorized changes. Set provider environment variables in the service manager. Keep provider credentials out of JSON, the web console and command lines.
3. From the repository root run `python3 -m host --url https://relaydesk.example.com --token-file host.token --config host.json`. Keep one broker process per token. On Windows use the appropriate Python launcher. Restart after config changes.
4. Check **Computers → Host agents → Edit → More actions → View details** for inventory and statuses. The agent reports configured targets only. Inspect each machine under its provider before binding. Register the worker **inside** the guest or physical computer, then select its host and target under **Edit → Power management**. A key such as `billing` identifies that target locally. Never register the same underlying machine twice, even across brokers. Remove the binding before changing the machine identity or reusing an identifier.
5. Use **Edit** to adjust limits, open the setup guide, enable or disable a host, or rotate its token. To remove a host, unlink all its computers under **Edit → Power management**, then choose **Edit → More actions → Delete** and confirm **Delete host**. This revokes the token. Stop the local agent separately.
6. Start with one disposable target, one simultaneous start and no automatic idle action. Verify a run can obtain a ready worker after startup before enabling idle actions on dedicated machines. Suspending or stopping machines used interactively risks interrupting work. Cloud starts can incur charges.

## Example targets

Each entry may specify a nonempty `actions` list to restrict the provider's available operations. Omission enables all supported operations for policy selection. A local restriction still applies if the console requests another action. Use strings for IDs including Proxmox VMIDs. Choose plain ASCII names starting with a letter or digit and containing only letters, digits, dot, underscore and hyphen.

```json
{
  "targets": {
    "office": {
      "provider": "wol",
      "mac": "02:00:00:00:00:01",
      "broadcast": "192.168.1.255"
    },
    "rack-server": {
      "provider": "redfish",
      "host": "bmc.example.com",
      "system": "System.Embedded.1",
      "credentials_env": "BMC_LOGIN"
    },
    "lab-server": {
      "provider": "ipmi",
      "host": "ipmi.example.com",
      "username": "relaydesk",
      "password_env": "BMC_PASSWORD"
    },
    "billing": {
      "provider": "parallels",
      "uuid": "11111111-1234-1234-1234-111111111111",
      "actions": ["resume", "suspend"]
    },
    "win-lab": {
      "provider": "hyperv",
      "uuid": "22222222-1234-1234-1234-222222222222"
    },
    "invoices": {
      "provider": "proxmox",
      "host": "pve.example.com",
      "node": "pve1",
      "vmid": "101",
      "token_env": "PVE_TOKEN"
    },
    "reports": {
      "provider": "vsphere",
      "host": "vc.example.com",
      "vm": "vm-123",
      "credentials_env": "VC_LOGIN"
    },
    "cloud-win": {
      "provider": "azure",
      "subscription": "33333333-1234-1234-1234-333333333333",
      "group": "billing",
      "name": "win11",
      "actions": ["start"]
    },
    "cloud-linux": {
      "provider": "aws",
      "region": "eu-central-1",
      "instance": "i-0123456789abcdef0",
      "actions": ["start", "shutdown"]
    },
    "mac-lab": {
      "provider": "tart",
      "name": "sonoma"
    },
    "local-linux": {
      "provider": "libvirt",
      "uuid": "44444444-1234-1234-1234-444444444444"
    }
  }
}
```

## Provider requirements and semantics

| Provider | Setup and verification | Supported operations and limits |
| --- | --- | --- |
| [Redfish](https://redfish.dmtf.org/) | Use an isolated management network and a dedicated account with system read and power permissions. Set the named variable to `username:password`. Use the ComputerSystem ID from `/redfish/v1/Systems`. Requires Basic authentication over HTTPS port 443. | `start` from Off using ComputerSystem.Reset with ResetType On. Requires the standard action URI under the system resource. |
| [IPMI](https://manpages.debian.org/trixie/ipmitool/ipmitool.1.en.html) | Install ipmitool. Use a dedicated operator account on an isolated management network. Set the named variable to its password. Requires LANplus and cipher suite 17. | `start` from chassis power off. Power is read before issuing a power-on command. |
| Wake-on-LAN | Enable hardware and firmware support. Run on the same broadcast domain. Set the NIC's unicast MAC and the actual subnet's IPv4 broadcast address. | `wake` sends a magic packet over UDP port 9. There is no power telemetry, so status stays unknown. Only a worker check-in can confirm success. Use a separate broker from capacity-limited VM pools. |
| [Parallels Desktop](https://kb.parallels.com/en/128842) | Use an edition with `prlctl` under the VM owner's account. Find UUIDs with `prlctl list -a`. | `start`, `resume`, `suspend`, `shutdown` (normal stop). Restrict actions to guest capabilities, especially for [macOS on Apple silicon](https://kb.parallels.com/en/128867). |
| [Hyper-V](https://learn.microsoft.com/en-us/powershell/module/hyper-v/get-vm) | Install the local Hyper-V PowerShell module. Check `Get-VM | Select-Object Name,Id,State` using Windows PowerShell under the broker identity. | `start`, `resume` (start saved state or resume pause), `suspend` (save), `shutdown` (Stop-VM without force). |
| [Proxmox VE](https://pve.proxmox.com/pve-docs/api-viewer/) | QEMU VMs on HTTPS port 8006. Set the named environment variable to `user@realm!tokenid=secret`. Scope the token and its owner to VM.Audit and VM.PowerMgmt on the target. Update the node after migration. | `start`, `resume`, `suspend` (in-memory pause, RAM remains allocated), `shutdown`. |
| [vSphere](https://developer.broadcom.com/xapis/vsphere-automation-api/latest/) | vCenter HTTPS port 443 with the modern /api endpoint. Use the VM managed object ID. Set the named environment variable to `username:password` with read access and only required power permissions. | `start`, `resume`, `suspend`, `shutdown` via guest power, requiring working VMware Tools. Each query opens and closes a session. |
| [Azure](https://learn.microsoft.com/en-us/cli/azure/vm) | Use Azure CLI with an authenticated service identity, for example `az login --identity` on an eligible Azure host. Verify `az vm get-instance-view`. Grant VM read, instance view, start and optionally deallocate access scoped to the VM. | `start`, `shutdown` (deallocate). Both submit asynchronously. Deallocation releases compute capacity. Ephemeral storage can be lost. |
| [AWS EC2](https://docs.aws.amazon.com/cli/latest/reference/ec2/start-instances.html) | AWS CLI v2 using an instance role or dedicated AWS profile. Verify account and region. Allow DescribeInstances and scope StartInstances and optional StopInstances to the instance ARN. Use stoppable EBS-backed instances. | `start`, `shutdown` (stop, never terminate). Instance-store data can be lost. Dedicated Hosts, disks and other resources may still incur charges. |
| [Tart](https://tart.run/blog/2023/09/20/tart-200-and-community-updates/) | Local suspendable VM on a compatible Apple silicon Mac. Check `tart get NAME --format json` with the VM owner's account. | `start`, `resume` launch a long-lived headless `tart run --suspendable` process. `suspend` saves state. Avoid service policies that kill child VMs on broker restart. |
| [libvirt](https://www.libvirt.org/manpages/virsh.html) | Configure the service account's default virsh connection. Check `virsh dominfo UUID`. Use a persistent domain with managed-save support. | `start`, `resume` (start restores managed save), `suspend` (managedsave), `shutdown`. Manually paused domains require operator intervention. |

All HTTPS providers verify certificates against system trust or a local PEM bundle specified by optional `ca_file`. Use a host name without a scheme, port or path. Credentials remain on the broker. Keep service accounts separate, as child CLI processes inherit their broker's environment.

Provider operations can complete after a timeout. Check the actual provider state before retrying. An accepted request alone does not establish guest readiness. Measure polling latency and API quotas before increasing inventory size. Cloud CLI startup and vCenter sessions can be expensive. The offline provider tests simulate CLIs, sockets and management APIs. Live provider interoperability requires validation on each intended installation.
