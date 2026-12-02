#!/usr/bin/python
# Copyright (c) 2026 Vates
# GNU General Public License v3.0+ (see LICENSE or https://www.gnu.org/licenses/gpl-3.0.txt)

from __future__ import absolute_import, division, print_function

__metaclass__ = type

DOCUMENTATION = r'''
module: group
short_description: Manage Xen Orchestra user groups and their members
version_added: 0.1.0
author: Vates (@vatesfr)
description:
  - Groups are identified by name.
extends_documentation_fragment: vates.xo.xo
options:
  name:
    description: Group name.
    type: str
    required: true
  users:
    description: Members (user names or ids), the list replaces the current members.
    type: list
    elements: str
  state:
    description: Whether the group exists.
    type: str
    choices: [present, absent]
    default: present
'''

EXAMPLES = r'''
- name: Operators group
  vates.xo.group:
    name: operators
    users: [ops@example.org]
'''

RETURN = r'''
group:
  description: The group.
  returned: state=present
  type: dict
'''

from ansible_collections.vates.xo.plugins.module_utils.xo import XOModule


def main():
    module = XOModule(dict(
        name=dict(type='str', required=True),
        users=dict(type='list', elements='str'),
        state=dict(type='str', default='present', choices=['present', 'absent']),
    ))
    p = module.params
    xo = module.xo

    def run():
        group = xo.find('groups', name=p['name'], key='name')
        if p['state'] == 'absent':
            if group and not module.check_mode:
                xo.request('DELETE', '/groups/' + group['id'])
            module.exit_json(changed=bool(group))
        changed = group is None
        if module.check_mode and changed:
            module.exit_json(changed=True)
        if group is None:
            group = xo.get('/groups/' + xo.request('POST', '/groups', body=dict(name=p['name']))['id'])
        if p['users'] is not None:
            want = set(xo.resolve('users', u, key='name') for u in p['users'])
            have = set(group.get('users', []))
            if want != have:
                changed = True
                if not module.check_mode:
                    for user in want - have:
                        xo.request('PUT', '/groups/%s/users/%s' % (group['id'], user))
                    for user in have - want:
                        xo.request('DELETE', '/groups/%s/users/%s' % (group['id'], user))
                    group = xo.get('/groups/' + group['id'])
        module.exit_json(changed=changed, group=group)

    module.run(run)


if __name__ == '__main__':
    main()
