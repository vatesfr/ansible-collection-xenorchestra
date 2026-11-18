#!/usr/bin/python
# Copyright (c) 2026 Vates
# GNU General Public License v3.0+ (see LICENSE or https://www.gnu.org/licenses/gpl-3.0.txt)

from __future__ import absolute_import, division, print_function

__metaclass__ = type

DOCUMENTATION = r'''
module: user
short_description: Manage Xen Orchestra users
description:
  - The password is only set when the user is created, unless O(update_password=always).
version_added: 0.1.0
author: Vates (@vatesfr)
extends_documentation_fragment: vates.xo.xo
options:
  name:
    description: User name (login).
    type: str
    required: true
  user_password:
    description: User password. Required to create the user.
    type: str
  update_password:
    description: V(always) resets the password on every run.
    type: str
    choices: [on_create, always]
    default: on_create
  permission:
    description: Global permission.
    type: str
    choices: [none, admin]
  state:
    description: Whether the user exists.
    type: str
    choices: [present, absent]
    default: present
'''

EXAMPLES = r'''
- name: Read-only operator account
  vates.xo.user:
    name: ops@example.org
    user_password: "{{ vault_ops_password }}"
    permission: none
'''

RETURN = r'''
user:
  description: The user.
  returned: state=present
  type: dict
'''

from ansible_collections.vates.xo.plugins.module_utils.xo import XOError, XOModule, changes as get_changes


def main():
    module = XOModule(dict(
        name=dict(type='str', required=True),
        user_password=dict(type='str', no_log=True),
        update_password=dict(type='str', default='on_create', choices=['on_create', 'always'], no_log=False),
        permission=dict(type='str', choices=['none', 'admin']),
        state=dict(type='str', default='present', choices=['present', 'absent']),
    ))
    p = module.params
    xo = module.xo

    def run():
        user = xo.find('users', name=p['name'], key='name')
        if p['state'] == 'absent':
            if user and not module.check_mode:
                xo.request('DELETE', '/users/' + user['id'])
            module.exit_json(changed=bool(user))
        if user is None:
            if not p['user_password']:
                raise XOError('user_password is required to create user %s' % p['name'])
            if module.check_mode:
                module.exit_json(changed=True)
            body = dict(name=p['name'], password=p['user_password'], permission=p['permission'])
            user_id = xo.request('POST', '/users', body={k: v for k, v in body.items() if v is not None})['id']
            module.exit_json(changed=True, user=xo.get('/users/' + user_id))
        changes = get_changes(user, dict(permission=p['permission']))
        if p['update_password'] == 'always' and p['user_password']:
            changes['password'] = p['user_password']
        if changes and not module.check_mode:
            # users live in XO itself, no XAPI event lag
            xo.request('PATCH', '/users/' + user['id'], body=changes)
            user = xo.get('/users/' + user['id'])
        module.exit_json(changed=bool(changes), user=user)

    module.run(run)


if __name__ == '__main__':
    main()
