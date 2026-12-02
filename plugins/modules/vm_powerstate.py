#!/usr/bin/python
# Copyright (c) 2026 Vates
# GNU General Public License v3.0+ (see LICENSE or https://www.gnu.org/licenses/gpl-3.0.txt)

from __future__ import absolute_import, division, print_function

__metaclass__ = type

DOCUMENTATION = r'''
module: vm_powerstate
short_description: Start, stop, reboot, suspend or pause a Xen Orchestra VM
description:
  - Brings a VM to the requested power state, does nothing when it is already there.
version_added: 0.1.0
author: Vates (@vatesfr)
extends_documentation_fragment: vates.xo.xo
options:
  name:
    description: VM name_label. Mutually exclusive with O(uuid).
    type: str
  uuid:
    description: VM id.
    type: str
  state:
    description:
      - V(rebooted) always reboots a running VM (and starts a halted one), so it always reports a change.
    type: str
    required: true
    choices: [running, halted, suspended, paused, rebooted]
  wait_for_ip:
    description:
      - With O(state=running) or O(state=rebooted), wait until the guest agent reports an IP address,
        also when the VM was already running.
      - Link-local addresses are ignored. Needs the guest tools (xe-guest-utilities) in the VM.
    type: bool
    default: false
  ip_version:
    description: Address family O(wait_for_ip) waits for.
    type: str
    choices: [any, ipv4, ipv6]
    default: any
  ip_network:
    description:
      - Wait for an address inside this network (CIDR, for example V(192.0.2.0/24)), implies O(wait_for_ip).
      - Useful when the guest reports several addresses (docker bridge, second NIC) before the expected one.
    type: str
  force:
    description:
      - Use hard shutdown/reboot instead of a clean one.
      - Clean shutdown and reboot need the guest agent (PV drivers), unless O(force) is set. Suspend always needs it.
        Without the agent, the module waits up to 2 minutes for XO to detect it, then fails instead of hanging.
    type: bool
    default: false
'''

EXAMPLES = r'''
- name: Start a VM and wait for its IP
  vates.xo.vm_powerstate:
    name: web01
    state: running
    wait_for_ip: true
  register: web01

- name: Start and wait for the address on the admin network
  vates.xo.vm_powerstate:
    name: web01
    state: running
    ip_network: 10.10.0.0/16

- name: Power off, even without guest tools
  vates.xo.vm_powerstate:
    name: web01
    state: halted
    force: true
'''

RETURN = r'''
vm:
  description: The VM after the operation.
  returned: success
  type: dict
ip:
  description: Address found by O(wait_for_ip), V(ipv4) addresses first when O(ip_version=any).
  returned: wait_for_ip is true or ip_network is set
  type: str
  sample: 192.0.2.10
power_state:
  description: Final power state.
  returned: success
  type: str
  sample: running
'''

import ipaddress

from ansible_collections.vates.xo.plugins.module_utils.xo import POWER_STATES, XOError, XOModule

# (current state, wanted state) -> action, hard variant when force
TRANSITIONS = {
    ('halted', 'running'): 'start',
    ('suspended', 'running'): 'resume',
    ('paused', 'running'): 'unpause',
    ('running', 'halted'): 'clean_shutdown',
    ('paused', 'halted'): 'hard_shutdown',
    ('suspended', 'halted'): 'hard_shutdown',
    ('running', 'suspended'): 'suspend',
    ('running', 'paused'): 'pause',
    ('running', 'rebooted'): 'clean_reboot',
    ('halted', 'rebooted'): 'start',
}

# waits on the guest OS (clean_*) or writes the whole RAM to the SR (suspend): follow them as tasks
LONG_ACTIONS = ('clean_shutdown', 'clean_reboot', 'suspend')
# the guest has to cooperate
NEEDS_AGENT = LONG_ACTIONS


def main():
    module = XOModule(dict(
        name=dict(type='str'),
        uuid=dict(type='str'),
        state=dict(type='str', required=True, choices=['running', 'halted', 'suspended', 'paused', 'rebooted']),
        force=dict(type='bool', default=False),
        wait_for_ip=dict(type='bool', default=False),
        ip_version=dict(type='str', default='any', choices=['any', 'ipv4', 'ipv6']),
        ip_network=dict(type='str'),
    ), mutually_exclusive=[('name', 'uuid')], required_one_of=[('name', 'uuid')])
    p = module.params
    xo = module.xo

    def run():
        vm = xo.find('vms', name=p['name'], uuid=p['uuid'])
        if vm is None:
            raise XOError('VM %s not found' % (p['name'] or p['uuid']))
        current = POWER_STATES[vm['power_state']]
        want = p['state']
        final = 'running' if want == 'rebooted' else want
        need_ip = bool(p['wait_for_ip'] or p['ip_network']) and final == 'running'
        try:
            network = ipaddress.ip_network(p['ip_network'], strict=False) if p['ip_network'] else None
        except ValueError as e:
            raise XOError('ip_network: %s' % e)
        action = None
        if current != want:
            action = TRANSITIONS.get((current, want))
            if action is None:
                raise XOError('cannot go from %s to %s' % (current, want))
            if p['force']:
                action = action.replace('clean_', 'hard_')
            if module.check_mode:
                module.exit_json(changed=True, vm=vm, power_state=current, action=action)
            if action in NEEDS_AGENT and not vm.get('pvDriversDetected'):
                # right after boot the agent is not up yet
                if not xo.wait(lambda: xo.get('/vms/' + vm['id']).get('pvDriversDetected'), timeout=min(120, xo.timeout)):
                    raise XOError('%s needs the guest agent (PV drivers / xe-guest-utilities) and XO does not detect it, '
                                  'install it in the VM or set force: true' % action)
            xo.action('/vms/%s/actions/%s' % (vm['id'], action), sync=action not in LONG_ACTIONS)
        if action or need_ip:
            # XO object cache can lag a moment behind XAPI, and the IP comes later from the guest agent
            # ponytail: after a reboot the previous IP may still be reported until the agent refreshes it
            vm = xo.wait(lambda: vm_in(xo.get('/vms/' + vm['id']), final, need_ip, p['ip_version'], network))
            if not vm:
                raise XOError('VM did not reach %s%s within %ss' % (final, ' with an IP' if need_ip else '', xo.timeout))
        result = dict(changed=bool(action), vm=vm, power_state=final)
        if action:
            result['action'] = action
        if need_ip:
            result['ip'] = pick_ip(vm, p['ip_version'], network)
        module.exit_json(**result)

    module.run(run)


def pick_ip(vm, version='any', network=None):
    """First usable address reported by the guest agent, IPv4 first, link-local ignored, inside network if set."""
    candidates = [vm.get('mainIpAddress')] + [vm['addresses'][k] for k in sorted(vm.get('addresses') or {})]
    found = []
    for ip in candidates:
        if not ip or ip in found or ip.startswith('169.254.') or ip.lower().startswith('fe80:'):
            continue
        family = 'ipv6' if ':' in ip else 'ipv4'
        if version in ('any', family) and (network is None or in_network(ip, network)):
            found.append(ip)
    found.sort(key=lambda ip: ':' in ip)  # stable: keeps XO order inside each family
    return found[0] if found else None


def in_network(ip, network):
    try:
        return ipaddress.ip_address(ip) in network
    except ValueError:
        return False


def vm_in(vm, state, need_ip, ip_version='any', network=None):
    if POWER_STATES[vm['power_state']] == state and (not need_ip or pick_ip(vm, ip_version, network)):
        return vm
    return None


if __name__ == '__main__':
    main()
