# Copyright (c) 2026 Vates
# GNU General Public License v3.0+ (see LICENSE or https://www.gnu.org/licenses/gpl-3.0.txt)
"""Shared Xen Orchestra REST client for the vates.xo modules and plugins."""

from __future__ import absolute_import, division, print_function

__metaclass__ = type

import json
import time
import traceback

from urllib.parse import quote

from ansible.module_utils.basic import AnsibleModule, env_fallback, missing_required_lib
from ansible.module_utils.common.text.formatters import human_to_bytes

try:
    import urllib3
    import warnings

    with warnings.catch_warnings():
        # the SDK generated for XO 6.11 declares some plugin model fields twice, pydantic warns at import
        warnings.simplefilter('ignore', UserWarning)
        import xenorchestra_client

    SDK_IMPORT_ERROR = None
except ImportError:
    SDK_IMPORT_ERROR = traceback.format_exc()

XO_ARGUMENT_SPEC = dict(
    url=dict(type='str', required=True, fallback=(env_fallback, ['XO_URL'])),
    token=dict(type='str', no_log=True, fallback=(env_fallback, ['XO_TOKEN'])),
    username=dict(type='str', fallback=(env_fallback, ['XO_USERNAME'])),
    password=dict(type='str', no_log=True, fallback=(env_fallback, ['XO_PASSWORD'])),
    validate_certs=dict(type='bool', default=True, fallback=(env_fallback, ['XO_VALIDATE_CERTS'])),
    timeout=dict(type='int', default=300),
)

# XO power_state values -> lower-case names used by the modules
POWER_STATES = {'Running': 'running', 'Halted': 'halted', 'Suspended': 'suspended', 'Paused': 'paused'}


# Longest single HTTP wait while following a task: stays under common proxy idle timeouts (nginx: 60 s)
TASK_POLL_SECONDS = 50


class XOError(Exception):
    pass


class XOTimeout(XOError):
    pass


class XOClient:
    """Thin wrapper over the generated SDK's ApiClient: auth, TLS and transport come from the SDK,
    payloads stay plain dicts (the generated models drop unknown fields and mishandle some anyOf)."""

    def __init__(self, url, token=None, username=None, password=None, validate_certs=True, timeout=300):
        if SDK_IMPORT_ERROR:
            raise XOError('xenorchestra-python-sdk is required')
        if bool(token) == bool(username):
            raise XOError('set either token or username/password')
        url = url.rstrip('/')
        if not url.endswith('/rest/v0'):
            url += '/rest/v0'
        config = xenorchestra_client.Configuration(host=url)
        config.verify_ssl = validate_certs
        # retry connections, never re-send a request that timed out while reading the answer
        config.retries = urllib3.util.Retry(total=None, connect=2, read=0, redirect=3, status=0, other=0)
        if not validate_certs:
            urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
        if token:
            config.api_key['token'] = token
        else:
            config.username, config.password = username, password
        self.api = xenorchestra_client.ApiClient(config)
        self.timeout = timeout

    def request(self, method, path, query=None, body=None, ok_404=False, read_timeout=None):
        headers = {'Accept': 'application/json'}
        if body is not None:
            headers['Content-Type'] = 'application/json'
        params = [(k, v) for k, v in (query or {}).items() if v is not None]
        method, url, headers, body = self.api.param_serialize(
            method, path, query_params=params, header_params=headers, body=body, auth_settings=['basic', 'token'])[:4]
        try:
            resp = self.api.call_api(method, url, header_params=headers, body=body,
                                     _request_timeout=(10, read_timeout or self.timeout))
            data = resp.read()
        except urllib3.exceptions.HTTPError as e:
            reason = getattr(e, 'reason', e)
            if isinstance(e, urllib3.exceptions.ReadTimeoutError) or isinstance(reason, urllib3.exceptions.ReadTimeoutError):
                raise XOTimeout('%s %s: no answer within %ss' % (method, path, read_timeout or self.timeout))
            raise XOError('%s %s: %s' % (method, path, reason))
        except xenorchestra_client.exceptions.ApiException as e:  # the SDK wraps TLS errors
            raise XOError('%s %s: %s' % (method, path, e.reason or e))
        if resp.status == 404 and ok_404:
            return None
        if resp.status >= 400:
            raise XOError('%s %s: HTTP %s %s' % (method, path, resp.status, data.decode(errors='replace')[:2000]))
        if not data:
            return None
        try:
            return json.loads(data)
        except ValueError:
            return data.decode(errors='replace')

    def get(self, path, ok_404=False, **query):
        return self.request('GET', path, query, ok_404=ok_404)

    def list(self, collection, filter=None, fields='*', limit=None):
        return self.get('/' + collection, fields=fields, filter=filter, limit=limit)

    def find(self, collection, name=None, uuid=None, filter=None, key='name_label'):
        """One object by uuid or exact name (key field), None if missing, XOError if the name is ambiguous."""
        if uuid:
            return self.get('/%s/%s' % (collection, uuid), ok_404=True)
        found = self.find_all(collection, name, filter, key=key)
        if len(found) > 1:
            raise XOError('%d %s named %r, use a uuid' % (len(found), collection, name))
        return found[0] if found else None

    def find_all(self, collection, name, filter=None, fields='*', key='name_label'):
        """Objects whose key field (name_label, or name for users/groups/backup-repositories) is exactly name."""
        # XO filters are case-insensitive substring matches: narrow server side, compare exactly here
        query = '%s:"%s"' % (key, name.replace('\\', '\\\\').replace('"', '\\"'))
        if filter:
            query += ' ' + filter
        return [o for o in self.list(collection, filter=query, fields=fields) if o.get(key) == name]

    def resolve(self, collection, ref, key='name_label'):
        """Id of an object given by uuid or name, XOError if missing."""
        obj = self.find(collection, uuid=ref) if is_uuid(ref) else self.find(collection, name=ref, key=key)
        if obj is None:
            raise XOError('%s %r not found' % (collection, ref))
        return obj['id']

    def action(self, path, body=None, sync=True):
        """Run an XO action (POST .../actions/...) and return its result.

        sync=True: one HTTP call that blocks until the action ends, for actions taking seconds.
        sync=False: XO answers 202 with a task id at once, then wait_task() follows the task,
        for actions that can take minutes (clean shutdown, evacuation, rolling update...).
        """
        body = body if body is not None else {}
        if sync:
            return self.request('POST', path, {'sync': 'true'}, body)
        started = self.request('POST', path, body=body)
        if not isinstance(started, dict) or 'taskId' not in started:
            return started  # the server ran it synchronously anyway
        return self.wait_task(started['taskId'])

    def wait_task(self, task_id, timeout=None):
        """Follow an XO task until it ends, return its result, XOError if it failed or outlived timeout."""
        end = time.time() + (timeout or self.timeout)
        while True:
            left = end - time.time()
            if left <= 0:
                raise XOTimeout('task %s still running after %ss, it goes on in XO: GET /rest/v0/tasks/%s'
                                % (task_id, timeout or self.timeout, task_id))
            try:
                # wait=true answers only once the task is no longer pending
                task = self.request('GET', '/tasks/' + task_id, {'wait': 'true'},
                                    read_timeout=max(1, min(left, TASK_POLL_SECONDS)))
            except XOTimeout:
                continue
            if task['status'] == 'success':
                return task.get('result')
            if task['status'] != 'pending':
                name = (task.get('properties') or {}).get('name', '')
                raise XOError('task %s (%s) %s: %s' % (task_id, name, task['status'], task_error(task)))

    def patch(self, collection, obj_id, body, view=None, expect=None):
        """PATCH then return the object once XO reflects it: view(obj) matches expect (default: body)."""
        path = '/%s/%s' % (collection, obj_id)
        self.request('PATCH', path, body=body)

        want = body if expect is None else expect

        def fresh():
            obj = self.get(path)
            seen = (view or dict)(obj)
            # changes() skips None (not managed): keys set to None here are being cleared, wait for them too
            cleared = all(seen.get(k) is None for k, v in want.items() if v is None)
            return obj if cleared and not changes(seen, want) else None
        # XO object cache follows XAPI events, give it a few seconds
        return self.wait(fresh, timeout=30, delay=1) or self.get(path)

    def set_tags(self, collection, obj, tags, check_mode=False):
        """Make obj tags equal to tags (None = unmanaged), return True when something changed."""
        if tags is None:
            return False
        have = set(obj.get('tags', []))
        add, remove = set(tags) - have, have - set(tags)
        if not check_mode:
            for tag in add:
                self.request('PUT', '/%s/%s/tags/%s' % (collection, obj['id'], quote(tag, safe='')))
            for tag in remove:
                self.request('DELETE', '/%s/%s/tags/%s' % (collection, obj['id'], quote(tag, safe='')))
            if add or remove:  # XO object cache follows XAPI events, wait for it
                path = '/%s/%s' % (collection, obj['id'])
                self.wait(lambda: sorted(self.get(path).get('tags', [])) == sorted(tags), timeout=30, delay=1)
        return bool(add or remove)

    def wait(self, check, timeout=None, delay=3):
        """Poll check() until it returns a truthy value."""
        end = time.time() + (timeout or self.timeout)
        while True:
            result = check()
            if result or time.time() > end:
                return result
            time.sleep(delay)


def task_error(task):
    """Readable error of a failed XO task (result holds the serialized error)."""
    result = task.get('result')
    if not isinstance(result, dict):
        return str(result)
    message = result.get('message') or result.get('code') or 'unknown error'
    data = result.get('data')
    return '%s %s' % (message, json.dumps(data, sort_keys=True)) if data else message


def normalize_mac(mac):
    """aa:bb:cc:dd:ee:ff from AA-BB-CC-DD-EE-FF, aabb.ccdd.eeff or aabbccddeeff."""
    if not mac:
        return None
    digits = ''.join(c for c in mac.lower() if c in '0123456789abcdef')
    if len(digits) != 12:
        raise XOError('invalid MAC address %r' % mac)
    return ':'.join(digits[i:i + 2] for i in range(0, 12, 2))


def size(value):
    """Bytes from an int or a string such as 4GiB, 4GB or 4G (all binary, like XO)."""
    if value is None:
        return None
    return human_to_bytes(str(value).replace('iB', 'B').replace(' ', ''), isbits=False)


def is_uuid(value):
    parts = value.split('-')
    return [len(p) for p in parts] == [8, 4, 4, 4, 12] and all(c in '0123456789abcdefABCDEF' for c in ''.join(parts))


def changes(current, desired):
    """Entries of desired that differ from current; None means not managed, lists compare as sets."""
    def same(have, want):
        if isinstance(want, list):
            return sorted(map(str, have or [])) == sorted(map(str, want))
        return have == want
    return {k: v for k, v in desired.items() if v is not None and not same(current.get(k), v)}


class XOModule(AnsibleModule):
    """AnsibleModule with the XO connection options and an XOClient in self.xo."""

    def __init__(self, argument_spec, **kwargs):
        clash = set(argument_spec) & set(XO_ARGUMENT_SPEC)
        if clash:
            raise ValueError('module options shadow the XO connection options: %s' % ', '.join(sorted(clash)))
        spec = dict(XO_ARGUMENT_SPEC)
        spec.update(argument_spec)
        kwargs.setdefault('supports_check_mode', True)
        kwargs['mutually_exclusive'] = kwargs.get('mutually_exclusive', []) + [('token', 'username')]
        kwargs['required_together'] = kwargs.get('required_together', []) + [('username', 'password')]
        kwargs['required_one_of'] = kwargs.get('required_one_of', []) + [('token', 'username')]
        super(XOModule, self).__init__(spec, **kwargs)
        if SDK_IMPORT_ERROR:
            self.fail_json(msg=missing_required_lib('xenorchestra-python-sdk'), exception=SDK_IMPORT_ERROR)
        self.xo = XOClient(**{k: self.params[k] for k in XO_ARGUMENT_SPEC})

    def run(self, func):
        """Call func(), turn XOError into fail_json."""
        try:
            func()
        except XOError as e:
            self.fail_json(msg=str(e))
