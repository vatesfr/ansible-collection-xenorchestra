#!/usr/bin/python
# Copyright (c) 2026 Vates
# GNU General Public License v3.0+ (see LICENSE or https://www.gnu.org/licenses/gpl-3.0.txt)

from __future__ import absolute_import, division, print_function

__metaclass__ = type

DOCUMENTATION = r'''
module: info
short_description: List Xen Orchestra objects (VMs, templates, hosts, pools, SRs, VDIs, networks...)
description:
  - Read any collection of the XO REST API, optionally filtered by name, uuid or an XO filter expression.
  - Never fails when nothing matches, returns an empty list.
version_added: 0.1.0
author: Vates (@vatesfr)
extends_documentation_fragment: vates.xo.xo
options:
  type:
    description: REST collection to read.
    type: str
    required: true
    choices: [vms, vm-templates, vm-snapshots, vm-controllers, hosts, pools, srs, vdis, vdi-snapshots, vbds, vifs,
              networks, pifs, pbds, pcis, pgpus, tasks, users, groups, servers, messages, alarms,
              backup-jobs, backup-repositories, backup-logs, schedules, proxies]
  name:
    description: Exact C(name_label) to match.
    type: str
  uuid:
    description: Object id.
    type: str
  filter:
    description:
      - XO filter expression, for example V(power_state:Running tags:prod). Combined with O(name).
    type: str
  fields:
    description: Comma separated fields to return.
    type: str
    default: '*'
  limit:
    description: Maximum number of objects returned by XO.
    type: int
'''

EXAMPLES = r'''
- name: Running VMs tagged prod
  vates.xo.info:
    url: https://xo.example.org
    token: "{{ xo_token }}"
    type: vms
    filter: "power_state:Running tags:prod"
    fields: id,name_label,mainIpAddress
  register: prod_vms

- name: One SR by name
  vates.xo.info:
    type: srs
    name: Local storage
'''

RETURN = r'''
objects:
  description: Matching objects as returned by the XO REST API.
  returned: always
  type: list
  elements: dict
'''

from ansible_collections.vates.xo.plugins.module_utils.xo import XOModule


def main():
    module = XOModule(dict(
        type=dict(type='str', required=True, choices=[
            'vms', 'vm-templates', 'vm-snapshots', 'vm-controllers', 'hosts', 'pools', 'srs', 'vdis',
            'vdi-snapshots', 'vbds', 'vifs', 'networks', 'pifs', 'pbds', 'pcis', 'pgpus', 'tasks', 'users',
            'groups', 'servers', 'messages', 'alarms', 'backup-jobs', 'backup-repositories', 'backup-logs',
            'schedules', 'proxies']),
        name=dict(type='str'),
        uuid=dict(type='str'),
        filter=dict(type='str'),
        fields=dict(type='str', default='*'),
        limit=dict(type='int'),
    ), mutually_exclusive=[('uuid', 'name'), ('uuid', 'filter')])
    p = module.params

    def run():
        if p['uuid']:
            obj = module.xo.get('/%s/%s' % (p['type'], p['uuid']), ok_404=True)
            objects = [obj] if obj else []
        elif p['name']:
            fields = p['fields'] if p['fields'] == '*' else p['fields'] + ',name_label'
            objects = module.xo.find_all(p['type'], p['name'], p['filter'], fields)
        else:
            objects = module.xo.list(p['type'], filter=p['filter'], fields=p['fields'], limit=p['limit'])
        module.exit_json(changed=False, objects=objects)

    module.run(run)


if __name__ == '__main__':
    main()
