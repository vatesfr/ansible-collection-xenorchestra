#!/usr/bin/python
# Copyright (c) 2026 Vates
# GNU General Public License v3.0+ (see LICENSE or https://www.gnu.org/licenses/gpl-3.0.txt)

from __future__ import absolute_import, division, print_function

__metaclass__ = type

DOCUMENTATION = r'''
module: network
short_description: Create or delete a Xen Orchestra network (VLAN, bond or internal)
description:
  - With O(vlan) and O(pif), creates a VLAN network on every host of the pool.
  - With O(bond_pifs), creates a bonded network on every host of the pool.
  - Otherwise creates an internal (host-only, no PIF) network.
  - An existing network is only updated for O(tags), XO REST cannot rename it or change its MTU.
  - Deleting a network also destroys its VLAN or bond PIFs.
version_added: 0.1.0
author: Vates (@vatesfr)
extends_documentation_fragment: vates.xo.xo
options:
  name:
    description: Network name_label, unique in the pool.
    type: str
    required: true
  pool:
    description: Pool name or id, required when XO manages several pools.
    type: str
  description:
    description: Description at creation.
    type: str
  vlan:
    description: VLAN tag, requires O(pif).
    type: int
  pif:
    description: Physical interface carrying the VLAN, a PIF id or a device name such as V(eth1).
    type: str
  bond_pifs:
    description: Interfaces to bond, PIF ids or device names such as V(eth1).
    type: list
    elements: str
  bond_mode:
    description: Bond mode.
    type: str
    choices: [active-backup, balance-slb, lacp]
    default: active-backup
  mtu:
    description: MTU at creation.
    type: int
  nbd:
    description: Enable NBD on the network at creation.
    type: bool
  tags:
    description: Tags of the network, the list replaces the current tags.
    type: list
    elements: str
  state:
    description: Whether the network exists.
    type: str
    choices: [present, absent]
    default: present
'''

EXAMPLES = r'''
- name: VLAN 42 on eth1
  vates.xo.network:
    name: storage
    vlan: 42
    pif: eth1

- name: LACP bond
  vates.xo.network:
    name: bond0
    bond_pifs: [eth2, eth3]
    bond_mode: lacp
    mtu: 9000
'''

RETURN = r'''
network:
  description: The network.
  returned: state=present
  type: dict
'''

from ansible_collections.vates.xo.plugins.module_utils.xo import XOError, XOModule, is_uuid


def main():
    module = XOModule(dict(
        name=dict(type='str', required=True),
        pool=dict(type='str'),
        description=dict(type='str'),
        vlan=dict(type='int'),
        pif=dict(type='str'),
        bond_pifs=dict(type='list', elements='str'),
        bond_mode=dict(type='str', default='active-backup', choices=['active-backup', 'balance-slb', 'lacp']),
        mtu=dict(type='int'),
        nbd=dict(type='bool'),
        tags=dict(type='list', elements='str'),
        state=dict(type='str', default='present', choices=['present', 'absent']),
    ), required_together=[('vlan', 'pif')], mutually_exclusive=[('pif', 'bond_pifs')])
    p = module.params
    xo = module.xo

    def run():
        pool = get_pool(xo, p['pool'])
        net = xo.find('networks', name=p['name'], filter='$pool:%s' % pool['id'])
        if p['state'] == 'absent':
            if net and not module.check_mode:
                xo.request('DELETE', '/networks/' + net['id'])
            module.exit_json(changed=bool(net))
        if net:
            changed = xo.set_tags('networks', net, p['tags'], module.check_mode)
            module.exit_json(changed=changed, network=xo.get('/networks/' + net['id']))
        if module.check_mode:
            module.exit_json(changed=True)
        body = dict(name=p['name'], description=p['description'], mtu=p['mtu'], nbd=p['nbd'])
        if p['pif']:
            action = 'create_network'
            body.update(pif=pif_id(xo, pool, p['pif']), vlan=p['vlan'])
        elif p['bond_pifs']:
            action = 'create_bonded_network'
            body.update(pifIds=[pif_id(xo, pool, x) for x in p['bond_pifs']], bondMode=p['bond_mode'])
        else:
            action = 'create_internal_network'
        result = xo.action('/pools/%s/actions/%s' % (pool['id'], action), {k: v for k, v in body.items() if v is not None})
        net = xo.get('/networks/' + (result['id'] if isinstance(result, dict) else result))
        xo.set_tags('networks', net, p['tags'])
        module.exit_json(changed=True, network=xo.get('/networks/' + net['id']))

    module.run(run)


def get_pool(xo, ref):
    if ref:
        return xo.get('/pools/' + xo.resolve('pools', ref))
    pools = xo.list('pools')
    if len(pools) != 1:
        raise XOError('XO manages %d pools, set pool' % len(pools))
    return pools[0]


def pif_id(xo, pool, ref):
    """PIF id from an id or a physical device name on the pool master."""
    if is_uuid(ref):
        return ref
    pifs = [x for x in xo.list('pifs', fields='id,device,$host,vlan')
            if x['$host'] == pool['master'] and x['device'] == ref and x.get('vlan', -1) == -1]
    if not pifs:
        raise XOError('no physical interface %s on the pool master' % ref)
    return pifs[0]['id']


if __name__ == '__main__':
    main()
