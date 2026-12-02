# vates.xo — Ansible collection for Xen Orchestra

> [!CAUTION]
> This repo is not production ready yet, and is not supported by Vates VMS subscription.

Manage XCP-ng VMs and infrastructure through the Xen Orchestra REST API (`/rest/v0`),
using the generated [Python SDK](https://github.com/vatesfr/xenorchestra-generated-sdk/tree/main/sdk/python).

| Plugin | Purpose |
|---|---|
| `info` | List any REST collection (vms, vm-templates, hosts, pools, srs, vdis, networks, pifs, tasks...) |
| `vm` | Create from template (fast/full clone, new or resized template disks, NICs, ISO or PXE install, cloud-init, boot), update CPU/memory/topology/tags/HA/VGA/secure boot/nested virtualization/blocked operations/xenstore with opt-in power cycling, delete |
| `vm_powerstate` | running / halted / suspended / paused / rebooted, `force`, `wait_for_ip` (IPv4/IPv6, `ip_network` CIDR), waits for the guest agent before clean operations |
| `vm_snapshot` | present / absent / reverted |
| `vm_disk` | Add, grow, remove a VM disk (hot-plug) |
| `vm_nic` | Add, update (locking, rate limit, allowed IPs), remove a VIF |
| `network` | VLAN, bonded or internal network |
| `sr` | Create (any driver from `device_config`), forget, destroy |
| `iso` | Import an ISO from an HTTP(S) URL into an ISO SR, delete it (XO 6.11+) |
| `host` | Enable, disable/evacuate, reboot, shutdown, restart toolstack, move the management interface (XO 6.11+), tags |
| `pool` | Rolling reboot, rolling update, tags |
| `server` | Connect a pool to XO |
| `user`, `group` | XO users and groups |
| `acl_role` | RBAC roles: privileges (resource, action, allow/deny, selector), users and groups |
| `backup_repository` | Backup remotes (NFS, SMB, S3, local) |
| `backup_job` | VM (full/delta), metadata and mirror backup jobs with their schedules and retention (XO 6.11+, admin) |
| inventory `xo` | VMs grouped by pool, host, power state and tag |

## Documentation

- [Getting started](docs/getting-started.md): install, connect, a first VM with a few options, the inventory
- [Coming from VMware](docs/coming-from-vmware.md): vSphere concepts, modules and habits, and their equivalents
- [Architecture](docs/architecture.md): components, request flow, XO object cache, design rules
- [Synchronous and asynchronous calls](docs/sync-async.md): which actions are followed as XO tasks and why

## Requirements

Xen Orchestra 6.11 or later (REST API 0.43) for `backup_job`, `iso` and `host.management_pif`; the other modules
also work with REST API 0.41. Ansible 2.16 or later and Python 3.10 or later on the controller.

## Install

```sh
ansible-galaxy collection install git+https://github.com/vatesfr/ansible-collection-xenorchestra.git
pip install -r requirements.txt   # the XO Python SDK, not on PyPI yet, pinned to its XO 6.11 version
```

## Use

A complete walk-through is in [Getting started](docs/getting-started.md).

```yaml
- hosts: localhost
  module_defaults:
    group/vates.xo.xo:
      url: https://xo.example.org
      token: "{{ lookup('env', 'XO_TOKEN') }}"
  tasks:
    - vates.xo.vm:
        name: web01
        template: Debian 12 Cloud
        cpus: 2
        memory: 4GiB
        networks: [{network: Pool-wide network associated with eth0}]
        cloud_config:
          hostname: web01
          ssh_authorized_keys: ["{{ lookup('file', '~/.ssh/id_ed25519.pub') }}"]
        network_config: {version: 2, ethernets: {eth0: {dhcp4: true}}}
    - vates.xo.vm_powerstate:
        name: web01
        state: running
        wait_for_ip: true
```

Connection options also come from `XO_URL`, `XO_TOKEN`, `XO_USERNAME`/`XO_PASSWORD`, `XO_VALIDATE_CERTS`.

## Not covered yet (missing in XO REST v0)

Boot order, inserting an ISO after creation, PIF IP configuration (only moving the management IP exists),
renaming SR/network/host/pool, pool default SR, HA. See [Coming from VMware](docs/coming-from-vmware.md#not-available-yet).

## Tests

```sh
# unit (from the directory containing ansible_collections/)
python -m pytest ansible_collections/vates/xo/tests/unit
# sanity (from the collection directory)
ansible-test sanity --venv
# integration against a real XO + XCP-ng host
XO_URL=... XO_USERNAME=... XO_PASSWORD=... XO_VALIDATE_CERTS=false \
  ansible-playbook tests/integration/playbook.yml -e xcp_host=<ip> -e xcp_password=<pw> [-e spare_disk=/dev/sdb]
# modules that only need XO (users, RBAC, backup jobs), no hypervisor
ansible-playbook tests/integration/xo-only.yml
```
