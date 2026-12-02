# Architecture

[README](../README.md) · [Getting started](getting-started.md) · [Coming from VMware](coming-from-vmware.md) ·
**Architecture** · [Synchronous and asynchronous calls](sync-async.md)

`vates.xo` drives XCP-ng through **Xen Orchestra's REST API** (`/rest/v0`), using the generated
[Python SDK](https://github.com/vatesfr/xenorchestra-generated-sdk/tree/main/sdk/python) for transport.
It never talks to XAPI directly and never uses XO's JSON-RPC (websocket) API.

## Components

```mermaid
flowchart LR
    subgraph controller["Ansible controller (delegate_to: localhost)"]
        PB[Playbook] --> MOD["vates.xo modules<br/>vm, vm_disk, network, sr..."]
        PB --> INV["inventory plugin<br/>vates.xo.xo"]
        MOD --> MU["module_utils/xo.py<br/>XOModule + XOClient"]
        INV --> MU
        MU --> SDK["xenorchestra_client<br/>(generated Python SDK)<br/>ApiClient: auth, TLS, HTTP"]
    end
    SDK -- "HTTPS /rest/v0<br/>cookie authenticationToken<br/>or Basic auth" --> XO
    subgraph xoa["Xen Orchestra (XOA / XO from sources)"]
        XO["@xen-orchestra/rest-api"] --> CACHE[("XO object cache")]
        XO --> TASKS[("XO tasks")]
    end
    XO -- "XAPI (XML-RPC/JSON-RPC)" --> POOL1["XCP-ng pool A"]
    XO -- XAPI --> POOL2["XCP-ng pool B"]
    POOL1 -. "XAPI events" .-> CACHE
    POOL2 -. "XAPI events" .-> CACHE
```

- **Modules run on the controller.** They need the SDK (pydantic v2, urllib3 2) there, nothing on the managed hosts.
- **One client per module run.** `XOModule` merges the shared connection options (`url`, `token` or
  `username`/`password`, `validate_certs`, `timeout`, with `XO_*` environment fallbacks) and builds one `XOClient`.
- **The SDK is used as a transport.** `XOClient` calls `ApiClient.param_serialize()` + `call_api()` and keeps
  payloads as plain dicts. The generated models are not used: they drop unknown fields and pick the wrong
  `anyOf` variant on some bodies (the `userdevice` of `create_vm` disks is lost, for example).

## Code layout

```mermaid
flowchart TB
    subgraph mu["module_utils/xo.py"]
        XOModule["XOModule(AnsibleModule)<br/>connection options, check mode on,<br/>XOError → fail_json"]
        XOClient["XOClient<br/>request · get · list<br/>find · find_all · resolve<br/>action · patch · set_tags · wait"]
        helpers["helpers<br/>changes() · size() · is_uuid()<br/>POWER_STATES"]
        XOModule --> XOClient
    end
    subgraph modules
        info & vm & vm_powerstate & vm_snapshot & vm_disk & vm_nic
        network & sr & iso & host & pool & server
        user & group & acl_role & backup_repository & backup_job
    end
    modules --> XOModule
    modules --> helpers
    inventory["inventory/xo.py"] --> XOClient
    docfrag["doc_fragments/xo.py"] -. documents .- XOModule
```

| File | Role |
|---|---|
| `plugins/module_utils/xo.py` | `XOClient` (REST calls, lookups, waits), `XOModule` (shared options), small pure helpers |
| `plugins/doc_fragments/xo.py` | Connection options documentation shared by every module |
| `plugins/modules/*.py` | One module per object type, `info` reads any collection |
| `plugins/inventory/xo.py` | Dynamic inventory of VMs (`Constructable` + `Cacheable`) |
| `meta/runtime.yml` | `action_groups.xo` so `module_defaults: group/vates.xo.xo` sets the connection once |
| `tests/unit` | pytest, modules run against an in-memory fake `request()` |
| `tests/integration/playbook.yml` | End-to-end run against a real XO + XCP-ng host |

## Life of a module run

Example: `vates.xo.vm` updating the CPUs of an existing VM.

```mermaid
sequenceDiagram
    autonumber
    participant A as Ansible
    participant M as vm module
    participant C as XOClient
    participant X as XO REST
    participant H as XCP-ng (XAPI)
    A->>M: name=web01 cpus=4
    M->>C: find('vms', name='web01')
    C->>X: GET /vms?fields=*&filter=name_label:"web01"
    X-->>C: [web01, web01-old]  (substring match)
    C-->>M: web01 (exact match kept client side)
    M->>M: changes(current, desired) → {cpus: 4}
    alt check mode
        M-->>A: changed, diff
    else apply
        M->>C: patch('vms', id, {cpus: 4})
        C->>X: PATCH /vms/{id}
        X->>H: VM.set_VCPUs_*
        X-->>C: 204
        loop until the cache shows cpus=4 (≤ 30 s)
            C->>X: GET /vms/{id}
        end
        M-->>A: changed, vm, changes, diff
    end
```

## Design rules

The [synchronous and asynchronous calls](sync-async.md) page details how long actions are followed.

| Rule | Why |
|---|---|
| Objects are found by **exact name or uuid**, duplicates fail | XO filters are case-insensitive substring matches |
| Only options the user sets are compared (`changes()`, `None` = unmanaged) | Idempotence without forcing every field (oVirt `equal()` pattern) |
| Lists (`tags`, `users`, `privileges`) are declarative and replace the current value | Predictable state, like `vmware.vmware.vm` |
| Check mode is real: the module computes the change and reports `changed` without writing | Several other collections report `changed=False` in check mode |
| `--diff` returns `before`/`after` of the managed fields | Reviewable changes |
| After a write, wait until XO reflects it (`patch`, `set_tags`, power state waits) | XO's object cache follows XAPI events with a delay |
| Power state lives in `vm_powerstate`, disks in `vm_disk`, NICs in `vm_nic` | Small modules, the `vmware_guest` monolith is what the VMware collections moved away from |
| Changes a running VM refuses (raising a static maximum) fail unless `allow_power_cycling` | Power cycling a VM is never a side effect nobody asked for |
| No option may shadow a connection option (`url`, `timeout`...) | `backup_repository.url` once overwrote the XO address, `XOModule` now refuses it |

## XO object cache

XO serves objects from an in-memory cache fed by XAPI events. A write returns before the cache shows it.

```mermaid
sequenceDiagram
    participant C as XOClient
    participant X as XO REST
    participant K as XO object cache
    participant H as XAPI
    C->>X: PUT /networks/{id}/tags/ci
    X->>H: network.add_tags
    X-->>C: 204
    C->>X: GET /networks/{id}
    X->>K: read
    K-->>C: tags: [] (stale)
    H-->>K: event: tags changed
    C->>X: GET /networks/{id}
    K-->>C: tags: [ci]
```

`XOClient.patch()` and `set_tags()` poll for up to 30 s, `vm_powerstate` and `host` wait for the final state.
Objects that live in XO itself (users, groups, ACL roles, backup repositories) have no such delay.

## Inventory

```mermaid
flowchart LR
    F["xo.yml"] --> P["vates.xo.xo plugin"]
    P -- "GET /vms?fields=...&filter=" --> X[XO]
    P -- "GET /pools, GET /hosts" --> X
    P --> G["groups: xo_running, xo_tag_prod,<br/>xo_pool_*, xo_host_*<br/>+ keyed_groups / groups / compose"]
    P --> V["hostvars: xo_uuid, xo_tags, xo_cpus,<br/>xo_memory, ansible_host = mainIpAddress"]
    P <--> CA[("inventory cache")]
```

## Testing

```mermaid
flowchart LR
    U["unit (pytest)<br/>fake request(), no network"] --> S["sanity<br/>ansible-test sanity"]
    S --> I["integration<br/>tests/integration/playbook.yml<br/>XO + real XCP-ng host"]
```

- Unit tests replace `XOClient.request` with an in-memory fake (`tests/unit/plugins/modules/conftest.py`)
  and run modules through `main()`.
- Integration runs the whole collection against a rented XCP-ng host and a local XO container, see `README.md`.

## VM update with power cycling

```mermaid
flowchart TD
    A["vm: desired settings"] --> B["changes() vs props(vm)"]
    B -->|none| N["changed: false"]
    B --> C{"VM running and change raises<br/>a static maximum? (cpus > CPUs.max,<br/>memory > memory.static[1])"}
    C -->|no| P["PATCH /vms/{id}, wait for the cache"]
    C -->|yes| D{"allow_power_cycling"}
    D -->|false| F["fail: says which change needs a halt"]
    D -->|true| S["clean_shutdown (task) with the guest agent,<br/>hard_shutdown otherwise"]
    S --> H["wait Halted"] --> P2["PATCH /vms/{id}"] --> ST["start"] --> R["wait Running, power_cycled: true"]
    P --> OK["changed: true, changes, diff"]
```

## See also

- [Getting started](getting-started.md)
- [Coming from VMware](coming-from-vmware.md)
- [Synchronous and asynchronous calls](sync-async.md)
