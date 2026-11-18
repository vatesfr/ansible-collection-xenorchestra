#!/usr/bin/python
# Copyright (c) 2026 Vates
# GNU General Public License v3.0+ (see LICENSE or https://www.gnu.org/licenses/gpl-3.0.txt)

from __future__ import absolute_import, division, print_function

__metaclass__ = type

DOCUMENTATION = r'''
module: backup_repository
short_description: Manage Xen Orchestra backup repositories (remotes)
description:
  - Repositories are identified by name. V(absent) forgets the repository, the backups on it are kept.
version_added: 0.1.0
author: Vates (@vatesfr)
extends_documentation_fragment: vates.xo.xo
options:
  name:
    description: Repository name.
    type: str
    required: true
  location:
    description:
      - Repository URL, for example V(nfs://nas:/export/backups), V(file:///mnt/backups),
        V(smb://user:password@host\\\\share) or V(s3://key:secret@host/bucket). Required to create it.
      - Named O(location) because O(url) is the XO address.
    type: str
  options:
    description: Mount options.
    type: str
  enabled:
    description: Whether backup jobs can use the repository.
    type: bool
  state:
    description: Whether the repository exists.
    type: str
    choices: [present, absent]
    default: present
'''

EXAMPLES = r'''
- name: NFS backup repository
  vates.xo.backup_repository:
    name: nas
    location: nfs://nas.example.org:/export/xo
    enabled: true
'''

RETURN = r'''
backup_repository:
  description: The repository.
  returned: state=present
  type: dict
'''

from ansible_collections.vates.xo.plugins.module_utils.xo import XOError, XOModule, changes as get_changes


def main():
    module = XOModule(dict(
        name=dict(type='str', required=True),
        location=dict(type='str', no_log=False),
        options=dict(type='str'),
        enabled=dict(type='bool'),
        state=dict(type='str', default='present', choices=['present', 'absent']),
    ))
    p = module.params
    xo = module.xo

    def run():
        repo = xo.find('backup-repositories', name=p['name'], key='name')
        if p['state'] == 'absent':
            if repo and not module.check_mode:
                xo.action('/backup-repositories/%s/actions/forget' % repo['id'])
            module.exit_json(changed=bool(repo))
        desired = dict(url=p['location'], options=p['options'], enabled=p['enabled'])
        created = repo is None
        if created:
            if not p['location']:
                raise XOError('location is required to create backup repository %s' % p['name'])
            if module.check_mode:
                module.exit_json(changed=True)
            body = dict(name=p['name'], url=p['location'], options=p['options'])
            repo_id = xo.request('POST', '/backup-repositories',
                                 body={k: v for k, v in body.items() if v is not None})['id']
            repo = xo.get('/backup-repositories/' + repo_id)
        changes = get_changes(repo, desired)
        if changes and not module.check_mode:
            xo.request('PATCH', '/backup-repositories/' + repo['id'], body=changes)
            repo = xo.get('/backup-repositories/' + repo['id'])
        module.exit_json(changed=created or bool(changes), backup_repository=repo)

    module.run(run)


if __name__ == '__main__':
    main()
