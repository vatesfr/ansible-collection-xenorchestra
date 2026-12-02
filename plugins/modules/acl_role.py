#!/usr/bin/python
# Copyright (c) 2026 Vates
# GNU General Public License v3.0+ (see LICENSE or https://www.gnu.org/licenses/gpl-3.0.txt)

from __future__ import absolute_import, division, print_function

__metaclass__ = type

DOCUMENTATION = r'''
module: acl_role
short_description: Manage Xen Orchestra RBAC roles, their privileges and who holds them
description:
  - Roles of the XO access control (ACL v2), identified by name.
  - O(privileges), O(users) and O(groups) are declarative, the lists replace the current ones. Leave one unset
    to leave it untouched.
  - Built-in template roles are read-only, the module fails when asked to change one.
version_added: 0.1.0
author: Vates (@vatesfr)
extends_documentation_fragment: vates.xo.xo
options:
  name:
    description: Role name.
    type: str
    required: true
  description:
    description: Role description.
    type: str
  privileges:
    description: Privileges of the role.
    type: list
    elements: dict
    suboptions:
      resource:
        description: Resource type, for example V(vm), V(vm-template), V(pool), V(sr), V(network), or V(*).
        type: str
        required: true
      action:
        description: Action, for example V(read), V(start), V(create:vm), V(update:name_label), or V(*).
        type: str
        required: true
      effect:
        description: Allow or deny the action.
        type: str
        choices: [allow, deny]
        default: allow
      selector:
        description: XO filter limiting the objects, for example V(tags:prod) or V(id:<uuid>).
        type: str
  users:
    description:
      - Users (names or ids) holding the role.
      - XO admins already have every privilege, XO 6.11 and later refuse to give them a role.
    type: list
    elements: str
  groups:
    description: Groups (names or ids) holding the role.
    type: list
    elements: str
  state:
    description: Whether the role exists.
    type: str
    choices: [present, absent]
    default: present
'''

EXAMPLES = r'''
- name: Operators can see everything and power prod VMs
  vates.xo.acl_role:
    name: prod operators
    description: Start and stop production VMs
    privileges:
      - {resource: '*', action: read}
      - {resource: vm, action: start, selector: 'tags:prod'}
      - {resource: vm, action: 'shutdown:clean', selector: 'tags:prod'}
      - {resource: vm, action: delete, effect: deny}
    groups: [operators]
'''

RETURN = r'''
role:
  description: The role.
  returned: state=present
  type: dict
privileges:
  description: Privileges of the role.
  returned: state=present
  type: list
  elements: dict
'''

from ansible_collections.vates.xo.plugins.module_utils.xo import XOError, XOModule, changes as get_changes


def key(privilege):
    return (privilege['resource'], privilege['action'], privilege.get('effect') or 'allow',
            privilege.get('selector') or None)


def privilege_plan(current, desired):
    """(privileges to create, privilege ids to delete) to turn current into desired."""
    have = dict((key(x), x['id']) for x in current)
    want = dict((key(x), dict((k, v) for k, v in x.items() if v is not None)) for x in desired)
    return [x for k, x in want.items() if k not in have], [i for k, i in have.items() if k not in want]


def main():
    module = XOModule(dict(
        name=dict(type='str', required=True),
        description=dict(type='str'),
        privileges=dict(type='list', elements='dict', options=dict(
            resource=dict(type='str', required=True),
            action=dict(type='str', required=True),
            effect=dict(type='str', default='allow', choices=['allow', 'deny']),
            selector=dict(type='str'),
        )),
        users=dict(type='list', elements='str'),
        groups=dict(type='list', elements='str'),
        state=dict(type='str', default='present', choices=['present', 'absent']),
    ))
    p = module.params
    xo = module.xo

    def run():
        role = xo.find('acl-roles', name=p['name'], key='name')
        if p['state'] == 'absent':
            if role and role.get('isTemplate'):
                raise XOError('role %s is a built-in template role' % p['name'])
            if role and not module.check_mode:
                xo.request('DELETE', '/acl-roles/' + role['id'])
            module.exit_json(changed=bool(role))

        created = role is None
        if created:
            if module.check_mode:
                module.exit_json(changed=True)
            body = dict(name=p['name'], description=p['description'], privileges=p['privileges'] and [
                dict((k, v) for k, v in x.items() if v is not None) for x in p['privileges']])
            role = xo.get('/acl-roles/' + xo.request(
                'POST', '/acl-roles', body=dict((k, v) for k, v in body.items() if v is not None))['id'])

        changes = get_changes(role, dict(description=p['description']))
        create, delete = [], []
        if p['privileges'] is not None and not created:
            current = [xo.get('/acl-privileges/' + i) for i in role.get('privilegeIds', [])]
            create, delete = privilege_plan(current, p['privileges'])
        members = {}  # users/groups -> (to add, to remove)
        for kind in ('users', 'groups'):
            if p[kind] is not None:
                want = set(xo.resolve(kind, x, key='name') for x in p[kind])
                have = set(role.get(kind[:-1] + 'Ids', []))  # userIds / groupIds
                if want != have:
                    members[kind] = (want - have, have - want)
        for user_id in members.get('users', (set(), set()))[0]:
            user = xo.get('/users/' + user_id)
            if user.get('permission') == 'admin':
                raise XOError('user %s is an XO admin: admins already have every privilege and XO refuses to give '
                              'them a role' % user.get('name', user_id))
        changed = created or bool(changes or create or delete or members)
        if changed and not created and role.get('isTemplate'):
            raise XOError('role %s is a built-in template role, it is read-only' % p['name'])

        if not module.check_mode:
            if changes:
                xo.request('PATCH', '/acl-roles/' + role['id'], body=changes)
            for privilege in create:
                xo.request('POST', '/acl-privileges', body=dict(privilege, roleId=role['id']))
            for privilege_id in delete:
                xo.request('DELETE', '/acl-privileges/' + privilege_id)
            for kind, (add, remove) in members.items():
                for member in add:
                    xo.request('PUT', '/acl-roles/%s/%s/%s' % (role['id'], kind, member))
                for member in remove:
                    xo.request('DELETE', '/acl-roles/%s/%s/%s' % (role['id'], kind, member))

        role = xo.get('/acl-roles/' + role['id'])
        privileges = [xo.get('/acl-privileges/' + i) for i in role.get('privilegeIds', [])]
        module.exit_json(changed=changed, role=role, privileges=privileges)

    module.run(run)


if __name__ == '__main__':
    main()
