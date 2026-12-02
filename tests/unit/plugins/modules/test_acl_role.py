from __future__ import absolute_import, division, print_function

__metaclass__ = type

import itertools
import pytest

from ansible_collections.vates.xo.plugins.modules import acl_role


class FakeXO:
    """In-memory XO REST: just the acl-roles, acl-privileges, users and groups routes."""

    def __init__(self):
        self.ids = ('id%d' % i for i in itertools.count())
        self.objects = {'users': {'u1': {'id': 'u1', 'name': 'alice', 'permission': 'none'},
                                  'u2': {'id': 'u2', 'name': 'root', 'permission': 'admin'}}, 'groups': {},
                        'acl-roles': {}, 'acl-privileges': {}}
        self.writes = []

    def request(self, method, path, query=None, body=None, ok_404=False, read_timeout=None):
        parts = path.strip('/').split('/')
        collection = self.objects[parts[0]]
        if method != 'GET':
            self.writes.append((method, path))
        if method == 'GET':
            return list(collection.values()) if len(parts) == 1 else collection.get(parts[1])
        if method == 'POST':
            obj = dict(body, id=next(self.ids))
            if parts[0] == 'acl-roles':
                privileges = obj.pop('privileges', [])
                obj.update(privilegeIds=[], userIds=[], groupIds=[])
                collection[obj['id']] = obj
                for privilege in privileges:
                    self.request('POST', '/acl-privileges', body=dict(privilege, roleId=obj['id']))
            else:
                collection[obj['id']] = obj
                self.objects['acl-roles'][obj['roleId']]['privilegeIds'].append(obj['id'])
            return {'id': obj['id']}
        role = collection[parts[1]]
        if method == 'PATCH':
            role.update(body)
        elif len(parts) == 4:  # PUT/DELETE /acl-roles/{id}/users/{userId}
            members = role[parts[2][:-1] + 'Ids']
            members.append(parts[3]) if method == 'PUT' else members.remove(parts[3])
        elif parts[0] == 'acl-privileges':
            self.objects['acl-roles'][role['roleId']]['privilegeIds'].remove(parts[1])
            del collection[parts[1]]
        else:
            del collection[parts[1]]
        return None


@pytest.fixture
def fake(xo_requests):
    fake = FakeXO()
    xo_requests(fake.request)
    return fake


@pytest.fixture
def run(run_module):
    return lambda **args: run_module(acl_role, **args)


PRIVILEGES = [{'resource': '*', 'action': 'read'}, {'resource': 'vm', 'action': 'start', 'selector': 'tags:prod'}]


def test_create_idempotent_update_delete(fake, run):
    assert run(check_mode=True, name='ops', privileges=PRIVILEGES)['changed']
    assert fake.writes == []

    r = run(name='ops', privileges=PRIVILEGES, users=['alice'])
    assert r['changed'] and r['role']['userIds'] == ['u1'] and len(r['privileges']) == 2

    fake.writes = []
    r = run(name='ops', privileges=PRIVILEGES, users=['alice'])
    assert not r['changed'] and fake.writes == []

    r = run(name='ops', privileges=PRIVILEGES[:1] + [{'resource': 'vm', 'action': 'delete', 'effect': 'deny'}],
            users=[], description='ops team')
    assert r['changed'] and r['role']['userIds'] == [] and r['role']['description'] == 'ops team'
    assert sorted((x['action'], x['effect']) for x in r['privileges']) == [('delete', 'deny'), ('read', 'allow')]

    assert run(name='ops', state='absent')['changed']
    assert not run(name='ops', state='absent')['changed']


def test_template_role_is_read_only(fake, run):
    fake.objects['acl-roles']['t'] = {'id': 't', 'name': 'VM operator', 'isTemplate': True, 'privilegeIds': []}
    assert not run(name='VM operator')['changed']
    r = run(name='VM operator', users=['alice'])
    assert r['failed'] and 'read-only' in r['msg']
    assert fake.writes == []


def test_admins_cannot_get_a_role(fake, run):
    r = run(name='ops', users=['root'])
    assert r['failed'] and 'every privilege' in r['msg']  # 'admin' is masked: it is the test password
    assert [w for w in fake.writes if '/users/' in w[1]] == []
