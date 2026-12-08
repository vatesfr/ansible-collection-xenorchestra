#!/usr/bin/python
# Copyright (c) 2026 Vates
# GNU General Public License v3.0+ (see LICENSE or https://www.gnu.org/licenses/gpl-3.0.txt)

from __future__ import absolute_import, division, print_function

__metaclass__ = type

DOCUMENTATION = r'''
module: vm
short_description: Create, update or delete a Xen Orchestra VM
description:
  - Creates a VM from a template (with disks, network interfaces and cloud-init), updates its settings, or deletes it.
  - The VM is identified by its exact O(name), or by O(uuid).
  - Power state is managed by M(vates.xo.vm_powerstate); disks and interfaces of an existing VM by
    M(vates.xo.vm_disk) and M(vates.xo.vm_nic).
version_added: 0.1.0
author: Vates (@vatesfr)
extends_documentation_fragment: vates.xo.xo
options:
  name:
    description: VM name_label. With O(uuid), renames the VM.
    type: str
  uuid:
    description: VM id.
    type: str
  state:
    description: V(absent) hard-stops a running VM, then deletes it with its disks and snapshots.
    type: str
    choices: [present, absent]
    default: present
  template:
    description: Template name or id, required to create the VM.
    type: str
  pool:
    description: Pool name or id where the VM is created. Defaults to the template pool.
    type: str
  description:
    description: VM description.
    type: str
  cpus:
    description: Number of vCPUs.
    type: int
  memory:
    description: Memory size, in bytes or with a unit (V(4GiB), V(512MiB)).
    type: str
  tags:
    description: Tags of the VM, the list replaces the current tags.
    type: list
    elements: str
  auto_poweron:
    description: Start the VM when its host boots.
    type: bool
  high_availability:
    description: HA restart priority, V('') disables HA.
    type: str
    choices: ['', best-effort, restart]
  affinity_host:
    description: Host name or id the VM prefers to start on, V('') removes the affinity.
    type: str
  cores_per_socket:
    description: vCPU topology, must divide O(cpus). Applied when the VM is halted.
    type: int
  secure_boot:
    description: UEFI secure boot (needs O(boot_firmware=uefi) and the pool secure boot certificates).
    type: bool
  vga:
    description: Emulated graphics card.
    type: str
    choices: [std, cirrus]
  videoram:
    description: Video memory in MiB, with O(vga=std).
    type: int
    choices: [1, 2, 4, 8, 16]
  nested_virt:
    description:
      - Expose the virtualization extensions to the guest (nested virtualization), applied at the next boot.
      - XCP-ng 8.3 or later, XO only reads the older setting back on 8.2.
    type: bool
  start_delay:
    description: Seconds to wait after starting this VM before starting the next one when the host boots.
    type: int
  blocked_operations:
    description:
      - XAPI operations refused on this VM, for example V(destroy) to protect it from deletion, V(clean_shutdown),
        V(migrate_send). The list replaces the current blocked operations.
      - With V(destroy) blocked, O(state=absent) fails until it is unblocked.
    type: list
    elements: str
  allow_power_cycling:
    description:
      - Some changes cannot be applied to a running VM - more vCPUs than its maximum, more memory than its static
        maximum. Without this option the module fails and tells which change needs the VM halted.
      - With it, the module shuts the VM down (clean with the guest agent, hard otherwise), applies the changes
        and starts it again. The result has RV(power_cycled=true).
    type: bool
    default: false
  xenstore_data:
    description:
      - Keys under C(vm-data/) in the VM xenstore, readable by the guest (C(xenstore-read vm-data/key)).
        Give keys without the C(vm-data/) prefix. The dict replaces the current C(vm-data/) keys, except
        C(mmio-hole-size) that XAPI writes itself.
    type: dict
  boot_firmware:
    description: Firmware at creation.
    type: str
    choices: [bios, uefi]
  disks:
    description:
      - Disks at creation. Ignored when the VM exists, with a warning for the new disks it does not have. Use
        M(vates.xo.vm_disk) then.
      - Without O(disks[].userdevice), a new disk is added and template disks are kept.
      - Default templates only describe their disks (for example a 10 GiB system disk), they are created too,
        like in the XO web UI.
      - With O(disks[].userdevice), the template disk at that position is resized, renamed, moved to O(disks[].sr)
        or removed (O(disks[].state=absent)).
    type: list
    elements: dict
    suboptions:
      name:
        description: VDI name, required for a new disk.
        type: str
      size:
        description: Size, in bytes or with a unit, required for a new disk. A template disk can only grow.
        type: str
      sr:
        description: SR name or id. Defaults to the pool default SR, or the template disk SR.
        type: str
      userdevice:
        description: Position of a template disk (V(0) is usually the system disk).
        type: str
      state:
        description: V(absent) removes the template disk at O(disks[].userdevice).
        type: str
        choices: [present, absent]
        default: present
  clone_type:
    description:
      - V(fast) clones the template disks copy-on-write, V(full) copies them (slower, independent of the template).
    type: str
    choices: [fast, full]
  install_iso:
    description:
      - ISO (VDI name or id) inserted in the CD drive and booted first, for templates without disks such as
        V(Other install media). Mutually exclusive with O(install_network).
    type: str
  install_network:
    description: Boot from the network (PXE) first, for templates without disks.
    type: bool
    default: false
  networks:
    description:
      - Network interfaces at creation, in order from device 0, they replace the template ones.
      - Ignored when the VM exists, with a warning for the networks it has no interface on. Add or remove
        interfaces with M(vates.xo.vm_nic).
      - 'Networks are exclusive: without O(networks), the VM is created without any network interface, even when the
        template has some.'
    type: list
    elements: dict
    suboptions:
      network:
        description: Network name or id.
        type: str
        required: true
      mac:
        description: MAC address, random when omitted.
        type: str
  cloud_config:
    description:
      - cloud-init user-data written to a config drive at creation, ignored when the VM exists.
      - A dict is rendered as a C(#cloud-config) document, a string is used as is (C(#cloud-config) or C(#!) script).
      - Use Jinja to template it, XO C({name}) patterns are only expanded by the web UI.
      - The VM needs at least one disk (from the template or O(disks)) to hold the drive.
    type: raw
  network_config:
    description:
      - cloud-init network-config (version 1 or 2) at creation, as a dict or a YAML string. Requires O(cloud_config).
    type: raw
  boot:
    description: Start the VM right after creating it.
    type: bool
    default: false
  destroy_cloud_config_drive:
    description:
      - Delete the cloud-init config drive once the guest has read it. Requires O(boot).
      - XO does it in the background. It waits for the guest agent (10 minutes at most), then 5 more minutes.
      - With O(cores_per_socket), O(vga), O(videoram), O(xenstore_data) or O(nested_virt) the module starts the VM
        itself once they are set, then waits the same way and deletes the drive. The task takes 5 to 15 minutes more.
    type: bool
    default: false
'''

EXAMPLES = r'''
- name: Debian VM with cloud-init
  vates.xo.vm:
    name: web01
    template: Debian 12 Cloud
    cpus: 2
    memory: 4GiB
    tags: [web, prod]
    disks:
      - name: web01-data
        size: 20GiB
        sr: Local storage
    networks:
      - network: Pool-wide network associated with eth0
    cloud_config:
      hostname: web01
      users:
        - name: ansible
          sudo: ALL=(ALL) NOPASSWD:ALL
          ssh_authorized_keys: ["{{ lookup('file', '~/.ssh/id_ed25519.pub') }}"]
    network_config:
      version: 2
      ethernets:
        eth0: {dhcp4: true}
    boot: true
    destroy_cloud_config_drive: true

- name: Install from an ISO on a template without disks
  vates.xo.vm:
    name: win11
    template: Windows 11
    boot_firmware: uefi
    clone_type: full
    install_iso: Win11_24H2.iso
    disks:
      - name: win11-system
        size: 64GiB
    boot: true

- name: Grow the template system disk, drop its second disk
  vates.xo.vm:
    name: db01
    template: Debian 12 Cloud
    disks:
      - {userdevice: '0', size: 40GiB}
      - {userdevice: '1', state: absent}

- name: Protect a VM from deletion, 2 sockets x 2 cores, data for the guest
  vates.xo.vm:
    name: db01
    cpus: 4
    cores_per_socket: 2
    blocked_operations: [destroy]
    xenstore_data:
      role: database

- name: Delete it
  vates.xo.vm:
    name: web01
    state: absent
'''

RETURN = r'''
vm:
  description: The VM, absent when deleted.
  returned: state=present
  type: dict
changes:
  description: Properties sent to XO to update the VM.
  returned: when the VM is updated
  type: dict
power_cycled:
  description: Whether the VM was halted and started again to apply the changes.
  returned: when the VM is updated
  type: bool
'''

import json
import time

from ansible_collections.vates.xo.plugins.module_utils.xo import POWER_STATES, XOError, XOModule, changes as get_changes, is_uuid, normalize_mac, size


def main():
    module = XOModule(dict(
        name=dict(type='str'),
        uuid=dict(type='str'),
        state=dict(type='str', default='present', choices=['present', 'absent']),
        template=dict(type='str'),
        pool=dict(type='str'),
        description=dict(type='str'),
        cpus=dict(type='int'),
        memory=dict(type='str'),
        tags=dict(type='list', elements='str'),
        auto_poweron=dict(type='bool'),
        high_availability=dict(type='str', choices=['', 'best-effort', 'restart']),
        affinity_host=dict(type='str'),
        cores_per_socket=dict(type='int'),
        secure_boot=dict(type='bool'),
        vga=dict(type='str', choices=['std', 'cirrus']),
        videoram=dict(type='int', choices=[1, 2, 4, 8, 16]),
        start_delay=dict(type='int'),
        nested_virt=dict(type='bool'),
        blocked_operations=dict(type='list', elements='str'),
        xenstore_data=dict(type='dict'),
        allow_power_cycling=dict(type='bool', default=False),
        boot_firmware=dict(type='str', choices=['bios', 'uefi']),
        disks=dict(type='list', elements='dict', options=dict(
            name=dict(type='str'),
            size=dict(type='str'),
            sr=dict(type='str'),
            userdevice=dict(type='str'),
            state=dict(type='str', default='present', choices=['present', 'absent']),
        )),
        clone_type=dict(type='str', choices=['fast', 'full']),
        install_iso=dict(type='str'),
        install_network=dict(type='bool', default=False),
        networks=dict(type='list', elements='dict', options=dict(
            network=dict(type='str', required=True),
            mac=dict(type='str'),
        )),
        cloud_config=dict(type='raw'),
        network_config=dict(type='raw'),
        boot=dict(type='bool', default=False),
        destroy_cloud_config_drive=dict(type='bool', default=False),
    ), required_one_of=[('name', 'uuid')], required_by={'network_config': 'cloud_config'})
    p = module.params
    xo = module.xo

    def run():
        vm = xo.find('vms', uuid=p['uuid']) if p['uuid'] else xo.find('vms', name=p['name'])
        if p['state'] == 'absent':
            return absent(vm)
        if vm is None:
            return create()
        update(vm)

    def absent(vm):
        if vm is None:
            module.exit_json(changed=False)
        if not module.check_mode:
            if POWER_STATES[vm['power_state']] != 'halted':
                xo.action('/vms/%s/actions/hard_shutdown' % vm['id'])
            xo.request('DELETE', '/vms/' + vm['id'])
        module.exit_json(changed=True, diff=dict(before=vm, after={}))

    def create():
        if p['uuid']:
            raise XOError('VM %s not found' % p['uuid'])
        if not p['template']:
            raise XOError('template is required to create VM %s' % p['name'])
        if p['destroy_cloud_config_drive'] and not p['boot']:
            raise XOError('destroy_cloud_config_drive requires boot: XO only removes the drive after the first boot')
        template = xo.find('vm-templates', uuid=p['template']) if is_uuid(p['template']) \
            else xo.find('vm-templates', name=p['template'])
        if template is None:
            raise XOError('template %s not found' % p['template'])
        pool = xo.resolve('pools', p['pool']) if p['pool'] else template['$pool']
        wanted = settings()  # validates before anything is created
        vdis = [vdi_spec(d, xo) for d in p['disks'] or []] + template_disks(template, p['disks'] or [])
        if p['cloud_config'] is not None and not template_has_disk(template, xo) \
                and not any('destroy' not in v for v in vdis):
            raise XOError('cloud-init needs a disk to hold its config drive and the VM would have none: add one '
                          'with disks')
        check_display(template, wanted)
        # the guest must boot with these, so the VM is started only once they are set
        boot_settings = [k for k in BOOT_SETTINGS if wanted.get(k) is not None]
        start_later = p['boot'] and bool(boot_settings)
        body = dict(
            name_label=p['name'],
            # default templates have an XO id "<pool>-<uuid>" that create_vm rejects, the XAPI uuid works for all
            template=template['uuid'],
            name_description=p['description'],
            cpus=p['cpus'],
            memory=size(p['memory']),
            autoPoweron=p['auto_poweron'],
            high_availability=p['high_availability'],
            affinity=xo.resolve('hosts', p['affinity_host']) if p['affinity_host'] else None,
            hvmBootFirmware=p['boot_firmware'],
            secureBoot=p['secure_boot'],
            cloud_config=render_cloud_init(p['cloud_config'], '#cloud-config'),
            network_config=render_cloud_init(p['network_config']),
            boot=(p['boot'] and not start_later) or None,
            destroy_cloud_config_vdi=p['destroy_cloud_config_drive'] or None,
            vdis=vdis or None,
            clone={'fast': True, 'full': False}.get(p['clone_type']),
            install=install_spec(p, xo),
            vifs=vif_specs(p['networks'], template, xo),
        )
        body = strip_none(body)
        if module.check_mode:
            module.exit_json(changed=True, vm=body)
        # booting waits for the VM start: follow it as a task
        result = xo.action('/pools/%s/actions/create_vm' % pool, body, sync=not body.get('boot'))
        vm_id = result['id'] if isinstance(result, dict) else result
        vm = xo.get('/vms/' + vm_id)
        # create_vm does not take tags, topology, display, blocked operations nor xenstore data
        changes = get_changes(props(vm), wanted)
        if changes:
            vm = patch_vm(xo, vm_id, patch_body(changes, props(vm)), expect=changes)
        if start_later:
            xo.action('/vms/%s/actions/start' % vm_id)
            vm = wait_power(vm_id, 'Running')
            if p['destroy_cloud_config_drive'] and p['cloud_config'] is not None:
                destroy_config_drive(vm_id)
                vm = xo.get('/vms/' + vm_id)
        module.exit_json(changed=True, vm=vm, diff=dict(before={}, after=vm))

    def destroy_config_drive(vm_id):
        """What create_vm does after booting the VM itself: once the guest agent answers (10 minutes at most), wait
        5 more minutes for cloud-init to read the drive (xen-orchestra#8219), then unplug and destroy it."""
        xo.wait(lambda: xo.get('/vms/' + vm_id).get('pvDriversDetected'), timeout=600, delay=10)
        time.sleep(300)
        try:
            for vbd in (xo.get('/vbds/' + i) for i in xo.get('/vms/' + vm_id).get('$VBDs', [])):
                vdi = vbd.get('VDI') and xo.get('/vdis/' + vbd['VDI'], ok_404=True)
                if vdi and vdi['name_label'] == CONFIG_DRIVE:
                    if vbd.get('attached'):
                        xo.action('/vbds/%s/actions/disconnect' % vbd['id'])
                    xo.request('DELETE', '/vdis/' + vdi['id'])
        except XOError as e:  # the VM is created and running, do not fail it for its drive
            module.warn('%s, remove the cloud-init config drive with vates.xo.vm_disk (name: %s, state: absent)'
                        % (e, CONFIG_DRIVE))

    def settings():
        """Desired settings under their props() names, None = not managed."""
        if p['cores_per_socket'] and p['cpus'] and p['cpus'] % p['cores_per_socket']:
            raise XOError('cores_per_socket (%s) must divide cpus (%s)' % (p['cores_per_socket'], p['cpus']))
        return dict(
            nameLabel=p['name'],
            nameDescription=p['description'],
            cpus=p['cpus'],
            memory=size(p['memory']),
            tags=p['tags'],
            autoPoweron=p['auto_poweron'],
            highAvailability=p['high_availability'],
            affinityHost=xo.resolve('hosts', p['affinity_host']) if p['affinity_host'] else None,
            coresPerSocket=p['cores_per_socket'],
            secureBoot=p['secure_boot'],
            vga=p['vga'],
            videoram=p['videoram'],
            startDelay=p['start_delay'],
            nestedVirt=p['nested_virt'],
            blockedOperations=p['blocked_operations'],
            xenStoreData=None if p['xenstore_data'] is None else dict((k, str(v)) for k, v in p['xenstore_data'].items()),
        )

    def warn_creation_only(vm):
        """networks and disks only apply at creation: say what the existing VM lacks instead of ignoring it."""
        if p['networks']:
            have = [xo.get('/vifs/' + i)['$network'] for i in vm.get('VIFs', [])]
            missing = []
            for n in p['networks']:
                network = xo.resolve('networks', n['network'])
                if network in have:
                    have.remove(network)
                else:
                    missing.append(n['network'])
            if missing:
                module.warn('networks only applies when the VM is created: it has no interface on %s, add it with '
                            'vates.xo.vm_nic' % ', '.join(missing))
        new = [d['name'] for d in p['disks'] or [] if d['userdevice'] is None and d['name']]
        if new:
            names = [d.get('name_label') for d in xo.get('/vms/%s/vdis' % vm['id'], fields='name_label')]
            missing = [n for n in new if n not in names]
            if missing:
                module.warn('disks only applies when the VM is created: it has no disk named %s, add it with '
                            'vates.xo.vm_disk' % ', '.join(missing))

    def update(vm):
        warn_creation_only(vm)
        current = props(vm)
        changes = get_changes(current, settings())
        check_display(vm, changes)
        if p['affinity_host'] == '' and current['affinityHost']:
            changes['affinityHost'] = None
        if not changes:
            module.exit_json(changed=False, vm=vm)
        diff = dict(before={k: current.get(k) for k in changes}, after=changes)
        reasons = power_cycle_reasons(vm, changes)
        if reasons and 'start' in (changes.get('blockedOperations') or []):
            raise XOError('blocking start while the VM must be power cycled would leave it halted')
        if reasons and not p['allow_power_cycling']:
            raise XOError('the VM is running and %s: halt it first or set allow_power_cycling: true'
                          % ', '.join(reasons))
        if not module.check_mode:
            if reasons:
                stop = 'clean_shutdown' if vm.get('pvDriversDetected') else 'hard_shutdown'
                xo.action('/vms/%s/actions/%s' % (vm['id'], stop), sync=stop == 'hard_shutdown')
                wait_power(vm['id'], 'Halted')
            try:
                vm = patch_vm(xo, vm['id'], patch_body(changes, current), expect=changes)
            except XOError as e:
                if not reasons:
                    raise
                # do not leave the VM down because a setting was refused
                try:
                    xo.action('/vms/%s/actions/start' % vm['id'])
                    state = 'started again with its previous settings'
                except XOError:
                    state = 'LEFT HALTED'
                raise XOError('%s (the VM was halted to apply the changes and is %s)' % (e, state))
            if reasons:
                xo.action('/vms/%s/actions/start' % vm['id'])
                vm = wait_power(vm['id'], 'Running')
        module.exit_json(changed=True, vm=vm, changes=changes, diff=diff, power_cycled=bool(reasons))

    def wait_power(vm_id, state):
        def ready():
            current = xo.get('/vms/' + vm_id)
            return current if current['power_state'] == state else None
        vm = xo.wait(ready)
        if not vm:
            raise XOError('VM %s did not reach %s within %ss' % (vm_id, state, xo.timeout))
        return vm

    module.run(run)


def template_disks(template, disks):
    """Disks a default template describes (template_info.disks) but does not have yet.

    create_vm only creates those listed in vdis, the web UI sends them all: do the same unless the user already
    addresses that userdevice.
    """
    if template.get('$VBDs'):
        return []
    given = set(d['userdevice'] for d in disks if d['userdevice'] is not None)
    return [dict(userdevice=str(d['device']), size=d['size'])
            for d in (template.get('template_info') or {}).get('disks', []) if str(d['device']) not in given]


def vif_specs(networks, template, xo):
    """create_vm vifs: the given networks on devices 0..n-1, every other template VIF destroyed.

    The REST create_vm keeps the template VIFs (the JSON-RPC vm.create drops them): a VIF on a device the template
    uses replaces it, and the template VIFs on the remaining devices get an explicit destroy. Without networks the
    template VIFs are destroyed too: networks are exclusive, no VIF declared, no VIF on the VM.
    """
    vifs = [strip_none(dict(device=str(i), network=xo.resolve('networks', n['network']), mac=normalize_mac(n['mac'])))
            for i, n in enumerate(networks or [])]
    devices = set(str(xo.get('/vifs/' + vif_id)['device']) for vif_id in template.get('VIFs') or [])
    destroys = [dict(device=d, destroy=True) for d in sorted(devices - set(v['device'] for v in vifs))]
    return vifs + destroys or None


def template_has_disk(template, xo):
    for vbd_id in template.get('$VBDs') or []:
        if not xo.get('/vbds/' + vbd_id).get('is_cd_drive'):
            return True
    return False


def vdi_spec(disk, xo):
    """create_vm vdis entry: a new disk, or a change/removal of the template disk at userdevice."""
    if disk['userdevice'] is None:
        if disk['state'] == 'absent' or not disk['name'] or not disk['size']:
            raise XOError('a new disk needs name and size, use userdevice to change or remove a template disk')
    elif disk['state'] == 'absent':
        return dict(userdevice=disk['userdevice'], destroy=True)
    return strip_none(dict(userdevice=disk['userdevice'], name_label=disk['name'], size=size(disk['size']),
                           sr=disk['sr'] and xo.resolve('srs', disk['sr'])))


def install_spec(p, xo):
    if p['install_iso'] and p['install_network']:
        raise XOError('install_iso and install_network are mutually exclusive')
    if p['install_iso']:
        return dict(method='cdrom', repository=xo.resolve('vdis', p['install_iso']))
    if p['install_network']:
        return dict(method='network', repository='')
    return None


def render_cloud_init(value, header=None):
    """cloud-init document from a dict (JSON is valid YAML) or a string kept as is."""
    if value is None or isinstance(value, str):
        return value
    if not isinstance(value, dict):
        raise XOError('cloud-init data must be a dict or a string')
    text = json.dumps(value, indent=2, sort_keys=True)
    return '%s\n%s' % (header, text) if header else text


# settings create_vm does not take and the guest sees at boot
BOOT_SETTINGS = ('coresPerSocket', 'vga', 'videoram', 'xenStoreData', 'nestedVirt')
CONFIG_DRIVE = 'XO CloudConfigDrive'  # name_label of the drive XO creates for cloud-init


def power_cycle_reasons(vm, changes):
    """Changes XAPI refuses on a running VM: they raise a static maximum."""
    if vm.get('power_state') != 'Running':
        return []
    reasons = []
    if changes.get('cpus') and changes['cpus'] > vm['CPUs'].get('max', changes['cpus']):
        reasons.append('%s vCPUs exceed its maximum of %s' % (changes['cpus'], vm['CPUs']['max']))
    static_max = (vm['memory'].get('static') or [0, None])[1]
    dynamic = vm['memory'].get('dynamic') or [None, None]
    if changes.get('memory') and static_max and changes['memory'] > static_max:
        reasons.append('%s bytes of memory exceed its static maximum of %s' % (changes['memory'], static_max))
    elif changes.get('memory') and dynamic[0] == dynamic[1] == static_max:
        # no dynamic range (the create_vm default): XO changes the static limits, XAPI wants the VM halted
        reasons.append('its memory has no dynamic range, so a memory change sets the static limits')
    return reasons


def check_display(vm, settings):
    """XO only reads vga/videoram back on HVM guests: on PV ones they would never converge."""
    asked = [k for k in ('vga', 'videoram') if settings.get(k) is not None]
    if asked and vm.get('virtualizationMode') not in (None, 'hvm'):
        raise XOError('%s only apply to HVM guests, this one is %s' % (' and '.join(asked), vm['virtualizationMode']))


# vm-data keys XAPI writes itself (at VM start), never managed by xenstore_data
XENSTORE_RESERVED = ('mmio-hole-size',)

# settings XO stores in the VM platform map
PLATFORM_SETTINGS = ('vga', 'videoram', 'secureBoot', 'nestedVirt')


def patch_vm(xo, vm_id, body, expect):
    """PATCH /vms/{id}, cores per socket on its own first when other platform settings change too.

    XO sets cores-per-socket by rewriting the whole platform map (VM.set_platform) while the other setters run in
    parallel, so the vga/videoram/secure boot of the same PATCH are lost.
    """
    body = dict(body)
    if 'coresPerSocket' in body and any(k in body for k in PLATFORM_SETTINGS):
        xo.request('PATCH', '/vms/' + vm_id, body=dict(coresPerSocket=body.pop('coresPerSocket')))
    return xo.patch('vms', vm_id, body, props, expect=expect)


def patch_body(changes, current):
    """PATCH /vms body: blocked operations and xenstore keys absent from the wanted state are removed (null)."""
    body = dict(changes)
    if 'blockedOperations' in body:
        want = set(body['blockedOperations'])
        body['blockedOperations'] = dict((op, op in want or None) for op in want | set(current['blockedOperations']))
    if 'xenStoreData' in body:
        want = body['xenStoreData']
        body['xenStoreData'] = dict((k, want.get(k)) for k in set(want) | set(current['xenStoreData']))
    return body


def props(vm):
    """VM settings under their PATCH /vms names, blocked operations as a list, xenstore without vm-data/."""
    xenstore = vm.get('xenStoreData') or {}
    return dict(
        nameLabel=vm['name_label'],
        nameDescription=vm.get('name_description'),
        cpus=vm['CPUs']['number'],
        memory=vm['memory']['dynamic'][1],  # size is the live allocation of a running VM
        tags=vm.get('tags', []),
        autoPoweron=vm.get('auto_poweron'),
        highAvailability=vm.get('high_availability'),
        affinityHost=vm.get('affinityHost'),
        coresPerSocket=vm.get('coresPerSocket'),
        secureBoot=vm.get('secureBoot'),
        vga=vm.get('vga'),
        videoram=vm.get('videoram'),
        startDelay=vm.get('startDelay'),
        nestedVirt=vm.get('isNestedVirtEnabled'),
        blockedOperations=sorted(vm.get('blockedOperations') or {}),
        xenStoreData=dict((k[len('vm-data/'):], v) for k, v in xenstore.items()
                          if k.startswith('vm-data/') and k[len('vm-data/'):] not in XENSTORE_RESERVED),
    )


def strip_none(d):
    return {k: v for k, v in d.items() if v is not None}


if __name__ == '__main__':
    main()
