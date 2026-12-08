# Getting started

[README](../README.md) · **Getting started** · [Coming from VMware](coming-from-vmware.md) ·
[Architecture](architecture.md) · [Synchronous and asynchronous calls](sync-async.md)

> [!CAUTION]
> This repo is not production ready yet, and is not supported by Vates VMS subscription.

This page creates a VM from a template with a few options, starts it, waits for its IP address, configures it
with Ansible and deletes it.

```mermaid
flowchart LR
    A["vates.xo.vm<br/>create from template"] --> B["vates.xo.vm_powerstate<br/>running + wait_for_ip"]
    B --> C["add_host<br/>ansible_host = IP"] --> D["configure the guest<br/>(SSH, any role)"]
    D --> E["vates.xo.vm<br/>state: absent"]
```

## What you need

- **Xen Orchestra** (XOA or XO from sources) with its REST API (`/rest/v0`), managing an XCP-ng pool.
  XO 6.11 or later (REST API 0.43) is needed for backup jobs, ISO import and the host management interface; the
  rest also works with REST API 0.41. The collection is tested on XCP-ng 8.3.
- **The Ansible controller** (where `ansible-playbook` runs): ansible-core 2.16 or later, Python 3.10 or later.
  Modules talk to XO from the controller, nothing is installed on the hypervisors or the guests.
- **A template** to clone. To get the VM address back, the template needs the guest tools
  (`xe-guest-utilities` on Linux, the XCP-ng Windows PV tools on Windows). To configure the guest at first boot,
  it needs cloud-init (cloudbase-init on Windows).

## Install

```sh
ansible-galaxy collection install git+https://github.com/vatesfr/ansible-collection-xenorchestra.git
# the generated XO Python SDK is not on PyPI yet: install it in the Python that runs Ansible
python3 -m pip install "xenorchestra-python-sdk @ git+https://github.com/vatesfr/xenorchestra-generated-sdk.git#subdirectory=sdk/python"
```

`ansible --version` shows which Python runs Ansible (`python version` line).

## Connect to Xen Orchestra

Create an authentication token in XO (your user page, *Authentication tokens*), then:

```sh
export XO_URL=https://xo.example.org
export XO_TOKEN=...
# export XO_VALIDATE_CERTS=false   # only for a self-signed XO certificate
ansible localhost -m vates.xo.info -a 'type=pools fields=id,name_label'
```

`XO_USERNAME` / `XO_PASSWORD` work too, instead of `XO_TOKEN`. The same options exist on every module
(`url`, `token`, `username`, `password`, `validate_certs`, `timeout`).

Find the names the playbook needs:

```sh
ansible localhost -m vates.xo.info -a 'type=vm-templates fields=name_label'
ansible localhost -m vates.xo.info -a 'type=srs fields=name_label,SR_type'
ansible localhost -m vates.xo.info -a 'type=networks fields=name_label'
```

Objects are found by their **exact** name, or by uuid. Two objects with the same name make the module fail:
use the uuid then.

## A first VM

`first-vm.yml`:

```yaml
- name: A first VM on XCP-ng
  hosts: localhost
  gather_facts: false
  module_defaults:
    group/vates.xo.xo:            # connection options for every vates.xo module
      url: "{{ lookup('env', 'XO_URL') }}"
      token: "{{ lookup('env', 'XO_TOKEN') }}"
  tasks:
    - name: Create the VM
      vates.xo.vm:
        name: web01
        template: Debian 12 Cloud          # your template with cloud-init and the guest tools
        description: First VM managed by Ansible
        cpus: 2
        memory: 2GiB
        tags: [web, demo]
        disks:
          - userdevice: '0'                # the template system disk...
            size: 20GiB                    # ...grown to 20 GiB
          - name: web01-data               # a new data disk
            size: 10GiB
            sr: Local storage
        networks:
          - network: Pool-wide network associated with eth0
        cloud_config:                      # cloud-init user-data, rendered as #cloud-config
          hostname: web01
          users:
            - name: ansible
              sudo: ALL=(ALL) NOPASSWD:ALL
              shell: /bin/bash
              ssh_authorized_keys: ["{{ lookup('file', '~/.ssh/id_ed25519.pub') }}"]
        network_config:                    # cloud-init network-config
          version: 2
          ethernets:
            eth0: {dhcp4: true}

    - name: Start it and wait for its IPv4 address
      vates.xo.vm_powerstate:
        name: web01
        state: running
        wait_for_ip: true
        ip_version: ipv4
      register: web01

    - name: Add it to the play
      ansible.builtin.add_host:
        name: web01
        ansible_host: "{{ web01.ip }}"
        ansible_user: ansible

- name: Configure the guest
  hosts: web01
  gather_facts: false
  tasks:
    - ansible.builtin.wait_for_connection:
    - ansible.builtin.setup:
    - ansible.builtin.debug:
        msg: "{{ ansible_distribution }} {{ ansible_distribution_version }} on {{ ansible_host }}"
```

Preview, then run:

```sh
ansible-playbook first-vm.yml --check --diff   # shows what would change, writes nothing
ansible-playbook first-vm.yml
ansible-playbook first-vm.yml                  # again: nothing changes, the modules are idempotent
```

What the options do:

| Option | Effect |
|---|---|
| `template` | Template name or uuid. A default XCP-ng template (OS profile without disk) gets the disks it describes, like in the XO web UI |
| `cpus`, `memory` | `memory` takes a unit: `512MiB`, `2GiB` |
| `disks[].userdevice` | Changes the template disk at that position (grow only); without it, a new disk is added |
| `networks` | Interfaces at creation, they replace the template ones; add or change them later with `vates.xo.vm_nic` |
| `cloud_config`, `network_config` | Written to a config drive read by cloud-init at first boot; a dict or a string |
| `wait_for_ip` | Waits until the guest tools report an address; `ip_network: 10.0.0.0/8` waits for one in that network |

## A static IP address

cloud-init sets it at first boot from `network_config`: XO and XCP-ng do not assign addresses. Recent Debian and
Ubuntu cloud images name the first Xen interface `enX0` (`ip -br link` in a VM of the template tells):

```yaml
        network_config:
          version: 2
          ethernets:
            enX0:
              addresses: [192.168.1.15/24]
              routes: [{to: default, via: 192.168.1.1}]
              nameservers: {addresses: [192.168.1.1, 9.9.9.9]}
```

cloud-init writes it in the guest's own format (netplan, `/etc/network/interfaces.d` with ifupdown...). Wait for
that address with `ip_network: 192.168.1.15/32` in `vates.xo.vm_powerstate`. To find the interface whatever its
name, give it a `mac` in `networks` and replace `enX0:` with a name of your choice and `match: {macaddress: ...}`.

## Change it

Change `cpus: 2` to `cpus: 4` and run again. If the VM can take it live, the module applies it. If it cannot
(more vCPUs than the VM maximum, a memory change outside its limits), the module fails and says why: halt the VM
first with `vates.xo.vm_powerstate`, or let the module do it:

```yaml
    - vates.xo.vm:
        name: web01
        cpus: 4
        allow_power_cycling: true      # shut down, apply, start again (power_cycled: true in the result)
```

`networks` and `disks` of `vates.xo.vm` only apply at creation, the module warns when an existing VM lacks some
of them. Add interfaces and disks later with their own modules, which find them by network and by name (and
hot-plug them on a running VM):

```yaml
    - vates.xo.vm_nic: {vm: web01, network: "{{ item }}"}
      loop: [Heartbeat, Storage]
    - vates.xo.vm_disk: {vm: web01, name: web01-logs, size: 5GiB}
```

Take a snapshot before a risky change, revert if needed:

```yaml
    - vates.xo.vm_snapshot: {vm: web01, name: before-upgrade}
    # ...
    - vates.xo.vm_snapshot: {vm: web01, name: before-upgrade, state: reverted}
```

## Delete it

```yaml
    - vates.xo.vm:
        name: web01
        state: absent       # stops the VM if needed, deletes it with its disks and snapshots
```

## Use XO as a dynamic inventory

`xo.yml` (the file name must end with `xo.yml` or `xo.yaml`):

```yaml
plugin: vates.xo.xo
url: https://xo.example.org
filter: power_state:Running
keyed_groups:
  - key: xo_os_version.distro | default('unknown')
    prefix: os
```

```sh
ansible-inventory -i xo.yml --graph     # groups xo_running, xo_tag_web, xo_pool_<pool>, os_debian...
ansible -i xo.yml xo_tag_web -m ping    # ansible_host is the guest address reported by the tools
```

## Back up the VM

With XO 6.11 or later and an XO admin account, a nightly incremental backup of every VM tagged `web`, keeping 7:

```yaml
    - vates.xo.backup_repository:
        name: nas
        location: nfs://nas.example.org:/export/xo
    - vates.xo.backup_job:
        name: web nightly
        mode: delta
        vms: {type: VM, tags: {__and: [[web]]}}   # smart mode: every VM with the tag, now and later
        remotes: [nas]
        settings: {reportWhen: failure}
        schedules:
          - {name: nightly, cron: 0 2 * * *, timezone: Europe/Paris, settings: {exportRetention: 7}}
```

## Next steps

- [Coming from VMware](coming-from-vmware.md): the vSphere modules and habits, and their equivalents here.
- [Architecture](architecture.md): how modules talk to XO, why they wait after a write.
- [Synchronous and asynchronous calls](sync-async.md): which operations are followed as XO tasks, and the
  `timeout` option for long ones.
- Module documentation: `ansible-doc vates.xo.vm`, `ansible-doc -l vates.xo`.
