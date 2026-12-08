from __future__ import absolute_import, division, print_function

__metaclass__ = type

import json

from ansible_collections.vates.xo.plugins.modules import vm

TEMPLATE = {'id': 'pool1-tpl', 'uuid': 'tpl', 'name_label': 'Debian 12 Cloud', '$pool': 'pool1', '$VBDs': [],
            'template_info': {'disks': [{'device': '0', 'size': 10 * 2 ** 30}]}}  # a default template
VM = {'id': 'v1', 'name_label': 'web', 'power_state': 'Running', 'CPUs': {'number': 2},
      'memory': {'dynamic': [2 ** 30, 2 ** 30], 'size': 2 ** 30 - 4096}, 'tags': []}


def fake_xo():
    posts = []

    def request(method, path, query=None, body=None, ok_404=False, read_timeout=None):
        if method == 'POST':
            posts.append((path, body))
            return {'id': 'v1'}
        return {'/vms': [], '/vm-templates': [TEMPLATE]}.get(path, VM)
    return request, posts


def test_create_with_cloud_init(xo_requests, run_module):
    request, posts = fake_xo()
    xo_requests(request)
    r = run_module(vm, name='web', template='Debian 12 Cloud', cpus=2, memory='1GiB',
                   cloud_config={'hostname': 'web'}, network_config={'version': 2},
                   boot=True, destroy_cloud_config_drive=True)
    assert r['changed']
    path, body = posts[0]
    assert path == '/pools/pool1/actions/create_vm'
    assert body['template'] == 'tpl'  # XAPI uuid, not the XO id of default templates
    assert body['cloud_config'].startswith('#cloud-config\n')
    assert json.loads(body['cloud_config'].split('\n', 1)[1]) == {'hostname': 'web'}
    assert json.loads(body['network_config']) == {'version': 2}
    assert body['boot'] is True and body['destroy_cloud_config_vdi'] is True
    assert 'vifs' not in body  # template has no VIF, nothing to destroy
    assert body['vdis'] == [{'userdevice': '0', 'size': 10 * 2 ** 30}]  # described disk created, like the web UI


def test_destroy_drive_needs_boot(xo_requests, run_module):
    request, posts = fake_xo()
    xo_requests(request)
    r = run_module(vm, name='web', template='Debian 12 Cloud', cloud_config='#cloud-config\n',
                   destroy_cloud_config_drive=True)
    assert r['failed'] and 'requires boot' in r['msg'] and posts == []


def test_network_config_needs_cloud_config(xo_requests, run_module):
    xo_requests(fake_xo()[0])
    r = run_module(vm, name='web', template='Debian 12 Cloud', network_config={'version': 2})
    assert r['failed'] and 'cloud_config' in r['msg']


def test_running_vm_memory_is_idempotent(xo_requests, run_module):
    request, posts = fake_xo()
    xo_requests(lambda method, path, *a, **kw: [VM] if path == '/vms' else request(method, path, *a, **kw))
    r = run_module(vm, name='web', cpus=2, memory='1GiB')
    assert r['changed'] is False


def test_networks_and_disks_of_an_existing_vm_warn(xo_requests, run_module):
    """They only apply at creation: an existing VM is left as is, the warning says what it lacks and which module adds it."""
    objects = {'/vms': [dict(VM, VIFs=['vif0'])], '/vifs/vif0': {'$network': 'lan'},
               '/networks': [{'id': 'lan', 'name_label': 'LAN'}, {'id': 'hb', 'name_label': 'Heartbeat'}],
               '/vms/v1/vdis': [{'name_label': 'web-root'}]}
    calls = []

    def request(method, path, query=None, body=None, ok_404=False, read_timeout=None):
        calls.append(method)
        if path == '/networks':
            return [o for o in objects[path] if o['name_label'] in query['filter']]
        return objects[path]
    xo_requests(request)
    r = run_module(vm, name='web', networks=[{'network': 'LAN'}, {'network': 'Heartbeat'}],
                   disks=[{'name': 'web-root', 'size': '10GiB'}, {'name': 'web-data', 'size': '1GiB'}])
    assert r['changed'] is False and set(calls) == {'GET'}
    networks, disks = [w['event']['msg'] if isinstance(w, dict) else w for w in r['warnings']]  # 2.19: objects
    assert 'interface on Heartbeat' in networks and 'vates.xo.vm_nic' in networks and 'LAN' not in networks
    assert 'disk named web-data' in disks and 'vates.xo.vm_disk' in disks and 'web-root' not in disks

    r = run_module(vm, name='web', networks=[{'network': 'LAN'}], disks=[{'name': 'web-root', 'size': '10GiB'}])
    assert r['changed'] is False and not r.get('warnings')  # what the VM was created with: no noise on reruns


def test_create_from_iso_with_template_disks(xo_requests, run_module):
    posts = []

    def request(method, path, query=None, body=None, ok_404=False, read_timeout=None):
        if method == 'POST':
            posts.append(body)
            return {'id': 'v1'}
        if path == '/vdis':  # ISO lookup by name
            return [{'id': 'iso1', 'name_label': 'debian.iso'}]
        if path == '/srs':
            return [{'id': 'sr1', 'name_label': 'Local storage'}]
        return {'/vms': [], '/vm-templates': [TEMPLATE]}.get(path, VM)
    xo_requests(request)
    r = run_module(vm, name='web', template='Debian 12 Cloud', clone_type='full', install_iso='debian.iso',
                   disks=[{'userdevice': '0', 'size': '40GiB'}, {'userdevice': '1', 'state': 'absent'},
                          {'name': 'data', 'size': '10GiB', 'sr': 'Local storage'}])
    assert r['changed']
    body = posts[0]
    assert body['clone'] is False
    assert body['install'] == {'method': 'cdrom', 'repository': 'iso1'}
    assert body['vdis'] == [{'userdevice': '0', 'size': 40 * 2 ** 30},
                            {'userdevice': '1', 'destroy': True},
                            {'name_label': 'data', 'size': 10 * 2 ** 30, 'sr': 'sr1'}]


def test_disk_specs_are_checked(xo_requests, run_module):
    request, posts = fake_xo()
    xo_requests(request)
    r = run_module(vm, name='web', template='Debian 12 Cloud', disks=[{'size': '1GiB'}])
    assert r['failed'] and 'name and size' in r['msg'] and posts == []
    r = run_module(vm, name='web', template='Debian 12 Cloud', install_iso='x', install_network=True)
    assert r['failed'] and 'mutually exclusive' in r['msg'] and posts == []


def test_network_install(xo_requests, run_module):
    request, posts = fake_xo()
    xo_requests(request)
    run_module(vm, name='web', template='Debian 12 Cloud', install_network=True)
    assert posts[0][1]['install'] == {'method': 'network', 'repository': ''}
    assert 'clone' not in posts[0][1]


SETTINGS_VM = dict(VM, power_state='Halted', coresPerSocket=1, vga='cirrus', videoram=4, startDelay=0,
                   secureBoot=False, affinityHost='h1', blockedOperations={'migrate_send': 'true'},
                   xenStoreData={'vm-data/role': 'web', 'vm-data/old': 'x', 'data/updated': '1'})


def settings_xo(vm_state):
    patches = []

    def request(method, path, query=None, body=None, ok_404=False, read_timeout=None):
        if method == 'PATCH':
            patches.append(body)
            for key, value in body.items():  # apply like XO would
                if key == 'blockedOperations':
                    vm_state[key] = dict((k, 'true') for k, v in value.items() if v)
                elif key == 'xenStoreData':
                    store = dict((k, v) for k, v in vm_state[key].items() if not k.startswith('vm-data/'))
                    store.update(('vm-data/' + k, v) for k, v in value.items() if v is not None)
                    vm_state[key] = store
                else:
                    vm_state[key] = value
            return None
        if path == '/hosts':
            return [{'id': 'h2', 'name_label': 'xcp2'}]
        return [vm_state] if path == '/vms' else vm_state
    return request, patches


def test_settings_update_and_idempotence(xo_requests, run_module):
    state = dict(SETTINGS_VM)
    request, patches = settings_xo(state)
    xo_requests(request)
    args = dict(name='web', cpus=2, cores_per_socket=2, vga='std', videoram=8, start_delay=10,
                blocked_operations=['destroy'], xenstore_data={'role': 'db'}, affinity_host='')
    r = run_module(vm, **args)
    assert r['changed']
    assert patches[0] == {'coresPerSocket': 2}  # alone first, see patch_vm
    body = dict(patches[0], **patches[1])
    assert body['coresPerSocket'] == 2 and body['vga'] == 'std' and body['videoram'] == 8 and body['startDelay'] == 10
    assert body['blockedOperations'] == {'destroy': True, 'migrate_send': None}
    assert body['xenStoreData'] == {'role': 'db', 'old': None}  # XO prefixes vm-data/ itself
    assert body['affinityHost'] is None
    assert 'cpus' not in body  # already 2

    patches.clear()
    r = run_module(vm, **args)
    assert r['changed'] is False and patches == [], r.get('changes')


def test_cores_per_socket_must_divide_cpus(xo_requests, run_module):
    request, patches = settings_xo(dict(SETTINGS_VM))
    xo_requests(request)
    r = run_module(vm, name='web', cpus=3, cores_per_socket=2)
    assert r['failed'] and 'divide' in r['msg'] and patches == []


RUNNING = dict(VM, CPUs={'number': 2, 'max': 2}, memory={'dynamic': [2 ** 30, 2 ** 30], 'static': [2 ** 28, 2 ** 31]},
               pvDriversDetected=True)


def power_xo(vm_state):
    calls = []

    def request(method, path, query=None, body=None, ok_404=False, read_timeout=None):
        calls.append((method, path))
        if method == 'POST':
            vm_state['power_state'] = 'Halted' if 'shutdown' in path else 'Running'
            return None if query == {'sync': 'true'} else {'taskId': 't1'}
        if path == '/tasks/t1':
            return {'status': 'success'}
        if method == 'PATCH':
            if 'cpus' in body:
                vm_state['CPUs'] = {'number': body['cpus'], 'max': max(body['cpus'], vm_state['CPUs']['max'])}
            return None
        return [vm_state] if path == '/vms' else vm_state
    return request, calls


def test_change_needing_a_halt_fails_without_allow_power_cycling(xo_requests, run_module):
    request, calls = power_xo(dict(RUNNING))
    xo_requests(request)
    r = run_module(vm, name='web', cpus=4)
    assert r['failed'] and 'exceed its maximum' in r['msg'] and 'allow_power_cycling' in r['msg']
    assert not [c for c in calls if c[0] in ('POST', 'PATCH')]
    r = run_module(vm, name='web', memory='4GiB')
    assert r['failed'] and 'static maximum' in r['msg']


def test_power_cycle(xo_requests, run_module):
    request, calls = power_xo(dict(RUNNING))
    xo_requests(request)
    r = run_module(vm, name='web', cpus=4, allow_power_cycling=True)
    assert r['changed'] and r['power_cycled'] and r['vm']['power_state'] == 'Running'
    writes = [c for c in calls if c[0] in ('POST', 'PATCH')]
    assert writes == [('POST', '/vms/v1/actions/clean_shutdown'), ('PATCH', '/vms/v1'), ('POST', '/vms/v1/actions/start')]


def test_change_within_limits_does_not_power_cycle(xo_requests, run_module):
    request, calls = power_xo(dict(RUNNING, CPUs={'number': 2, 'max': 4}))
    xo_requests(request)
    r = run_module(vm, name='web', cpus=4, allow_power_cycling=True)
    assert r['changed'] and not r['power_cycled']
    assert [c for c in calls if c[0] in ('POST', 'PATCH')] == [('PATCH', '/vms/v1')]


def create_xo():
    calls = []
    state = dict(VM, power_state='Halted', CPUs={'number': 2, 'max': 2}, xenStoreData={})

    def request(method, path, query=None, body=None, ok_404=False, read_timeout=None):
        calls.append((method, path, body))
        if method == 'POST':
            if path.endswith('/start'):
                state['power_state'] = 'Running'
            return {'id': 'v1'}
        if method == 'PATCH':
            if 'xenStoreData' in body:
                state['xenStoreData'] = dict(('vm-data/' + k, v) for k, v in body['xenStoreData'].items())
            if 'coresPerSocket' in body:
                state['coresPerSocket'] = body['coresPerSocket']
            return None
        return {'/vms': [], '/vm-templates': [dict(TEMPLATE, virtualizationMode='hvm')]}.get(path, state)
    return request, calls


def test_boot_time_settings_are_set_before_the_first_start(xo_requests, run_module):
    request, calls = create_xo()
    xo_requests(request)
    r = run_module(vm, name='web', template='Debian 12 Cloud', cpus=2, cores_per_socket=2,
                   xenstore_data={'role': 'web'}, boot=True)
    assert r['changed'] and r['vm']['power_state'] == 'Running'
    writes = [(m, path) for m, path, body in calls if m in ('POST', 'PATCH')]
    assert writes == [('POST', '/pools/pool1/actions/create_vm'), ('PATCH', '/vms/v1'), ('POST', '/vms/v1/actions/start')]
    assert 'boot' not in calls[[c[1] for c in calls].index('/pools/pool1/actions/create_vm')][2]


def test_boot_time_settings_with_drive_cleanup(xo_requests, run_module):
    """The module starts the VM itself, so it deletes the drive as create_vm would, once the guest agent answers."""
    request, calls = create_xo()
    objects = {'/vbds/b0': {'id': 'b0', 'VDI': 'root', 'attached': True},
               '/vbds/b1': {'id': 'b1', 'VDI': 'drive', 'attached': True},
               '/vdis/root': {'id': 'root', 'name_label': 'web-root'},
               '/vdis/drive': {'id': 'drive', 'name_label': 'XO CloudConfigDrive'}}

    def with_drive(method, path, *args, **kwargs):
        result = request(method, path, *args, **kwargs)
        if path == '/vms/v1' and method == 'GET':
            return dict(result, **{'$VBDs': ['b0', 'b1'], 'pvDriversDetected': result['power_state'] == 'Running'})
        return objects.get(path, result)
    xo_requests(with_drive)
    r = run_module(vm, name='web', template='Debian 12 Cloud', cloud_config='#cloud-config\n', boot=True,
                   destroy_cloud_config_drive=True, xenstore_data={'role': 'web'})
    assert r['changed'] and not r.get('warnings')
    writes = [(m, path) for m, path, body in calls if m != 'GET']
    assert writes == [('POST', '/pools/pool1/actions/create_vm'), ('PATCH', '/vms/v1'), ('POST', '/vms/v1/actions/start'),
                      ('POST', '/vbds/b1/actions/disconnect'), ('DELETE', '/vdis/drive')]


def test_drive_cleanup_failure_only_warns(xo_requests, run_module):
    """The VM is created and running: a drive XAPI will not unplug (no PV drivers) is a warning, not a failure."""
    request, calls = create_xo()

    def refused(method, path, *args, **kwargs):
        if path.endswith('/disconnect'):
            raise vm.XOError('VBD unplug refused')
        if path == '/vbds/b1':
            return {'id': 'b1', 'VDI': 'drive', 'attached': True}
        if path == '/vdis/drive':
            return {'id': 'drive', 'name_label': 'XO CloudConfigDrive'}
        result = request(method, path, *args, **kwargs)
        if path == '/vms/v1' and method == 'GET':
            return dict(result, **{'$VBDs': ['b1'], 'pvDriversDetected': True})
        return result
    xo_requests(refused)
    r = run_module(vm, name='web', template='Debian 12 Cloud', cloud_config='#cloud-config\n', boot=True,
                   destroy_cloud_config_drive=True, xenstore_data={'role': 'web'})
    warning = r['warnings'][0]
    assert r['changed'] and 'vates.xo.vm_disk' in (warning['event']['msg'] if isinstance(warning, dict) else warning)
    assert not [c for c in calls if c[0] == 'DELETE']


def test_settings_are_validated_before_creating(xo_requests, run_module):
    request, calls = create_xo()
    xo_requests(request)
    r = run_module(vm, name='web', template='Debian 12 Cloud', cpus=4, cores_per_socket=3)
    assert r['failed'] and 'divide' in r['msg'] and not [c for c in calls if c[0] != 'GET']


def test_vga_refused_on_pv_guests(xo_requests, run_module):
    request, patches = settings_xo(dict(SETTINGS_VM, virtualizationMode='pv'))
    xo_requests(request)
    r = run_module(vm, name='web', vga='std')
    assert r['failed'] and 'HVM' in r['msg'] and patches == []


def test_memory_without_dynamic_range_needs_a_power_cycle(xo_requests, run_module):
    fixed = dict(RUNNING, memory={'dynamic': [2 ** 30, 2 ** 30], 'static': [2 ** 28, 2 ** 30]})
    request, calls = power_xo(fixed)
    xo_requests(request)
    r = run_module(vm, name='web', memory='512MiB')
    assert r['failed'] and 'no dynamic range' in r['msg']


def test_refused_patch_during_power_cycle_starts_the_vm_again(xo_requests, run_module):
    from ansible_collections.vates.xo.plugins.module_utils.xo import XOError
    request, calls = power_xo(dict(RUNNING))

    def refusing(method, path, query=None, body=None, ok_404=False, read_timeout=None):
        if method == 'PATCH':
            calls.append((method, path))
            raise XOError('PATCH /vms/v1: HTTP 500 VCPU_TOO_MANY')
        return request(method, path, query, body, ok_404, read_timeout)
    xo_requests(refusing)
    r = run_module(vm, name='web', cpus=4, allow_power_cycling=True)
    assert r['failed'] and 'VCPU_TOO_MANY' in r['msg'] and 'started again' in r['msg']
    assert calls[-1] == ('POST', '/vms/v1/actions/start')


def test_blocking_start_while_power_cycling_is_refused(xo_requests, run_module):
    request, calls = power_xo(dict(RUNNING, blockedOperations={}))
    xo_requests(request)
    r = run_module(vm, name='web', cpus=4, blocked_operations=['start'], allow_power_cycling=True)
    assert r['failed'] and 'halted' in r['msg'] and not [c for c in calls if c[0] in ('POST', 'PATCH')]


def test_cores_per_socket_is_patched_alone_before_other_platform_settings(xo_requests, run_module):
    request, patches = settings_xo(dict(SETTINGS_VM))
    xo_requests(request)
    r = run_module(vm, name='web', cpus=2, cores_per_socket=2, vga='std', videoram=8)
    assert r['changed']
    assert patches[0] == {'coresPerSocket': 2}
    assert 'coresPerSocket' not in patches[1] and patches[1]['vga'] == 'std' and patches[1]['videoram'] == 8


def test_cloud_init_without_any_disk_fails_early(xo_requests, run_module):
    calls = []

    def request(method, path, query=None, body=None, ok_404=False, read_timeout=None):
        calls.append(method)
        diskless = dict(TEMPLATE, template_info={'disks': []}, name_label='Other install media')
        return {'/vms': [], '/vm-templates': [diskless]}.get(path, VM)
    xo_requests(request)
    r = run_module(vm, name='web', template='Other install media', cloud_config={'hostname': 'web'})
    assert r['failed'] and 'needs a disk' in r['msg'] and 'POST' not in calls


def test_xenstore_keys_written_by_xapi_are_left_alone(xo_requests, run_module):
    state = dict(SETTINGS_VM, xenStoreData={'vm-data/role': 'web', 'vm-data/mmio-hole-size': '268435456'})
    request, patches = settings_xo(state)
    xo_requests(request)
    r = run_module(vm, name='web', xenstore_data={'role': 'web'})
    assert r['changed'] is False and patches == []


def test_nested_virt_is_read_back_and_patched_apart_from_cores_per_socket(xo_requests, run_module):
    state = dict(SETTINGS_VM, isNestedVirtEnabled=False)
    request, patches = settings_xo(state)

    def with_nested(method, path, *a, **kw):
        if method == 'PATCH' and 'nestedVirt' in kw.get('body', {}):
            state['isNestedVirtEnabled'] = kw['body']['nestedVirt']
        return request(method, path, *a, **kw)
    xo_requests(with_nested)
    r = run_module(vm, name='web', cpus=2, cores_per_socket=2, nested_virt=True)
    assert r['changed'] and patches[0] == {'coresPerSocket': 2} and patches[1] == {'nestedVirt': True}
    patches.clear()
    assert run_module(vm, name='web', cpus=2, cores_per_socket=2, nested_virt=True)['changed'] is False


def test_networks_replace_template_vifs(xo_requests, run_module):
    posts = []
    template = dict(TEMPLATE, VIFs=['vif0', 'vif1'])

    def request(method, path, query=None, body=None, ok_404=False, read_timeout=None):
        if method == 'POST':
            posts.append(body)
            return {'id': 'v1'}
        if path.startswith('/vifs/'):
            return {'device': path[-1]}
        return {'/vms': [], '/vm-templates': [template],
                '/networks': [{'id': 'n1', 'name_label': 'lan'}]}.get(path, VM)
    xo_requests(request)
    r = run_module(vm, name='web', template='Debian 12 Cloud', networks=[{'network': 'lan'}])
    assert r['changed']
    assert posts[0]['vifs'] == [{'device': '0', 'network': 'n1'}, {'device': '1', 'destroy': True}]


def test_networks_keep_the_device_of_more_nets_than_template_vifs(xo_requests, run_module):
    posts = []

    def request(method, path, query=None, body=None, ok_404=False, read_timeout=None):
        if method == 'POST':
            posts.append(body)
            return {'id': 'v1'}
        if path.startswith('/vifs/'):
            return {'device': path[-1]}
        return {'/vms': [], '/vm-templates': [dict(TEMPLATE, VIFs=['vif0'])],
                '/networks': [{'id': 'n1', 'name_label': 'lan'}]}.get(path, VM)
    xo_requests(request)
    run_module(vm, name='web', template='Debian 12 Cloud',
               networks=[{'network': 'lan'}, {'network': 'lan', 'mac': 'AA-BB-CC-DD-EE-FF'}])
    # the second network takes device 1 (none on the template), its MAC is passed through
    assert posts[0]['vifs'] == [{'device': '0', 'network': 'n1'},
                                {'device': '1', 'network': 'n1', 'mac': 'aa:bb:cc:dd:ee:ff'}]


def test_networks_on_a_template_without_vifs(xo_requests, run_module):
    posts = []

    def request(method, path, query=None, body=None, ok_404=False, read_timeout=None):
        if method == 'POST':
            posts.append(body)
            return {'id': 'v1'}
        if path.startswith('/vifs/'):
            return {'device': path[-1]}
        return {'/vms': [], '/vm-templates': [TEMPLATE],  # no VIFs at all
                '/networks': [{'id': 'n1', 'name_label': 'lan'}]}.get(path, VM)
    xo_requests(request)
    run_module(vm, name='web', template='Debian 12 Cloud', networks=[{'network': 'lan'}])
    assert posts[0]['vifs'] == [{'device': '0', 'network': 'n1'}]  # nothing to destroy


def test_without_networks_the_template_vifs_are_destroyed(xo_requests, run_module):
    posts = []
    template = dict(TEMPLATE, VIFs=['vif0', 'vif1'])

    def request(method, path, query=None, body=None, ok_404=False, read_timeout=None):
        if method == 'POST':
            posts.append(body)
            return {'id': 'v1'}
        if path.startswith('/vifs/'):
            return {'device': path[-1]}
        return {'/vms': [], '/vm-templates': [template]}.get(path, VM)
    xo_requests(request)
    run_module(vm, name='web', template='Debian 12 Cloud')  # no networks declared
    assert posts[0]['vifs'] == [{'device': '0', 'destroy': True}, {'device': '1', 'destroy': True}]
