# Copyright (c) 2026 Vates
# GNU General Public License v3.0+ (see LICENSE or https://www.gnu.org/licenses/gpl-3.0.txt)

from __future__ import absolute_import, division, print_function

__metaclass__ = type

DOCUMENTATION = r'''
name: xo
short_description: Xen Orchestra VMs inventory
description:
  - VMs from the XO REST API, grouped by pool, host, power state and tag.
  - The inventory file name must end with C(xo.yml) or C(xo.yaml).
version_added: 0.1.0
author: Vates (@vatesfr)
extends_documentation_fragment:
  - constructed
  - inventory_cache
options:
  plugin:
    description: Must be V(vates.xo.xo).
    required: true
    choices: [vates.xo.xo]
  url:
    description: Xen Orchestra URL.
    type: str
    required: true
    env: [{name: XO_URL}]
  token:
    description: XO authentication token.
    type: str
    env: [{name: XO_TOKEN}]
  username:
    description: XO user, with O(password).
    type: str
    env: [{name: XO_USERNAME}]
  password:
    description: Password of O(username).
    type: str
    env: [{name: XO_PASSWORD}]
  validate_certs:
    description: Verify the XO TLS certificate.
    type: bool
    default: true
    env: [{name: XO_VALIDATE_CERTS}]
  filter:
    description: XO filter expression applied to VMs, for example V(power_state:Running tags:prod).
    type: str
  hostnames:
    description: Inventory hostname, V(name) falls back to the uuid for duplicate names.
    type: str
    choices: [name, uuid]
    default: name
'''

EXAMPLES = r'''
# xo.yml
plugin: vates.xo.xo
url: https://xo.example.org
filter: power_state:Running
keyed_groups:
  - key: xo_os_version.distro | default('unknown')
    prefix: os
'''

import re

from ansible.errors import AnsibleError
from ansible.plugins.inventory import BaseInventoryPlugin, Cacheable, Constructable
from ansible_collections.vates.xo.plugins.module_utils.xo import POWER_STATES, XOClient, XOError

VM_FIELDS = 'id,name_label,name_description,power_state,mainIpAddress,addresses,tags,$pool,$container,CPUs,memory,os_version'


def safe(name):
    return re.sub(r'[^A-Za-z0-9_]', '_', name).lower()


class InventoryModule(BaseInventoryPlugin, Constructable, Cacheable):
    NAME = 'vates.xo.xo'

    def verify_file(self, path):
        return super(InventoryModule, self).verify_file(path) and path.endswith(('xo.yml', 'xo.yaml'))

    def parse(self, inventory, loader, path, cache=True):
        super(InventoryModule, self).parse(inventory, loader, path, cache)
        self._read_config_data(path)
        key = self.get_cache_key(path)
        use_cache = self.get_option('cache') and cache
        data = None
        if use_cache:
            try:
                data = self._cache[key]
            except KeyError:
                pass
        if data is None:
            data = self._fetch()
            if self.get_option('cache'):
                self._cache[key] = data
        self._populate(data)

    def _fetch(self):
        try:
            xo = XOClient(**{k: self.get_option(k) for k in ('url', 'token', 'username', 'password', 'validate_certs')})
            return dict(
                vms=xo.list('vms', filter=self.get_option('filter'), fields=VM_FIELDS),
                pools={p['id']: p['name_label'] for p in xo.list('pools', fields='id,name_label')},
                hosts={h['id']: h['name_label'] for h in xo.list('hosts', fields='id,name_label')},
            )
        except XOError as e:
            raise AnsibleError('Xen Orchestra: %s' % e)

    def _populate(self, data):
        names = [vm['name_label'] for vm in data['vms']]
        strict = self.get_option('strict')
        for vm in data['vms']:
            name = vm['name_label']
            if self.get_option('hostnames') == 'uuid' or names.count(name) > 1:
                name = vm['id']
            self.inventory.add_host(name)
            hostvars = dict(
                xo_uuid=vm['id'],
                xo_name=vm['name_label'],
                xo_description=vm.get('name_description'),
                xo_power_state=POWER_STATES.get(vm['power_state'], vm['power_state']),
                xo_tags=vm.get('tags', []),
                xo_pool=data['pools'].get(vm['$pool']),
                xo_host=data['hosts'].get(vm['$container']),
                xo_cpus=vm.get('CPUs', {}).get('number'),
                xo_memory=(vm.get('memory', {}).get('dynamic') or [None, None])[1],
                xo_addresses=vm.get('addresses', {}),
                xo_os_version=vm.get('os_version') or {},
            )
            if vm.get('mainIpAddress'):
                hostvars['ansible_host'] = vm['mainIpAddress']
            for k, v in hostvars.items():
                self.inventory.set_variable(name, k, v)

            groups = ['xo_' + hostvars['xo_power_state']] + ['xo_tag_' + safe(t) for t in hostvars['xo_tags'] if t]
            if hostvars['xo_pool']:
                groups.append('xo_pool_' + safe(hostvars['xo_pool']))
            if hostvars['xo_host']:
                groups.append('xo_host_' + safe(hostvars['xo_host']))
            for group in groups:
                self.inventory.add_group(group)
                self.inventory.add_child(group, name)

            self._set_composite_vars(self.get_option('compose'), hostvars, name, strict=strict)
            self._add_host_to_composed_groups(self.get_option('groups'), hostvars, name, strict=strict)
            self._add_host_to_keyed_groups(self.get_option('keyed_groups'), hostvars, name, strict=strict)
