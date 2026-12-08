# Coming from VMware

[README](../README.md) · [Getting started](getting-started.md) · **Coming from VMware** ·
[Architecture](architecture.md) · [Synchronous and asynchronous calls](sync-async.md)

You automate vSphere with `community.vmware` or `vmware.vmware`. This page maps the concepts, the connection,
the modules and the habits to `vates.xo`, which drives XCP-ng through Xen Orchestra.

## Concepts

```mermaid
flowchart LR
    subgraph vs["vSphere"]
        VC[vCenter] --> DC[Datacenter] --> CL[Cluster] --> ESX[ESXi host] --> VM1[VM]
        DS[(Datastore)] --- VMDK[VMDK]
        PG[Port group / dvPortgroup] --- VNIC[vNIC]
    end
    subgraph xo["XCP-ng + Xen Orchestra"]
        XO[Xen Orchestra] --> POOL[Pool] --> H[XCP-ng host] --> VM2[VM]
        SR[(SR)] --- VDI[VDI]
        NET[Network / VLAN] --- VIF[VIF]
    end
    VC -.-> XO
    CL -.-> POOL
    ESX -.-> H
    DS -.-> SR
    PG -.-> NET
```

| vSphere | XCP-ng / Xen Orchestra | Notes |
|---|---|---|
| vCenter | Xen Orchestra (XOA or from sources) | One XO manages several pools; the collection only talks to XO |
| Datacenter | — | No equivalent level: XO lists pools directly |
| Cluster (DRS, HA) | Pool | Hosts of a pool share storage and networks; pool HA is configured in XO, not by this collection |
| ESXi host | XCP-ng host | |
| Maintenance mode | Host disabled + evacuated | `vates.xo.host: state: disabled, evacuate: true` |
| Datastore | SR (storage repository) | Local, NFS, iSCSI, HBA, SMB, ZFS, XOSTOR... |
| VMDK | VDI | A virtual disk; it is attached to a VM through a **VBD** |
| Port group, dvPortgroup | Network | A VLAN network exists on every host of the pool, no distributed switch to manage |
| vNIC | VIF | |
| Uplink, vmnic | PIF | NIC teaming is a **bond** (`vates.xo.network` with `bond_pifs`) |
| VMware Tools | Guest tools: `xe-guest-utilities` (Linux), XCP-ng PV tools (Windows) | Report the IP address, allow clean shutdown and reboot; disk hot-plug needs the PV drivers (built into Linux kernels, part of the PV tools on Windows) |
| Template, content library | VM template | XCP-ng ships OS profiles without disk ("Debian Bookworm 12", "Other install media"...); your own templates have disks |
| Guest customization (spec, sysprep) | cloud-init (cloudbase-init on Windows) | `cloud_config` and `network_config` of `vates.xo.vm` |
| Folder | Tags | XO has no VM folders: use tags, they become `xo_tag_*` inventory groups |
| MoID, instance UUID | uuid | Every module takes `uuid` as an alternative to the name |
| vMotion, Storage vMotion | Live migration, VDI migration | Not wrapped by a module yet |

## Connection

| | `vmware.vmware` / `community.vmware` | `vates.xo` |
|---|---|---|
| Endpoint | `hostname` (vCenter), `port` | `url` (XO address, `/rest/v0` is added) |
| Credentials | `username`, `password` | `token`, or `username` + `password` |
| TLS | `validate_certs` | `validate_certs` |
| Environment | `VMWARE_HOST`, `VMWARE_USER`, `VMWARE_PASSWORD`, `VMWARE_VALIDATE_CERTS` | `XO_URL`, `XO_TOKEN`, `XO_USERNAME`, `XO_PASSWORD`, `XO_VALIDATE_CERTS` |
| Set once | `module_defaults: group/vmware.vmware.vmware` | `module_defaults: group/vates.xo.xo` |
| Where it runs | the controller (`hosts: localhost` or `delegate_to: localhost`) | the same |

## Modules

| You use | Use instead | Differences |
|---|---|---|
| `community.vmware.vmware_guest`, `vmware.vmware.vm` | `vates.xo.vm` | Creation from a template, hardware, disks, NICs and cloud-init in one module (disks and NICs at creation only, then `vm_disk` and `vm_nic`); power state is a separate module, like `vmware.vmware` |
| `vmware.vmware.vm_powerstate`, the `state` of `vmware_guest` | `vates.xo.vm_powerstate` | See the state table below |
| `wait_for_ip_address`, `vmware_guest_tools_wait` | `vates.xo.vm_powerstate` with `wait_for_ip` | Plus `ip_version` and `ip_network` (CIDR) to pick the address |
| `vmware_guest_snapshot`, `vmware.vmware.vm_snapshot`, `vm_snapshot_revert` | `vates.xo.vm_snapshot` | `state: present / absent / reverted`, snapshots found by name |
| `vmware_guest_disk` | `vates.xo.vm_disk` | Disk identified by its name, not a controller and unit number; grow only |
| `vmware_guest_network` | `vates.xo.vm_nic` | Interface identified by its network, and its MAC when there are several |
| `vmware_guest_info`, `vmware_vm_info`, `vmware.vmware.vm_info` and other `*_info` | `vates.xo.info` | One module for every object type: `type: vms`, `hosts`, `srs`, `networks`... |
| `vmware.vmware.esxi_maintenance_mode`, `vmware_host_powerstate` | `vates.xo.host` | `state: disabled / enabled / rebooted / halted`, `evacuate` |
| `vmware_portgroup`, `vmware_dvs_portgroup`, `vmware_vswitch` | `vates.xo.network` | VLAN (`vlan` + `pif`), bond (`bond_pifs`) or internal network |
| `vmware_datastore`, `vmware_host_datastore` | `vates.xo.sr` | Created from the driver `type` and its `device_config` |
| `vsphere_copy` (ISO to a datastore) | `vates.xo.iso` | XO downloads the ISO from an HTTP(S) URL into an ISO SR (XO 6.11+) |
| `hardware.nested_virt` of `vmware_guest` | `nested_virt` of `vates.xo.vm` | XCP-ng 8.3 |
| `vmware_local_user_manager` | `vates.xo.user`, `vates.xo.group` | XO users and groups |
| `vmware_local_role_manager`, `vmware_object_role_permission` | `vates.xo.acl_role` | RBAC roles: privileges, users and groups |
| `vmware.vmware.vms` inventory | `vates.xo.xo` inventory | Groups by power state, pool, host and tag; `ansible_host` is the guest address |

Power states:

| `vmware_guest` / `vm_powerstate` | `vates.xo.vm_powerstate` |
|---|---|
| `powered-on` | `state: running` |
| `shutdown-guest` | `state: halted` (clean, needs the guest tools) |
| `powered-off` | `state: halted`, `force: true` |
| `reboot-guest` | `state: rebooted` (clean, needs the guest tools) |
| `restarted` | `state: rebooted`, `force: true` |
| `suspended` | `state: suspended` |
| — | `state: paused` |

## The same VM, both ways

```yaml
- community.vmware.vmware_guest:
    datacenter: DC01
    cluster: Cluster01
    folder: /DC01/vm/web
    name: web01
    template: debian12-template
    state: poweredon
    hardware:
      num_cpus: 2
      memory_mb: 4096
    disk:
      - size_gb: 20
        datastore: datastore1
    networks:
      - name: VM Network
    wait_for_ip_address: true
```

```yaml
- vates.xo.vm:
    name: web01                 # unique name, no datacenter or folder
    template: debian12-template
    tags: [web]                 # instead of the folder
    cpus: 2
    memory: 4GiB                # units instead of memory_mb
    disks:
      - userdevice: '0'         # the template disk at position 0, grown to 20 GiB
        size: 20GiB
    networks:
      - network: VM Network
- vates.xo.vm_powerstate:
    name: web01
    state: running
    wait_for_ip: true
```

## Habits that change

- **Names are global.** There is no datacenter or folder to scope a name: modules look objects up by their exact
  name in all of XO and fail when two match. Keep names unique, or pass `uuid`.
- **Sizes have units.** `memory: 4GiB`, `size: 20GiB` instead of `memory_mb` and `size_gb`. `cpus` and
  `cores_per_socket` replace `num_cpus` and `num_cpu_cores_per_socket`.
- **Power is separate.** `vates.xo.vm` does not start the VM, except `boot: true` at creation; use
  `vates.xo.vm_powerstate`.
- **Changes a running VM refuses fail.** More vCPUs than the VM maximum, or some memory changes, need the VM
  halted. Like `vmware.vmware.vm`, the module fails unless `allow_power_cycling: true`; it then shuts the VM down
  cleanly when the guest tools run (VMware does a hard power off), applies the change and starts it again.
- **Customization is cloud-init.** Put cloud-init in your templates (cloudbase-init for Windows). The module
  writes `cloud_config` and `network_config` to a config drive read at first boot, and can remove that drive
  once the VM booted (`destroy_cloud_config_drive`). On Windows, generalize the template with sysprep and install
  cloudbase-init in it: there is no per-VM `unattend.xml` like a customization spec. XO writes the drive in the
  NoCloud (`cidata`) and OpenStack layouts, and a string `cloud_config` goes as is, for example a
  `#ps1_sysnative` PowerShell script.
- **Installing from an ISO or PXE** uses a template without disk ("Other install media") with `install_iso` or
  `install_network`, plus `disks`.
- **Disks and NICs are found by name and network**, not by controller, bus or unit number.
- **The guest tools matter as much as VMware Tools.** Without them: no IP address in XO, no clean shutdown or
  reboot. Without the PV drivers, a disk added to a running VM is only connected at the next boot (the module
  warns about it).
- **Check mode and `--diff` work on every module.** Lists such as `tags` replace the current value.

## Not available yet

These exist in XO but not in its REST API yet (XO 6.11), so the collection cannot manage them: VM boot order,
inserting or ejecting an ISO of an SR after creation, PCI passthrough, renaming SRs, networks, hosts or pools,
the pool default SR and HA, the IP configuration of other interfaces than the management one, resource sets.

Backups are not a vSphere feature, but XO has them: `vates.xo.backup_job` manages backup jobs and their schedules
(XO 6.11+), `vates.xo.backup_repository` their destinations.

## Next steps

- [Getting started](getting-started.md): a complete first playbook.
- [Architecture](architecture.md): how the collection talks to Xen Orchestra.
