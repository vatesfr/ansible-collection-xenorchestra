from __future__ import absolute_import, division, print_function

__metaclass__ = type

from ansible_collections.vates.xo.plugins.modules import vm_powerstate


def fake_vm(states):
    """XO answering GETs on one VM whose successive states are given, recording POSTs."""
    calls = []
    states = list(states)

    def request(method, path, query=None, body=None, ok_404=False, read_timeout=None):
        calls.append((method, path))
        vm = dict(id='v1', name_label='web', **(states.pop(0) if len(states) > 1 else states[0]))
        return [vm] if path == '/vms' else vm
    return request, calls


def test_wait_for_ip_on_running_vm(xo_requests, run_module):
    request, calls = fake_vm([{'power_state': 'Running', 'addresses': {}}] * 3
                             + [{'power_state': 'Running', 'addresses': {'0/ipv4/0': '192.0.2.10'}}])
    xo_requests(request)
    r = run_module(vm_powerstate, name='web', state='running', wait_for_ip=True)
    assert r['changed'] is False and r['ip'] == '192.0.2.10'
    assert not [c for c in calls if c[0] == 'POST']


def test_start_with_force_and_check_mode(xo_requests, run_module):
    request, calls = fake_vm([{'power_state': 'Running'}])
    xo_requests(request)
    r = run_module(vm_powerstate, name='web', state='halted', force=True, check_mode=True)
    assert r['changed'] and r['action'] == 'hard_shutdown'
    assert not [c for c in calls if c[0] == 'POST']


def test_timeout_without_ip(xo_requests, run_module):
    request, calls = fake_vm([{'power_state': 'Running', 'addresses': {'0/ipv4/0': '169.254.3.3'}}])
    xo_requests(request)
    r = run_module(vm_powerstate, name='web', state='running', wait_for_ip=True, timeout=0)
    assert r['failed'] and 'with an IP' in r['msg']


def test_clean_shutdown_is_followed_as_a_task_start_is_sync(xo_requests, run_module):
    calls = []
    state = {'power_state': 'Running', 'pvDriversDetected': True}

    def request(method, path, query=None, body=None, ok_404=False, read_timeout=None):
        calls.append((method, path, query))
        if method == 'POST':
            state['power_state'] = 'Halted' if 'shutdown' in path else 'Running'
            return None if query == {'sync': 'true'} else {'taskId': 't1'}
        if path == '/tasks/t1':
            return {'status': 'success', 'result': None}
        vm = dict(id='v1', name_label='web', **state)
        return [vm] if path == '/vms' else vm
    xo_requests(request)

    assert run_module(vm_powerstate, name='web', state='halted')['changed']
    assert ('POST', '/vms/v1/actions/clean_shutdown', None) in calls
    assert ('GET', '/tasks/t1', {'wait': 'true'}) in calls

    calls.clear()
    assert run_module(vm_powerstate, name='web', state='running')['changed']
    assert ('POST', '/vms/v1/actions/start', {'sync': 'true'}) in calls


def test_clean_shutdown_without_agent_fails_with_a_hint(xo_requests, run_module):
    request, calls = fake_vm([{'power_state': 'Running', 'pvDriversDetected': False}])
    xo_requests(request)
    r = run_module(vm_powerstate, name='web', state='halted', timeout=0)
    assert r['failed'] and 'force: true' in r['msg']
    assert not [c for c in calls if c[0] == 'POST']

    # force: no agent needed, hard shutdown at once
    request, calls = fake_vm([{'power_state': 'Running', 'pvDriversDetected': False}] * 2 + [{'power_state': 'Halted'}])
    xo_requests(request)
    r = run_module(vm_powerstate, name='web', state='halted', force=True)
    assert r['action'] == 'hard_shutdown' and ('POST', '/vms/v1/actions/hard_shutdown') in calls


def test_ip_network(xo_requests, run_module):
    request, calls = fake_vm([{'power_state': 'Running', 'addresses': {'0/ipv4/0': '172.17.0.1'}}] * 2
                             + [{'power_state': 'Running', 'addresses': {'0/ipv4/0': '172.17.0.1',
                                                                         '1/ipv4/0': '10.10.3.4'}}])
    xo_requests(request)
    r = run_module(vm_powerstate, name='web', state='running', ip_network='10.10.0.0/16')
    assert r['ip'] == '10.10.3.4' and r['changed'] is False
    r = run_module(vm_powerstate, name='web', state='running', ip_network='not-a-cidr')
    assert r['failed'] and 'ip_network' in r['msg']
