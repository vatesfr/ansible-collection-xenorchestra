from __future__ import absolute_import, division, print_function

__metaclass__ = type

import pytest
import urllib3

from ansible_collections.vates.xo.plugins.module_utils import xo as xo_utils
from ansible_collections.vates.xo.plugins.module_utils.xo import XOClient, XOError, XOTimeout


def client(answers, timeout=300):
    """XOClient whose request() pops answers (an exception is raised), recording calls."""
    xo = XOClient.__new__(XOClient)
    xo.timeout, xo.calls = timeout, []

    def request(method, path, query=None, body=None, ok_404=False, read_timeout=None):
        xo.calls.append((method, path, query, read_timeout))
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer
    xo.request = request
    return xo


def test_sync_action_is_one_call():
    xo = client([{'id': 'vm1'}])
    assert xo.action('/pools/p/actions/create_vm', {'name_label': 'a'}) == {'id': 'vm1'}
    assert xo.calls == [('POST', '/pools/p/actions/create_vm', {'sync': 'true'}, None)]


def test_async_action_follows_the_task():
    xo = client([{'taskId': 't1'}, XOTimeout('slow'), {'status': 'success', 'result': {'id': 'vm1'}}])
    assert xo.action('/pools/p/actions/rolling_update', sync=False) == {'id': 'vm1'}
    post, poll1, poll2 = xo.calls
    assert post == ('POST', '/pools/p/actions/rolling_update', None, None)
    assert poll1[:3] == poll2[:3] == ('GET', '/tasks/t1', {'wait': 'true'})
    assert poll1[3] <= xo_utils.TASK_POLL_SECONDS  # stays under proxy idle timeouts


def test_async_action_answered_synchronously():
    xo = client([None])  # 204: nothing to follow
    assert xo.action('/vms/v/actions/clean_shutdown', sync=False) is None


@pytest.mark.parametrize('status', ['failure', 'interrupted'])
def test_failed_task(status):
    task = {'status': status, 'properties': {'name': 'REST API: clean_shutdown'},
            'result': {'message': 'VM_MISSING_PV_DRIVERS', 'data': {'vm': 'v'}}}
    xo = client([{'taskId': 't1'}, task])
    with pytest.raises(XOError) as e:
        xo.action('/vms/v/actions/clean_shutdown', sync=False)
    assert status in str(e.value) and 'VM_MISSING_PV_DRIVERS' in str(e.value) and '"vm": "v"' in str(e.value)


def test_task_outlives_timeout(monkeypatch):
    clock = iter([0, 0, 100, 400])  # start, poll, poll, past the deadline
    monkeypatch.setattr(xo_utils.time, 'time', lambda: next(clock))
    xo = client([XOTimeout('slow'), XOTimeout('slow')], timeout=300)
    with pytest.raises(XOTimeout) as e:
        xo.wait_task('t1')
    assert 'GET /rest/v0/tasks/t1' in str(e.value)


class FakeApi:
    def __init__(self, error):
        self.error = error

    def param_serialize(self, method, path, **kwargs):
        return method, 'https://xo' + path, {}, None, None

    def call_api(self, *args, **kwargs):
        raise self.error


def test_transport_errors_become_xo_errors():
    xo = XOClient.__new__(XOClient)
    xo.timeout = 5
    xo.api = FakeApi(urllib3.exceptions.ReadTimeoutError(None, '/x', 'read timed out'))
    with pytest.raises(XOTimeout):
        xo.request('GET', '/vms')
    xo.api = FakeApi(urllib3.exceptions.MaxRetryError(None, '/x', urllib3.exceptions.NewConnectionError(None, 'refused')))
    with pytest.raises(XOError) as e:
        xo.request('GET', '/vms')
    assert not isinstance(e.value, XOTimeout) and 'GET /vms' in str(e.value)


def test_tls_errors_become_xo_errors():
    import xenorchestra_client
    xo = XOClient.__new__(XOClient)
    xo.timeout = 5
    xo.api = FakeApi(xenorchestra_client.exceptions.ApiException(status=0, reason='CERTIFICATE_VERIFY_FAILED'))
    with pytest.raises(XOError) as e:
        xo.request('GET', '/vms')
    assert 'CERTIFICATE_VERIFY_FAILED' in str(e.value)
