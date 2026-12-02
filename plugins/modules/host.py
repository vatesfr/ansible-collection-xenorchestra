#!/usr/bin/python
# Copyright (c) 2026 Vates
# GNU General Public License v3.0+ (see LICENSE or https://www.gnu.org/licenses/gpl-3.0.txt)

from __future__ import absolute_import, division, print_function

__metaclass__ = type

DOCUMENTATION = r'''
module: host
short_description: Enable, disable (maintenance), reboot or shut down an XCP-ng host through Xen Orchestra
description:
  - Each option is applied only when the host is not already in the requested state.
version_added: 0.1.0
author: Vates (@vatesfr)
extends_documentation_fragment: vates.xo.xo
options:
  name:
    description: Host name_label. Mutually exclusive with O(uuid).
    type: str
  uuid:
    description: Host id.
    type: str
  state:
    description:
      - V(disabled) stops new VMs from starting on the host, with O(evacuate) its VMs are migrated away (maintenance).
      - V(rebooted) always reboots and waits for the host to come back enabled.
    type: str
    choices: [enabled, disabled, rebooted, halted]
  evacuate:
    description: With O(state=disabled), migrate the running VMs to other hosts.
    type: bool
    default: false
  restart_toolstack:
    description: Restart XAPI on the host, always reports a change.
    type: bool
    default: false
  tags:
    description: Tags of the host, the list replaces the current tags.
    type: list
    elements: str
  management_pif:
    description:
      - Interface carrying the host management IP, a device name such as V(eth1) or a PIF id. When another PIF
        carries it, its static IP configuration is moved to this one (XO 6.11 or later).
      - The target PIF must be attached and have no IP configuration.
    type: str
'''

EXAMPLES = r'''
- name: Maintenance mode
  vates.xo.host:
    name: xcp01
    state: disabled
    evacuate: true

- name: Management on the second NIC
  vates.xo.host:
    name: xcp01
    management_pif: eth1

- name: Back in service
  vates.xo.host:
    name: xcp01
    state: enabled
'''

RETURN = r'''
host:
  description: The host after the operation.
  returned: success
  type: dict
'''

from ansible_collections.vates.xo.plugins.module_utils.xo import XOError, XOModule


def main():
    module = XOModule(dict(
        name=dict(type='str'),
        uuid=dict(type='str'),
        state=dict(type='str', choices=['enabled', 'disabled', 'rebooted', 'halted']),
        evacuate=dict(type='bool', default=False),
        restart_toolstack=dict(type='bool', default=False),
        tags=dict(type='list', elements='str'),
        management_pif=dict(type='str'),
    ), mutually_exclusive=[('name', 'uuid')], required_one_of=[('name', 'uuid')])
    p = module.params
    xo = module.xo

    def run():
        host = xo.find('hosts', name=p['name'], uuid=p['uuid'])
        if host is None:
            raise XOError('host %s not found' % (p['name'] or p['uuid']))
        path = '/hosts/%s/actions/' % host['id']
        changed = xo.set_tags('hosts', host, p['tags'], module.check_mode)
        state = p['state']
        running = host['power_state'] == 'Running'
        if state == 'enabled' and not host['enabled']:
            changed = True
            if not module.check_mode:
                xo.action(path + 'enable')
        elif state == 'disabled' and host['enabled']:
            changed = True
            if not module.check_mode:
                # evacuating migrates every VM away: minutes, follow it as a task
                xo.action(path + 'disable', dict(evacuate=True) if p['evacuate'] else {}, sync=not p['evacuate'])
        elif state == 'halted' and running:
            changed = True
            if not module.check_mode:
                xo.action(path + 'clean_shutdown', sync=False)  # evacuates first
        elif state == 'rebooted':
            changed = True
            if not module.check_mode:
                started = host.get('startTime')
                xo.action(path + 'clean_reboot', sync=False)  # evacuates first
                if not xo.wait(lambda: back_up(xo, host['id'], started), delay=10):
                    raise XOError('host did not come back within %ss' % xo.timeout)
        if p['management_pif']:
            pifs = [x for x in xo.list('pifs', fields='id,device,vlan,management,$host') if x.get('$host') == host['id']]
            target = [x for x in pifs if x['id'] == p['management_pif']
                      or (x.get('device') == p['management_pif'] and x.get('vlan', -1) == -1)]
            if not target:
                raise XOError('no interface %s on host %s' % (p['management_pif'], host['name_label']))
            if not target[0].get('management'):
                changed = True
                if not module.check_mode:
                    xo.action(path + 'move_management_ip', dict(pifId=target[0]['id']))
        if p['restart_toolstack']:
            changed = True
            if not module.check_mode:
                xo.action(path + 'restart_toolstack')
        want = {'enabled': True, 'disabled': False}.get(state)
        if want is None or module.check_mode:
            host = xo.get('/hosts/' + host['id'])
        else:  # XO object cache follows XAPI events
            host = xo.wait(lambda: enabled_is(xo, host['id'], want), timeout=30, delay=1) or xo.get('/hosts/' + host['id'])
        module.exit_json(changed=changed, host=host)

    module.run(run)


def enabled_is(xo, host_id, want):
    host = xo.get('/hosts/' + host_id)
    return host if host['enabled'] == want else None


def back_up(xo, host_id, started):
    try:
        host = xo.get('/hosts/' + host_id)
    except XOError:  # XO reconnecting to the pool
        return None
    return host['enabled'] and host['power_state'] == 'Running' and host.get('startTime') != started


if __name__ == '__main__':
    main()
