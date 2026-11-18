#!/usr/bin/python
# Copyright (c) 2026 Vates
# GNU General Public License v3.0+ (see LICENSE or https://www.gnu.org/licenses/gpl-3.0.txt)

from __future__ import absolute_import, division, print_function

__metaclass__ = type

DOCUMENTATION = r'''
module: pool
short_description: Rolling reboot, rolling update and tags of an XCP-ng pool through Xen Orchestra
description:
  - Rolling operations evacuate, reboot (and patch) each host one after the other, they always report a change.
version_added: 0.1.0
author: Vates (@vatesfr)
extends_documentation_fragment: vates.xo.xo
options:
  name:
    description: Pool name_label. Mutually exclusive with O(uuid).
    type: str
  uuid:
    description: Pool id.
    type: str
  rolling_update:
    description: Install missing patches on every host with a rolling reboot.
    type: bool
    default: false
  rolling_reboot:
    description: Reboot every host one after the other.
    type: bool
    default: false
  tags:
    description: Tags of the pool, the list replaces the current tags.
    type: list
    elements: str
notes:
  - Set O(timeout) high enough for the whole pool, rolling operations take minutes per host.
'''

EXAMPLES = r'''
- name: Patch the pool
  vates.xo.pool:
    name: prod
    rolling_update: true
    timeout: 7200
'''

RETURN = r'''
pool:
  description: The pool.
  returned: success
  type: dict
'''

from ansible_collections.vates.xo.plugins.module_utils.xo import XOError, XOModule


def main():
    module = XOModule(dict(
        name=dict(type='str'),
        uuid=dict(type='str'),
        rolling_update=dict(type='bool', default=False),
        rolling_reboot=dict(type='bool', default=False),
        tags=dict(type='list', elements='str'),
    ), mutually_exclusive=[('name', 'uuid'), ('rolling_update', 'rolling_reboot')],
        required_one_of=[('name', 'uuid')])
    p = module.params
    xo = module.xo

    def run():
        pool = xo.find('pools', name=p['name'], uuid=p['uuid'])
        if pool is None:
            raise XOError('pool %s not found' % (p['name'] or p['uuid']))
        changed = xo.set_tags('pools', pool, p['tags'], module.check_mode)
        for action in ('rolling_update', 'rolling_reboot'):
            if p[action]:
                changed = True
                if not module.check_mode:
                    xo.action('/pools/%s/actions/%s' % (pool['id'], action), sync=False)  # minutes per host
        module.exit_json(changed=changed, pool=xo.get('/pools/' + pool['id']))

    module.run(run)


if __name__ == '__main__':
    main()
