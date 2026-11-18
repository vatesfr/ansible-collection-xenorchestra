#!/usr/bin/python
# Copyright (c) 2026 Vates
# GNU General Public License v3.0+ (see LICENSE or https://www.gnu.org/licenses/gpl-3.0.txt)

from __future__ import absolute_import, division, print_function

__metaclass__ = type

DOCUMENTATION = r'''
module: vm_snapshot
short_description: Create, delete or revert to a snapshot of a Xen Orchestra VM
description:
  - Snapshots are identified by name among the VM snapshots.
version_added: 0.1.0
author: Vates (@vatesfr)
extends_documentation_fragment: vates.xo.xo
options:
  vm:
    description: VM name or id.
    type: str
    required: true
  name:
    description: Snapshot name_label, unique per VM.
    type: str
    required: true
  state:
    description: V(reverted) reverts the VM to the snapshot and always reports a change.
    type: str
    choices: [present, absent, reverted]
    default: present
'''

EXAMPLES = r'''
- name: Snapshot before upgrade
  vates.xo.vm_snapshot:
    vm: web01
    name: before-upgrade

- name: Roll back
  vates.xo.vm_snapshot:
    vm: web01
    name: before-upgrade
    state: reverted
'''

RETURN = r'''
snapshot:
  description: The snapshot, absent when deleted.
  returned: state is present or reverted
  type: dict
'''

from ansible_collections.vates.xo.plugins.module_utils.xo import XOError, XOModule


def main():
    module = XOModule(dict(
        vm=dict(type='str', required=True),
        name=dict(type='str', required=True),
        state=dict(type='str', default='present', choices=['present', 'absent', 'reverted']),
    ))
    p = module.params
    xo = module.xo

    def run():
        vm = xo.get('/vms/' + xo.resolve('vms', p['vm']))
        found = [s for s in (xo.get('/vm-snapshots/' + i) for i in vm.get('snapshots', []))
                 if s['name_label'] == p['name']]
        if len(found) > 1:
            raise XOError('%d snapshots named %r on this VM' % (len(found), p['name']))
        snap = found[0] if found else None
        if p['state'] == 'absent':
            if snap and not module.check_mode:
                xo.request('DELETE', '/vm-snapshots/' + snap['id'])
            module.exit_json(changed=bool(snap))
        if p['state'] == 'reverted':
            if snap is None:
                raise XOError('snapshot %r not found' % p['name'])
            if not module.check_mode:
                xo.action('/vms/%s/actions/revert_snapshot' % vm['id'], dict(snapshotId=snap['id']))
            module.exit_json(changed=True, snapshot=snap)
        if snap:
            module.exit_json(changed=False, snapshot=snap)
        if module.check_mode:
            module.exit_json(changed=True)
        result = xo.action('/vms/%s/actions/snapshot' % vm['id'], dict(name_label=p['name']))
        snap_id = result['id'] if isinstance(result, dict) else result
        module.exit_json(changed=True, snapshot=xo.get('/vm-snapshots/' + snap_id))

    module.run(run)


if __name__ == '__main__':
    main()
