#!/usr/bin/python
# Copyright (c) 2026 Vates
# GNU General Public License v3.0+ (see LICENSE or https://www.gnu.org/licenses/gpl-3.0.txt)

from __future__ import absolute_import, division, print_function

__metaclass__ = type

DOCUMENTATION = r'''
module: iso
short_description: Import an ISO from a URL into an ISO SR of Xen Orchestra, or delete it
description:
  - The ISO is identified by its name in the SR. An existing ISO is not downloaded again.
  - Needs XO 6.11 or later (REST API 0.43). The download is followed as an XO task, raise O(timeout) for big ISOs.
version_added: 0.1.0
author: Vates (@vatesfr)
extends_documentation_fragment: vates.xo.xo
options:
  name:
    description: ISO name in the SR, for example V(debian-13.2.0-amd64-netinst.iso).
    type: str
    required: true
  sr:
    description: ISO SR name or id.
    type: str
    required: true
  source_url:
    description:
      - HTTP or HTTPS URL of the ISO, required to import it. XO downloads it, the server must send a Content-Length.
      - Named O(source_url) because O(url) is the XO address.
    type: str
  state:
    description: Whether the ISO exists.
    type: str
    choices: [present, absent]
    default: present
'''

EXAMPLES = r'''
- name: Debian netinst in the ISO library
  vates.xo.iso:
    name: debian-13.2.0-amd64-netinst.iso
    sr: ISOs
    source_url: https://cdimage.debian.org/debian-cd/current/amd64/iso-cd/debian-13.2.0-amd64-netinst.iso
    timeout: 1800

- name: Install a VM from it
  vates.xo.vm:
    name: deb01
    template: Debian Trixie 13
    install_iso: debian-13.2.0-amd64-netinst.iso
'''

RETURN = r'''
vdi:
  description: The ISO VDI.
  returned: state=present
  type: dict
'''

from ansible_collections.vates.xo.plugins.module_utils.xo import XOError, XOModule


def main():
    module = XOModule(dict(
        name=dict(type='str', required=True),
        sr=dict(type='str', required=True),
        source_url=dict(type='str'),
        state=dict(type='str', default='present', choices=['present', 'absent']),
    ))
    p = module.params
    xo = module.xo

    def run():
        sr = xo.resolve('srs', p['sr'])
        found = [v for v in xo.find_all('vdis', p['name']) if v.get('$SR') == sr]
        if len(found) > 1:
            raise XOError('%d ISOs named %r in this SR' % (len(found), p['name']))
        vdi = found[0] if found else None
        if p['state'] == 'absent':
            if vdi and not module.check_mode:
                xo.request('DELETE', '/vdis/' + vdi['id'])
            module.exit_json(changed=bool(vdi))
        if vdi:
            module.exit_json(changed=False, vdi=vdi)
        if not p['source_url']:
            raise XOError('source_url is required to import ISO %r' % p['name'])
        if module.check_mode:
            module.exit_json(changed=True)
        # downloading can take minutes: follow it as a task
        result = xo.action('/srs/%s/actions/import_vdi_from_url' % sr, dict(url=p['source_url'], name_label=p['name']),
                           sync=False)
        vdi_id = result['id'] if isinstance(result, dict) else result
        vdi = xo.wait(lambda: xo.get('/vdis/' + vdi_id, ok_404=True), timeout=30, delay=1)
        module.exit_json(changed=True, vdi=vdi or {'id': vdi_id})

    module.run(run)


if __name__ == '__main__':
    main()
