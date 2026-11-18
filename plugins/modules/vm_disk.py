#!/usr/bin/python
# Copyright (c) 2026 Vates
# GNU General Public License v3.0+ (see LICENSE or https://www.gnu.org/licenses/gpl-3.0.txt)

from __future__ import absolute_import, division, print_function

__metaclass__ = type

DOCUMENTATION = r'''
module: vm_disk
short_description: Add, grow or remove a disk of a Xen Orchestra VM
description:
  - The disk is identified by its VDI name among the VM disks.
  - Creating a disk creates the VDI and attaches it (hot-plugged when the VM runs).
  - Disks can only grow, shrinking fails.
version_added: 0.1.0
author: Vates (@vatesfr)
extends_documentation_fragment: vates.xo.xo
options:
  vm:
    description: VM name or id.
    type: str
    required: true
  name:
    description: VDI name_label, unique among the VM disks.
    type: str
    required: true
  size:
    description: Size, in bytes or with a unit (V(20GiB)). Required to create.
    type: str
  sr:
    description: SR name or id for a new disk. Defaults to the pool default SR.
    type: str
  bootable:
    description: Mark a new disk bootable.
    type: bool
    default: false
  state:
    description: V(absent) detaches and destroys the VDI.
    type: str
    choices: [present, absent]
    default: present
'''

EXAMPLES = r'''
- name: 50 GiB data disk
  vates.xo.vm_disk:
    vm: web01
    name: web01-data
    size: 50GiB
    sr: Local storage
'''

RETURN = r'''
vdi:
  description: The VDI.
  returned: state=present
  type: dict
attached:
  description:
    - For a disk added to a running VM, whether it was hot-plugged. V(false) means the guest has no PV drivers,
      the disk is connected at the next boot. V(null) when the VM is not running.
  returned: when a disk is created
  type: bool
'''

from ansible_collections.vates.xo.plugins.module_utils.xo import XOError, XOModule, size as to_bytes


def main():
    module = XOModule(dict(
        vm=dict(type='str', required=True),
        name=dict(type='str', required=True),
        size=dict(type='str'),
        sr=dict(type='str'),
        bootable=dict(type='bool', default=False),
        state=dict(type='str', default='present', choices=['present', 'absent']),
    ))
    p = module.params
    xo = module.xo
    size = to_bytes(p['size'])

    def run():
        vm = xo.get('/vms/' + xo.resolve('vms', p['vm']))
        disks = []  # (vbd, vdi)
        for vbd in (xo.get('/vbds/' + i) for i in vm.get('$VBDs', [])):
            if not vbd.get('is_cd_drive') and vbd.get('VDI'):
                vdi = xo.get('/vdis/' + vbd['VDI'], ok_404=True)
                if vdi and vdi['name_label'] == p['name']:
                    disks.append((vbd, vdi))
        if len(disks) > 1:
            raise XOError('%d disks named %r on this VM' % (len(disks), p['name']))
        vbd, vdi = disks[0] if disks else (None, None)

        if p['state'] == 'absent':
            if vdi and not module.check_mode:
                if vbd.get('attached'):
                    xo.action('/vbds/%s/actions/disconnect' % vbd['id'])
                xo.request('DELETE', '/vdis/' + vdi['id'])
            module.exit_json(changed=bool(vdi))

        if vdi:
            if size is None or size == vdi['size']:
                module.exit_json(changed=False, vdi=vdi)
            if size < vdi['size']:
                raise XOError('disk %r is %s bytes, cannot shrink it to %s' % (p['name'], vdi['size'], size))
            diff = dict(before=dict(size=vdi['size']), after=dict(size=size))
            if not module.check_mode:
                vdi = xo.patch('vdis', vdi['id'], dict(size=size))
            module.exit_json(changed=True, vdi=vdi, diff=diff)

        if size is None:
            raise XOError('size is required to create disk %r' % p['name'])
        sr = xo.resolve('srs', p['sr']) if p['sr'] else xo.get('/pools/' + vm['$pool']).get('default_SR')
        if not sr:
            raise XOError('no sr given and the pool has no default SR')
        if module.check_mode:
            module.exit_json(changed=True)
        vdi_id = xo.request('POST', '/vdis', body=dict(srId=sr, virtual_size=size, name_label=p['name']))['id']
        # POST /vdis answers before XO's object cache knows the VDI, POST /vbds would not find it
        if not xo.wait(lambda: xo.get('/vdis/' + vdi_id, ok_404=True), timeout=30, delay=1):
            raise XOError('VDI %s created but not visible in XO after 30s' % vdi_id)
        vbd = dict(VM=vm['id'], VDI=vdi_id, bootable=p['bootable'], mode='RW', type='Disk')
        vbd_id = xo.request('POST', '/vbds', body=vbd)['id']
        attached = None
        if vm['power_state'] == 'Running':
            # XO creates the VBD then tries a hot-plug and only logs it when XAPI refuses (no PV drivers)
            def plugged():
                return (xo.get('/vbds/' + vbd_id, ok_404=True) or {}).get('attached')
            attached = bool(xo.wait(plugged, timeout=15, delay=1))
            if not attached:
                module.warn('disk %r is attached to the VM but could not be hot-plugged (the guest needs its PV '
                            'drivers), it will be connected at the next boot' % p['name'])
        module.exit_json(changed=True, vdi=xo.get('/vdis/' + vdi_id), attached=attached)

    module.run(run)


if __name__ == '__main__':
    main()
