# Copyright (c) 2026 Vates
# GNU General Public License v3.0+ (see LICENSE or https://www.gnu.org/licenses/gpl-3.0.txt)

from __future__ import absolute_import, division, print_function

__metaclass__ = type


class ModuleDocFragment(object):
    DOCUMENTATION = r'''
options:
  url:
    description:
      - Xen Orchestra URL, for example C(https://xo.example.org). C(/rest/v0) is appended when missing.
      - Can also be set with the E(XO_URL) environment variable.
    type: str
    required: true
  token:
    description:
      - XO authentication token. Mutually exclusive with O(username).
      - Can also be set with the E(XO_TOKEN) environment variable.
    type: str
  username:
    description:
      - XO user, used with O(password) for HTTP basic authentication.
      - Can also be set with the E(XO_USERNAME) environment variable.
    type: str
  password:
    description:
      - Password of O(username). Can also be set with the E(XO_PASSWORD) environment variable.
    type: str
  validate_certs:
    description:
      - Verify the XO TLS certificate. Can also be set with the E(XO_VALIDATE_CERTS) environment variable.
    type: bool
    default: true
  timeout:
    description:
      - Seconds to wait for an API call or an action (start, shutdown, create...) to complete.
    type: int
    default: 300
requirements:
  - xenorchestra-generated-sdk
notes:
  - "Modules talk to the XO REST API from the controller, run them with C(delegate_to: localhost) or on C(hosts: localhost)."
  - Use C(module_defaults) with C(group/vates.xo.xo) to set the connection options once.
'''
