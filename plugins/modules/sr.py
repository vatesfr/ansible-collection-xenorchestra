#!/usr/bin/python
# Copyright (c) 2026 Vates
# GNU General Public License v3.0+ (see LICENSE or https://www.gnu.org/licenses/gpl-3.0.txt)

from __future__ import absolute_import, division, print_function

__metaclass__ = type

DOCUMENTATION = r'''
module: sr
short_description: Create, forget or destroy a Xen Orchestra storage repository
description:
  - Creates an SR of any XCP-ng type from its O(device_config).
  - An existing SR is only updated for O(tags), XO REST cannot rename it.
version_added: 0.1.0
author: Vates (@vatesfr)
extends_documentation_fragment: vates.xo.xo
options:
  name:
    description: SR name_label.
    type: str
    required: true
  host:
    description: Host name or id the SR is created from. Required to create it.
    type: str
  type:
    description: SR driver, for example V(nfs), V(iso), V(ext), V(lvm), V(lvmoiscsi), V(smb), V(zfs).
    type: str
  device_config:
    description: 'Driver configuration, for NFS V({server: nas, serverpath: /export}).'
    type: dict
  content_type:
    description: V(iso) for ISO libraries, V(user) otherwise.
    type: str
  description:
    description: Description at creation.
    type: str
  tags:
    description: Tags of the SR, the list replaces the current tags.
    type: list
    elements: str
  state:
    description:
      - V(absent) destroys the SR and all its VDIs, V(forgotten) only detaches it from the pool.
    type: str
    choices: [present, absent, forgotten]
    default: present
'''

EXAMPLES = r'''
- name: NFS ISO library
  vates.xo.sr:
    name: ISOs
    host: xcp01
    type: iso
    content_type: iso
    device_config:
      location: nas:/export/iso
      type: nfs_iso
'''

RETURN = r'''
sr:
  description: The SR.
  returned: state=present
  type: dict
'''

from ansible_collections.vates.xo.plugins.module_utils.xo import XOError, XOModule


def main():
    module = XOModule(dict(
        name=dict(type='str', required=True),
        host=dict(type='str'),
        type=dict(type='str'),
        device_config=dict(type='dict'),
        content_type=dict(type='str'),
        description=dict(type='str'),
        tags=dict(type='list', elements='str'),
        state=dict(type='str', default='present', choices=['present', 'absent', 'forgotten']),
    ))
    p = module.params
    xo = module.xo

    def run():
        sr = xo.find('srs', name=p['name'])
        if p['state'] != 'present':
            if sr and not module.check_mode:
                if p['state'] == 'absent':
                    xo.request('DELETE', '/srs/' + sr['id'])
                else:
                    xo.action('/srs/%s/actions/forget' % sr['id'])
            module.exit_json(changed=bool(sr))
        if sr:
            changed = xo.set_tags('srs', sr, p['tags'], module.check_mode)
            module.exit_json(changed=changed, sr=xo.get('/srs/' + sr['id']))
        missing = [k for k in ('host', 'type', 'device_config') if not p[k]]
        if missing:
            raise XOError('%s required to create SR %s' % (', '.join(missing), p['name']))
        if module.check_mode:
            module.exit_json(changed=True)
        body = dict(hostId=xo.resolve('hosts', p['host']), SR_type=p['type'], name_label=p['name'],
                    device_config=p['device_config'], content_type=p['content_type'], name_description=p['description'])
        result = xo.request('POST', '/srs', body={k: v for k, v in body.items() if v is not None})
        sr = xo.get('/srs/' + (result['id'] if isinstance(result, dict) else result))
        xo.set_tags('srs', sr, p['tags'])
        module.exit_json(changed=True, sr=xo.get('/srs/' + sr['id']))

    module.run(run)


if __name__ == '__main__':
    main()
