#!/usr/bin/python
# Copyright (c) 2026 Vates
# GNU General Public License v3.0+ (see LICENSE or https://www.gnu.org/licenses/gpl-3.0.txt)

from __future__ import absolute_import, division, print_function

__metaclass__ = type

DOCUMENTATION = r'''
module: server
short_description: Connect an XCP-ng pool to Xen Orchestra
description:
  - Registers a pool master in XO and connects it, the server is identified by O(host).
  - Credentials of an existing server are not updated.
version_added: 0.1.0
author: Vates (@vatesfr)
extends_documentation_fragment: vates.xo.xo
options:
  host:
    description: Pool master address, optionally with a port.
    type: str
    required: true
  pool_username:
    description: XAPI user, usually V(root).
    type: str
    default: root
  pool_password:
    description: XAPI password. Required to add the server.
    type: str
  label:
    description: Label shown in XO.
    type: str
  allow_unauthorized:
    description: Accept a self-signed pool certificate.
    type: bool
    default: false
  state:
    description: V(present) also connects the server when it is disconnected.
    type: str
    choices: [present, absent]
    default: present
'''

EXAMPLES = r'''
- name: Add the lab pool
  vates.xo.server:
    host: 192.0.2.10
    pool_password: "{{ xcp_root_password }}"
    allow_unauthorized: true
'''

RETURN = r'''
server:
  description: The XO server entry.
  returned: state=present
  type: dict
'''

from ansible_collections.vates.xo.plugins.module_utils.xo import XOError, XOModule


def main():
    module = XOModule(dict(
        host=dict(type='str', required=True),
        pool_username=dict(type='str', default='root'),
        pool_password=dict(type='str', no_log=True),
        label=dict(type='str'),
        allow_unauthorized=dict(type='bool', default=False),
        state=dict(type='str', default='present', choices=['present', 'absent']),
    ))
    p = module.params
    xo = module.xo

    def run():
        found = [s for s in xo.list('servers') if s.get('host') == p['host']]
        server = found[0] if found else None
        if p['state'] == 'absent':
            if server and not module.check_mode:
                xo.request('DELETE', '/servers/' + server['id'])
            module.exit_json(changed=bool(server))
        changed = False
        if server is None:
            if not p['pool_password']:
                raise XOError('pool_password is required to add server %s' % p['host'])
            changed = True
            if module.check_mode:
                module.exit_json(changed=True)
            body = dict(host=p['host'], username=p['pool_username'], password=p['pool_password'],
                        allowUnauthorized=p['allow_unauthorized'])
            if p['label']:
                body['label'] = p['label']
            server = xo.get('/servers/' + xo.request('POST', '/servers', body=body)['id'])
        if server.get('status') != 'connected':
            changed = True
            if not module.check_mode:
                xo.action('/servers/%s/actions/connect' % server['id'])
                server = xo.get('/servers/' + server['id'])
        module.exit_json(changed=changed, server=server)

    module.run(run)


if __name__ == '__main__':
    main()
