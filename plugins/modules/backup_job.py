#!/usr/bin/python
# Copyright (c) 2026 Vates
# GNU General Public License v3.0+ (see LICENSE or https://www.gnu.org/licenses/gpl-3.0.txt)

from __future__ import absolute_import, division, print_function

__metaclass__ = type

DOCUMENTATION = r'''
module: backup_job
short_description: Manage Xen Orchestra backup jobs and their schedules
description:
  - VM backup (full or delta), metadata backup and mirror backup jobs, identified by name, with their schedules.
  - Needs XO 6.11 or later (REST API 0.43) and an XO admin account.
  - O(settings) and O(schedules[].settings) only compare and change the keys they give, other keys are kept.
  - O(schedules) is declarative, schedules of the job left out are deleted. Leave it unset to leave them untouched.
version_added: 0.1.0
author: Vates (@vatesfr)
extends_documentation_fragment: vates.xo.xo
options:
  name:
    description: Job name, unique among backup jobs.
    type: str
    required: true
  type:
    description: V(vm) backs VMs up, V(metadata) backs XO and pool metadata up, V(mirror) copies a repository.
    type: str
    choices: [vm, metadata, mirror]
    default: vm
  mode:
    description: Full or incremental (delta) backups, required to create a V(vm) or V(mirror) job.
    type: str
    choices: [full, delta]
  vms:
    description:
      - VMs to back up, required to create a V(vm) job.
      - 'A list of VM names or ids, or an XO selector as is, for example
        V({type: VM, tags: {__and: [[prod]]}}) to back up every VM tagged C(prod) (smart mode).'
    type: raw
  remotes:
    description: Backup repositories (names or ids) the backups go to.
    type: list
    elements: str
  srs:
    description: SRs (names or ids) receiving disaster recovery or continuous replication copies.
    type: list
    elements: str
  pools:
    description: Pools (names or ids) whose metadata a V(metadata) job backs up.
    type: list
    elements: str
  xo_metadata:
    description: Whether a V(metadata) job also backs up the XO configuration.
    type: bool
  source_remote:
    description: Backup repository (name or id) a V(mirror) job copies from.
    type: str
  compression:
    description: Compression of full backups, V('') for none.
    type: str
    choices: ['', zstd, native]
  proxy:
    description: Id of the XO proxy running the job.
    type: str
  settings:
    description:
      - 'Job settings, for example V({reportWhen: failure, concurrency: 2, timezone: Europe/Paris}).'
    type: dict
  schedules:
    description: Schedules of the job, identified by name.
    type: list
    elements: dict
    suboptions:
      name:
        description: Schedule name, unique within the job.
        type: str
        required: true
      cron:
        description: Cron pattern, for example V(0 2 * * *).
        type: str
        required: true
      enabled:
        description: Whether the schedule runs.
        type: bool
        default: true
      timezone:
        description: Timezone of the cron pattern, for example V(Europe/Paris).
        type: str
      settings:
        description:
          - 'Settings of this schedule, for example V({exportRetention: 7, snapshotRetention: 2}) for a V(vm) job.'
        type: dict
  state:
    description: V(absent) deletes the job and its schedules, the backups themselves are kept.
    type: str
    choices: [present, absent]
    default: present
'''

EXAMPLES = r'''
- name: Nightly delta backup of the production VMs, 7 kept
  vates.xo.backup_job:
    name: prod nightly
    mode: delta
    vms: {type: VM, tags: {__and: [[prod]]}}
    remotes: [nas]
    settings:
      reportWhen: failure
      timezone: Europe/Paris
    schedules:
      - name: nightly
        cron: 0 2 * * *
        timezone: Europe/Paris
        settings: {exportRetention: 7}

- name: Weekly full backup of two VMs
  vates.xo.backup_job:
    name: db weekly
    mode: full
    vms: [db01, db02]
    remotes: [nas]
    compression: zstd
    schedules:
      - {name: weekly, cron: 0 3 * * 0, settings: {exportRetention: 4}}

- name: XO and pool metadata
  vates.xo.backup_job:
    name: metadata
    type: metadata
    xo_metadata: true
    pools: [prod]
    remotes: [nas]
    schedules:
      - {name: daily, cron: 0 1 * * *, settings: {retentionXoMetadata: 7, retentionPoolMetadata: 7}}
'''

RETURN = r'''
job:
  description: The backup job.
  returned: state=present
  type: dict
schedules:
  description: Schedules of the job.
  returned: state=present
  type: list
  elements: dict
'''

import copy

from ansible_collections.vates.xo.plugins.module_utils.xo import XOError, XOModule

API_TYPES = {'vm': 'backup', 'metadata': 'metadataBackup', 'mirror': 'mirrorBackup'}


def ids_selector(ids):
    return {'id': {'__or': sorted(ids)}}


def canonical(selector):
    """Selectors compare with their id lists sorted."""
    if isinstance(selector, dict) and isinstance(selector.get('id'), dict) \
            and isinstance(selector['id'].get('__or'), list):
        return {'id': {'__or': sorted(selector['id']['__or'])}}
    return selector


def merged(current, desired):
    """current with the keys of desired, None when that changes nothing."""
    current = current or {}
    if all(current.get(k) == v for k, v in desired.items()):
        return None
    return dict(current, **desired)


def main():
    module = XOModule(dict(
        name=dict(type='str', required=True),
        type=dict(type='str', default='vm', choices=['vm', 'metadata', 'mirror']),
        mode=dict(type='str', choices=['full', 'delta']),
        vms=dict(type='raw'),
        remotes=dict(type='list', elements='str'),
        srs=dict(type='list', elements='str'),
        pools=dict(type='list', elements='str'),
        xo_metadata=dict(type='bool'),
        source_remote=dict(type='str'),
        compression=dict(type='str', choices=['', 'zstd', 'native']),
        proxy=dict(type='str'),
        settings=dict(type='dict'),
        schedules=dict(type='list', elements='dict', options=dict(
            name=dict(type='str', required=True),
            cron=dict(type='str', required=True),
            enabled=dict(type='bool', default=True),
            timezone=dict(type='str'),
            settings=dict(type='dict'),
        )),
        state=dict(type='str', default='present', choices=['present', 'absent']),
    ))
    p = module.params
    xo = module.xo

    def desired_fields():
        vms = p['vms']
        if isinstance(vms, list):
            vms = ids_selector([xo.resolve('vms', v) for v in vms])
        fields = dict(
            mode=p['mode'],
            vms=vms,
            remotes=p['remotes'] and ids_selector([xo.resolve('backup-repositories', r, key='name')
                                                   for r in p['remotes']]),
            srs=p['srs'] and ids_selector([xo.resolve('srs', s) for s in p['srs']]),
            pools=p['pools'] and ids_selector([xo.resolve('pools', s) for s in p['pools']]),
            xoMetadata=p['xo_metadata'],
            sourceRemote=p['source_remote'] and xo.resolve('backup-repositories', p['source_remote'], key='name'),
            compression=p['compression'],
            proxy=p['proxy'],
        )
        return dict((k, v) for k, v in fields.items() if v is not None)

    def schedule_body(s):
        return dict((k, v) for k, v in dict(cron=s['cron'], enabled=s['enabled'], name=s['name'],
                                            timezone=s['timezone']).items() if v is not None)

    def job_schedules(job_id):
        return [s for s in xo.list('schedules', filter='jobId:' + job_id) if s.get('jobId') == job_id]

    def run():
        job = xo.find('backup-jobs', name=p['name'], key='name')
        if p['state'] == 'absent':
            if job and not module.check_mode:
                xo.request('DELETE', '/backup-jobs/' + job['id'])
            module.exit_json(changed=bool(job))
        fields = desired_fields()
        if job is None:
            create(fields)
        update(job, fields)

    def create(fields):
        required = {'vm': ('mode', 'vms'), 'metadata': ('remotes',), 'mirror': ('mode', 'sourceRemote', 'remotes')}
        missing = [k for k in required[p['type']] if k not in fields]
        if missing:
            raise XOError('%s required to create a %s backup job' % (', '.join(missing), p['type']))
        body = dict(fields, type=API_TYPES[p['type']], name=p['name'],
                    settings={'': p['settings'] or {}}, schedules={})
        for i, s in enumerate(p['schedules'] or []):
            body['schedules']['s%d' % i] = schedule_body(s)  # temporary ids, replaced by XO
            body['settings']['s%d' % i] = s['settings'] or {}
        if module.check_mode:
            module.exit_json(changed=True, job=body)
        job_id = xo.request('POST', '/backup-jobs', body=body)['id']
        module.exit_json(changed=True, job=xo.get('/backup-jobs/' + job_id), schedules=job_schedules(job_id))

    def update(job, fields):
        if job['type'] != API_TYPES[p['type']]:
            raise XOError('job %r is a %s job, its type cannot change' % (p['name'], job['type']))
        changes = dict((k, v) for k, v in fields.items() if canonical(job.get(k)) != canonical(v))
        current = job_schedules(job['id'])
        by_name = dict((s.get('name'), s) for s in current)
        wanted = dict((s['name'], s) for s in p['schedules'] or [])
        to_delete = [s for s in current if s.get('name') not in wanted] if p['schedules'] is not None else []
        to_create, to_edit = [], []
        for name, s in wanted.items():
            have = by_name.get(name)
            if have is None:
                to_create.append(s)
            elif any(have.get(k) != v for k, v in schedule_body(s).items()):
                to_edit.append((have['id'], schedule_body(s)))
        settings = settings_after(job['settings'], dict((have['id'], wanted[name]) for name, have in by_name.items()
                                                        if name in wanted))
        changed = bool(changes or to_delete or to_create or to_edit or settings is not None)
        if not changed:
            module.exit_json(changed=False, job=job, schedules=current)
        if module.check_mode:
            module.exit_json(changed=True, job=job, schedules=current, changes=changes,
                             schedules_created=[s['name'] for s in to_create],
                             schedules_deleted=[s.get('name') for s in to_delete])
        for s in to_delete:  # XO also removes their settings entry
            xo.request('DELETE', '/schedules/' + s['id'])
        for schedule_id, body in to_edit:
            xo.request('PATCH', '/schedules/' + schedule_id, body=body)
        new_ids = {}
        for s in to_create:
            new_ids[xo.request('POST', '/schedules', body=dict(schedule_body(s), jobId=job['id']))['id']] = s
        if new_ids or to_delete:
            job = xo.get('/backup-jobs/' + job['id'])
        schedule_settings = dict((have['id'], wanted[name]) for name, have in by_name.items() if name in wanted)
        schedule_settings.update(new_ids)
        settings = settings_after(job['settings'], schedule_settings)
        if settings is not None:
            changes['settings'] = settings  # PATCH replaces root properties: settings goes whole
        if changes:
            xo.request('PATCH', '/backup-jobs/' + job['id'], body=changes)
        module.exit_json(changed=True, job=xo.get('/backup-jobs/' + job['id']), schedules=job_schedules(job['id']),
                         changes=dict((k, v) for k, v in changes.items() if k != 'settings'))

    def settings_after(current, schedules):
        """Whole settings to send, None when nothing changes."""
        settings = copy.deepcopy(current or {})
        changed = False
        for key, desired in [('', p['settings'])] + [(sid, s['settings']) for sid, s in schedules.items()]:
            if desired:
                new = merged(settings.get(key), desired)
                if new is not None:
                    settings[key] = new
                    changed = True
        return settings if changed else None

    module.run(run)


if __name__ == '__main__':
    main()
