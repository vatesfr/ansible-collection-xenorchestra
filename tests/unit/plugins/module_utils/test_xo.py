from __future__ import absolute_import, division, print_function

__metaclass__ = type

from ansible_collections.vates.xo.plugins.module_utils.xo import XOClient, XOError, changes, is_uuid, size


def client(objects):
    xo = XOClient.__new__(XOClient)
    xo.calls = []

    def request(method, path, query=None, body=None, ok_404=False, read_timeout=None):
        xo.calls.append((method, path, query))
        return objects
    xo.request = request
    return xo


def test_find_exact_name_and_quoting():
    xo = client([{'id': 'a', 'name_label': 'web'}, {'id': 'b', 'name_label': 'web2'}])
    assert xo.find('vms', name='web')['id'] == 'a'
    assert xo.find('vms', name='nope') is None
    xo.find('vms', name='a "b"\\c')
    assert xo.calls[-1][2]['filter'] == 'name_label:"a \\"b\\"\\\\c"'


def test_find_ambiguous():
    xo = client([{'id': 'a', 'name_label': 'web'}, {'id': 'b', 'name_label': 'web'}])
    try:
        xo.find('vms', name='web')
    except XOError:
        return
    raise AssertionError('duplicate names must fail')


def test_changes_and_uuid():
    assert changes({'cpus': 2, 'tags': ['b', 'a']}, {'cpus': 2, 'tags': ['a', 'b'], 'memory': None}) == {}
    assert changes({'cpus': 2}, {'cpus': 4}) == {'cpus': 4}
    assert is_uuid('f07ab729-c0e8-721c-45ec-f11276377030')
    assert not is_uuid('web01')


def test_size():
    assert size('512MiB') == 512 * 2 ** 20
    assert size('20GB') == size('20G') == 20 * 2 ** 30
    assert size(1024) == 1024


def test_patch_waits_until_cleared_keys_are_empty(monkeypatch):
    from ansible_collections.vates.xo.plugins.module_utils import xo as xo_utils
    monkeypatch.setattr(xo_utils.time, 'sleep', lambda s: None)
    reads = iter([{'id': 'v', 'affinityHost': 'h1'}, {'id': 'v', 'affinityHost': 'h1'}, {'id': 'v'}])
    xo = XOClient.__new__(XOClient)
    xo.timeout = 30

    def request(method, path, query=None, body=None, ok_404=False, read_timeout=None):
        return None if method == 'PATCH' else next(reads)
    xo.request = request
    assert xo.patch('vms', 'v', {'affinityHost': None}) == {'id': 'v'}  # not the stale first read
