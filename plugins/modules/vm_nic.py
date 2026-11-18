#!/usr/bin/python
# Copyright (c) 2026 Vates
# GNU General Public License v3.0+ (see LICENSE or https://www.gnu.org/licenses/gpl-3.0.txt)

from __future__ import absolute_import, division, print_function

__metaclass__ = type

DOCUMENTATION = r'''
module: vm_nic
short_description: Add, update or remove a network interface (VIF) of a Xen Orchestra VM
description:
  - The interface is identified by its network, and by O(mac) when the VM has several interfaces on that network.
  - New interfaces are hot-plugged when the VM runs. Network and MAC of an existing interface cannot change,
    remove it and add a new one.
version_added: 0.1.0
author: Vates (@vatesfr)
extends_documentation_fragment: vates.xo.xo
options:
  vm:
    description: VM name or id.
    type: str
    required: true
  network:
    description: Network name or id.
    type: str
    required: true
  mac:
    description: MAC address, random for a new interface when omitted.
    type: str
  locking_mode:
    description: VIF locking mode.
    type: str
    choices: [network_default, locked, unlocked, disabled]
  rate_limit:
    description: Bandwidth limit in kB/s.
    type: int
  allowed_ipv4:
    description: IPv4 addresses allowed in locked mode.
    type: list
    elements: str
  allowed_ipv6:
    description: IPv6 addresses allowed in locked mode.
    type: list
    elements: str
  state:
    description: Whether the interface exists.
    type: str
    choices: [present, absent]
    default: present
'''

EXAMPLES = r'''
- name: Second interface on the storage VLAN
  vates.xo.vm_nic:
    vm: web01
    network: VLAN 42 storage
'''

RETURN = r'''
vif:
  description: The VIF.
  returned: state=present
  type: dict
'''

from ansible_collections.vates.xo.plugins.module_utils.xo import XOError, XOModule, changes as get_changes


def main():
    module = XOModule(dict(
        vm=dict(type='str', required=True),
        network=dict(type='str', required=True),
        mac=dict(type='str'),
        locking_mode=dict(type='str', choices=['network_default', 'locked', 'unlocked', 'disabled']),
        rate_limit=dict(type='int'),
        allowed_ipv4=dict(type='list', elements='str'),
        allowed_ipv6=dict(type='list', elements='str'),
        state=dict(type='str', default='present', choices=['present', 'absent']),
    ))
    p = module.params
    xo = module.xo

    def run():
        mac = normalize_mac(p['mac'])
        vm = xo.get('/vms/' + xo.resolve('vms', p['vm']))
        network = xo.resolve('networks', p['network'])
        vifs = [v for v in (xo.get('/vifs/' + i) for i in vm.get('VIFs', []))
                if v['$network'] == network and (mac is None or normalize_mac(v['MAC']) == mac)]
        if len(vifs) > 1:
            raise XOError('%d interfaces on this network, set mac' % len(vifs))
        vif = vifs[0] if vifs else None

        if p['state'] == 'absent':
            if vif and not module.check_mode:
                if vif.get('attached'):
                    xo.action('/vifs/%s/actions/disconnect' % vif['id'])
                xo.request('DELETE', '/vifs/' + vif['id'])
            module.exit_json(changed=bool(vif))

        desired = dict(lockingMode=p['locking_mode'], rateLimit=p['rate_limit'],
                       allowedIpv4Addresses=p['allowed_ipv4'], allowedIpv6Addresses=p['allowed_ipv6'])
        if vif is None:
            if module.check_mode:
                module.exit_json(changed=True)
            body = dict(vmId=vm['id'], networkId=network, MAC=mac, locking_mode=p['locking_mode'],
                        ipv4_allowed=p['allowed_ipv4'], ipv6_allowed=p['allowed_ipv6'])
            vif_id = xo.request('POST', '/vifs', body={k: v for k, v in body.items() if v is not None})['id']
            vif = xo.get('/vifs/' + vif_id)
            if p['rate_limit'] is not None:
                vif = xo.patch('vifs', vif_id, dict(rateLimit=p['rate_limit']))
            module.exit_json(changed=True, vif=vif)

        changes = get_changes(vif, desired)
        if not changes:
            module.exit_json(changed=False, vif=vif)
        diff = dict(before={k: vif.get(k) for k in changes}, after=changes)
        if not module.check_mode:
            vif = xo.patch('vifs', vif['id'], changes)
        module.exit_json(changed=True, vif=vif, changes=changes, diff=diff)

    module.run(run)


def normalize_mac(mac):
    """aa:bb:cc:dd:ee:ff from AA-BB-CC-DD-EE-FF, aabb.ccdd.eeff or aabbccddeeff."""
    if not mac:
        return None
    digits = ''.join(c for c in mac.lower() if c in '0123456789abcdef')
    if len(digits) != 12:
        raise XOError('invalid MAC address %r' % mac)
    return ':'.join(digits[i:i + 2] for i in range(0, 12, 2))


if __name__ == '__main__':
    main()
