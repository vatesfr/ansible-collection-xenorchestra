from __future__ import absolute_import, division, print_function

__metaclass__ = type

import json

import pytest

from ansible_collections.vates.xo.plugins.module_utils.xo import XOError
from ansible_collections.vates.xo.plugins.modules.acl_role import privilege_plan
from ansible_collections.vates.xo.plugins.modules.vm import render_cloud_init
import ipaddress

from ansible_collections.vates.xo.plugins.module_utils.xo import normalize_mac
from ansible_collections.vates.xo.plugins.modules.vm_powerstate import pick_ip, vm_in


def test_privilege_plan():
    current = [
        {'id': 'p1', 'resource': 'vm', 'action': 'read', 'effect': 'allow'},
        {'id': 'p2', 'resource': 'vm', 'action': 'start', 'effect': 'allow', 'selector': 'tags:prod'},
        {'id': 'p3', 'resource': 'sr', 'action': 'read', 'effect': 'allow'},
    ]
    desired = [
        {'resource': 'vm', 'action': 'read', 'effect': 'allow', 'selector': None},
        {'resource': 'vm', 'action': 'start', 'effect': 'allow', 'selector': 'tags:prod'},
        {'resource': 'vm', 'action': 'delete', 'effect': 'deny', 'selector': None},
    ]
    create, delete = privilege_plan(current, desired)
    assert create == [{'resource': 'vm', 'action': 'delete', 'effect': 'deny'}]
    assert delete == ['p3']
    assert privilege_plan(current, current) == ([], [])
    # same action with another effect or selector is another privilege
    create, delete = privilege_plan(current[:1], [dict(current[0], effect='deny')])
    assert len(create) == 1 and delete == ['p1']


def test_render_cloud_init():
    assert render_cloud_init(None) is None
    assert render_cloud_init('#cloud-config\nhostname: a') == '#cloud-config\nhostname: a'
    text = render_cloud_init({'hostname': 'web01', 'packages': ['nginx']}, '#cloud-config')
    header, body = text.split('\n', 1)
    assert header == '#cloud-config'
    assert json.loads(body) == {'hostname': 'web01', 'packages': ['nginx']}  # JSON is valid YAML
    assert json.loads(render_cloud_init({'version': 2})) == {'version': 2}
    with pytest.raises(XOError):
        render_cloud_init(['not', 'a', 'dict'])


def test_pick_ip():
    vm = {'mainIpAddress': 'fe80::1', 'addresses': {'0/ipv6/0': '2001:db8::5', '0/ipv4/0': '192.0.2.10',
                                                    '1/ipv4/0': '169.254.1.1'}}
    assert pick_ip(vm) == '192.0.2.10'
    assert pick_ip(vm, 'ipv6') == '2001:db8::5'
    assert pick_ip({'mainIpAddress': None, 'addresses': {}}) is None
    assert pick_ip({'addresses': {'0/ipv6/0': '2001:db8::5'}}, 'ipv4') is None
    assert pick_ip({'mainIpAddress': '198.51.100.7'}) == '198.51.100.7'


def test_vm_in():
    running = {'power_state': 'Running', 'addresses': {}}
    assert vm_in(running, 'running', need_ip=False) is running
    assert vm_in(running, 'running', need_ip=True) is None
    assert vm_in(dict(running, addresses={'0/ipv4/0': '192.0.2.1'}), 'running', need_ip=True)
    assert vm_in(running, 'halted', need_ip=False) is None


def test_pick_ip_in_network():
    vm = {'addresses': {'0/ipv4/0': '172.17.0.1', '1/ipv4/0': '10.10.3.4', '1/ipv6/0': '2001:db8::5'}}
    assert pick_ip(vm) == '172.17.0.1'  # device 0 first: a docker bridge wins without ip_network
    assert pick_ip(vm, network=ipaddress.ip_network('10.10.0.0/16')) == '10.10.3.4'
    assert pick_ip(vm, network=ipaddress.ip_network('2001:db8::/32')) == '2001:db8::5'
    assert pick_ip(vm, network=ipaddress.ip_network('192.0.2.0/24')) is None


def test_normalize_mac():
    assert normalize_mac('AA-BB-CC-00-11-22') == normalize_mac('aabb.cc00.1122') == 'aa:bb:cc:00:11:22'
    assert normalize_mac(None) is None
    with pytest.raises(XOError):
        normalize_mac('aa:bb')
