from __future__ import absolute_import, division, print_function

__metaclass__ = type

import json

import pytest

from ansible.module_utils.common import warnings as ansible_warnings
from ansible.module_utils.testing import patch_module_args
from ansible_collections.vates.xo.plugins.module_utils import xo as xo_utils


@pytest.fixture
def xo_requests(monkeypatch):
    """xo_requests(fn): modules get an XOClient whose request() is fn, no sleeping in wait()."""
    real = xo_utils.XOClient

    def install(fn):
        def client(**kwargs):
            c = real.__new__(real)
            c.request, c.timeout = fn, 1
            return c
        monkeypatch.setattr(xo_utils, 'XOClient', client)
        monkeypatch.setattr(xo_utils, 'SDK_IMPORT_ERROR', None)
        monkeypatch.setattr(xo_utils.time, 'sleep', lambda s: None)
    return install


@pytest.fixture
def run_module(capsys):
    """run_module(module, **args) -> result dict printed by exit_json/fail_json."""
    def run(module, check_mode=False, **args):
        args = dict(url='https://xo.test', username='admin', password='admin', **args)
        if check_mode:
            args['_ansible_check_mode'] = True
        ansible_warnings._global_warnings.clear()  # one process per task in real runs
        with patch_module_args(args), pytest.raises(SystemExit):
            module.main()
        return json.loads(capsys.readouterr().out)
    return run
