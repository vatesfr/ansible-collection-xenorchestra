from __future__ import absolute_import, division, print_function

__metaclass__ = type

import copy

import pytest

from ansible_collections.vates.xo.plugins.modules import backup_job


class FakeXO:
    """backup-jobs, schedules and backup-repositories, behaving like XO 6.11."""

    def __init__(self):
        self.jobs, self.schedules, self.writes, self.n = {}, {}, [], 0
        self.repos = [{'id': 'r1', 'name': 'nas'}]

    def new_id(self):
        self.n += 1
        return 'id%d' % self.n

    def request(self, method, path, query=None, body=None, ok_404=False, read_timeout=None):
        parts = path.strip('/').split('/')
        if method != 'GET':
            self.writes.append((method, path, copy.deepcopy(body)))
        if parts[0] == 'backup-repositories':
            return self.repos
        if parts[0] == 'vms':
            return [{'id': 'vm-a', 'name_label': 'a'}, {'id': 'vm-b', 'name_label': 'b'}]
        if parts[0] == 'backup-jobs':
            if method == 'GET':
                return list(self.jobs.values()) if len(parts) == 1 else copy.deepcopy(self.jobs[parts[1]])
            if method == 'POST':
                job = dict(body, id=self.new_id())
                schedules = job.pop('schedules', {})
                for tmp, s in schedules.items():
                    sid = self.new_id()
                    self.schedules[sid] = dict(s, id=sid, jobId=job['id'], enabled=s.get('enabled', False))
                    job['settings'][sid] = job['settings'].pop(tmp)
                self.jobs[job['id']] = job
                return {'id': job['id']}
            if method == 'PATCH':
                self.jobs[parts[1]].update(body)
            if method == 'DELETE':
                del self.jobs[parts[1]]
            return None
        if parts[0] == 'schedules':
            if method == 'GET':
                return list(self.schedules.values())
            if method == 'POST':
                sid = self.new_id()
                self.schedules[sid] = dict(body, id=sid, enabled=body.get('enabled', False))
                self.jobs[body['jobId']]['settings'][sid] = {}
                return {'id': sid}
            if method == 'PATCH':
                self.schedules[parts[1]].update(body)
            if method == 'DELETE':
                s = self.schedules.pop(parts[1])
                self.jobs[s['jobId']]['settings'].pop(parts[1], None)
            return None
        raise AssertionError(path)


@pytest.fixture
def fake(xo_requests):
    fake = FakeXO()
    xo_requests(fake.request)
    return fake


JOB = dict(name='nightly', mode='delta', vms=['a', 'b'], remotes=['nas'], settings={'reportWhen': 'failure'},
           schedules=[{'name': 'n', 'cron': '0 2 * * *', 'settings': {'exportRetention': 7}}])


def test_create_then_idempotent(fake, run_module):
    r = run_module(backup_job, **JOB)
    assert r['changed']
    method, path, body = fake.writes[0]
    assert (method, path) == ('POST', '/backup-jobs')
    assert body['type'] == 'backup' and body['vms'] == {'id': {'__or': ['vm-a', 'vm-b']}}
    assert body['remotes'] == {'id': {'__or': ['r1']}}
    assert body['schedules'] == {'s0': {'cron': '0 2 * * *', 'enabled': True, 'name': 'n'}}
    assert body['settings'] == {'': {'reportWhen': 'failure'}, 's0': {'exportRetention': 7}}

    fake.writes.clear()
    assert run_module(backup_job, **JOB)['changed'] is False and fake.writes == []


def test_schedules_are_declarative_and_settings_sent_whole(fake, run_module):
    run_module(backup_job, **JOB)
    fake.writes.clear()
    r = run_module(backup_job, name='nightly', compression='zstd', schedules=[
        {'name': 'w', 'cron': '0 3 * * 0', 'settings': {'exportRetention': 4}}])
    assert r['changed']
    kinds = [(m, p.split('/')[1]) for m, p, b in fake.writes]
    assert kinds == [('DELETE', 'schedules'), ('POST', 'schedules'), ('PATCH', 'backup-jobs')]
    patch = fake.writes[-1][2]
    assert patch['compression'] == 'zstd'
    new_id = [s['id'] for s in fake.schedules.values() if s['name'] == 'w'][0]
    assert patch['settings'] == {'': {'reportWhen': 'failure'}, new_id: {'exportRetention': 4}}  # whole map

    fake.writes.clear()
    assert run_module(backup_job, name='nightly', compression='zstd', schedules=[
        {'name': 'w', 'cron': '0 3 * * 0', 'settings': {'exportRetention': 4}}])['changed'] is False


def test_check_mode_and_errors(fake, run_module):
    assert run_module(backup_job, check_mode=True, **JOB)['changed'] and fake.writes == []
    r = run_module(backup_job, name='x', mode='full')
    assert r['failed'] and 'vms' in r['msg']
    run_module(backup_job, **JOB)
    r = run_module(backup_job, name='nightly', type='metadata', remotes=['nas'])
    assert r['failed'] and 'cannot change' in r['msg']
    assert run_module(backup_job, name='nightly', state='absent')['changed'] and fake.jobs == {}
