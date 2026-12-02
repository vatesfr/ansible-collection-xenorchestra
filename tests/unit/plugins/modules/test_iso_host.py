from __future__ import absolute_import, division, print_function

__metaclass__ = type

from ansible_collections.vates.xo.plugins.modules import host, iso


def test_iso_import_followed_as_a_task_then_idempotent(xo_requests, run_module):
    vdis, calls = [], []

    def request(method, path, query=None, body=None, ok_404=False, read_timeout=None):
        calls.append((method, path, query, body))
        if path == '/srs':
            return [{'id': 'sr1', 'name_label': 'ISOs'}]
        if path == '/srs/sr1/actions/import_vdi_from_url':
            vdis.append({'id': 'v1', 'name_label': body['name_label'], '$SR': 'sr1'})
            return {'taskId': 't1'}
        if path == '/tasks/t1':
            return {'status': 'success', 'result': {'id': 'v1'}}
        if path == '/vdis':
            return vdis + [{'id': 'other', 'name_label': 'd.iso', '$SR': 'sr2'}]  # same name, other SR
        return vdis[0]
    xo_requests(request)
    r = run_module(iso, name='d.iso', sr='ISOs', source_url='https://example.org/d.iso')
    assert r['changed'] and r['vdi']['id'] == 'v1'
    post = [c for c in calls if c[0] == 'POST'][0]
    assert post[2] is None and post[3] == {'url': 'https://example.org/d.iso', 'name_label': 'd.iso'}  # async
    calls.clear()
    assert run_module(iso, name='d.iso', sr='ISOs', source_url='https://example.org/d.iso')['changed'] is False
    assert not [c for c in calls if c[0] == 'POST']


def test_management_pif(xo_requests, run_module):
    calls = []
    pifs = [{'id': 'p0', 'device': 'eth0', 'vlan': -1, 'management': True, '$host': 'h1'},
            {'id': 'p1', 'device': 'eth1', 'vlan': -1, 'management': False, '$host': 'h1'},
            {'id': 'p9', 'device': 'eth1', 'vlan': -1, 'management': False, '$host': 'h2'}]

    def request(method, path, query=None, body=None, ok_404=False, read_timeout=None):
        calls.append((method, path, body))
        if path == '/pifs':
            return pifs
        h = {'id': 'h1', 'name_label': 'xcp1', 'enabled': True, 'power_state': 'Running', 'tags': []}
        return [h] if path == '/hosts' else h
    xo_requests(request)
    assert run_module(host, name='xcp1', management_pif='eth0')['changed'] is False
    r = run_module(host, name='xcp1', management_pif='eth1')
    assert r['changed'] and ('POST', '/hosts/h1/actions/move_management_ip', {'pifId': 'p1'}) in calls
    r = run_module(host, name='xcp1', management_pif='eth7')
    assert r['failed'] and 'no interface eth7' in r['msg']
