# Synchronous and asynchronous calls

[README](../README.md) · [Getting started](getting-started.md) · [Coming from VMware](coming-from-vmware.md) ·
[Architecture](architecture.md) · **Synchronous and asynchronous calls**

Every XO REST **action** (`POST /<collection>/{id}/actions/<name>`) runs as an XO task and can be called two ways.
Plain endpoints (`POST /vdis`, `POST /vbds`, `POST /vifs`, `POST /srs`, every `PATCH` and `DELETE`) always
answer when they are done and create no task.

Rule used by the collection: **synchronous when the action takes seconds, asynchronous when it can take minutes.**

## The two modes

```mermaid
sequenceDiagram
    autonumber
    participant C as XOClient
    participant X as XO REST
    participant T as XO task
    Note over C,T: sync=True (default): xo.action(path)
    C->>X: POST .../actions/start?sync=true
    X->>T: run
    T-->>X: done
    X-->>C: 204, or 201 {id} (create_vm, snapshot, create_*network)
    Note over C,T: sync=False: xo.action(path, sync=False)
    C->>X: POST .../actions/rolling_update
    X->>T: run in background
    X-->>C: 202 {taskId}, Location: /rest/v0/tasks/{id}
    loop until the task is no longer pending, ≤ timeout
        C->>X: GET /tasks/{id}?wait=true (HTTP read timeout 50 s)
        X-->>C: task once finished, or nothing before 50 s → ask again
    end
    X-->>C: {status: success, result} → result
    X-->>C: {status: failure | interrupted, result: error} → XOError
```

- `GET /tasks/{id}?wait=true` answers only once the task leaves `pending`, the server has no timeout on it.
  The client asks again every 50 s so proxies with a 60 s idle timeout (nginx default) do not cut the call.
- The module `timeout` option (default 300 s) bounds the whole wait. When it expires the module fails with the
  task id, the task keeps running in XO (`GET /rest/v0/tasks/{id}`).
- Errors differ by mode: in sync mode an error is an HTTP status (`404`, `409`, `422`, `500` for XAPI errors)
  with `{error, data}`; in async mode the POST still answers `202` and the task ends with `status: failure`.
  Validation and permission errors fail the POST in both modes.
- Finished tasks stay readable: XO keeps the last 1000 non-backup tasks and only cleans them at startup.
- An HTTP read that times out is never re-sent (`Retry(read=0)`), a lost connection is retried twice.

## Why not always one or the other

| | Synchronous | Asynchronous |
|---|---|---|
| HTTP calls | 1 | 2 or more |
| Error | HTTP status + message, immediate | in the task result |
| Long action | one HTTP call held for minutes: client read timeout, proxies | short polls, no idle connection |
| Code | `xo.action(path)` | `xo.action(path, sync=False)` |

## What each module uses

| Module | Call | Mode | Typical duration |
|---|---|---|---|
| `vm` | `POST /pools/{id}/actions/create_vm` | sync, **async with `boot: true`** | seconds (fast clone), + VM start |
| `vm` | `POST /vms/{id}/actions/hard_shutdown` before delete | sync | seconds |
| `vm` | `DELETE /vms/{id}` (disks and snapshots too) | plain | seconds, longer on slow SRs |
| `vm` with `allow_power_cycling` | `clean_shutdown` (with the guest agent) **async**, `hard_shutdown` sync, then `start` sync | mixed | seconds to minutes |
| `vm` with `boot` and boot-time settings | `create_vm` sync, `PATCH`, then `start` sync | sync | seconds |
| `vm`, `vm_nic`, `vm_disk` | `PATCH /vms|vifs|vdis/{id}`, tags | plain | instant |
| `vm_powerstate` | `start`, `resume`, `pause`, `unpause`, `hard_shutdown`, `hard_reboot` | sync | seconds |
| `vm_powerstate` | **`clean_shutdown`, `clean_reboot`** (wait for the guest OS), **`suspend`** (RAM to SR) | **async** | seconds to 10+ min |
| `vm_snapshot` | `snapshot`, `revert_snapshot` | sync | seconds |
| `vm_disk`, `vm_nic` | `disconnect` | sync | seconds |
| `vm_disk`, `vm_nic` | `POST /vdis`, `POST /vbds`, `POST /vifs`, `DELETE` | plain | seconds |
| `network` | `create_network`, `create_bonded_network`, `create_internal_network` | sync | seconds |
| `sr` | `forget` | sync | seconds |
| `iso` | **`import_vdi_from_url`** (XO downloads the ISO) | **async** | seconds to minutes, raise `timeout` |
| `sr` | `POST /srs`, `DELETE /srs/{id}` | plain | seconds to minutes (iSCSI/HBA) |
| `host` | `enable`, `disable` without evacuation, `restart_toolstack`, `move_management_ip` | sync | seconds |
| `host` | **`disable` with `evacuate`, `clean_reboot`, `clean_shutdown`** (evacuate first) | **async** | minutes |
| `pool` | **`rolling_update`, `rolling_reboot`** | **async** | minutes to hours, raise `timeout` |
| `server` | `connect` | sync | seconds |
| `backup_repository` | `forget` | sync | instant |
| `user`, `group`, `acl_role` | `POST`, `PATCH`, `DELETE`, `PUT` membership | plain | instant |
| `backup_job` | `POST`, `PATCH`, `DELETE` of `/backup-jobs` and `/schedules` | plain | instant |
| `info`, inventory, lookups | `GET` | plain | instant |

Plain endpoints that can be long (`POST /srs` on a big LUN, `DELETE /srs`, `DELETE /vms` with many disks) have
no task to follow: only the `timeout` option (HTTP read timeout) protects them.

## After the action: the object cache

An action that has ended is not yet visible in XO's object cache (see [architecture](architecture.md#xo-object-cache)).
Modules that return the object afterwards wait for the expected state:

```mermaid
flowchart LR
    A["xo.action(...)"] --> B{"object shows<br/>the new state?"}
    B -- no --> W["sleep 1-10 s"] --> B
    B -- yes --> R["return the object"]
    B -- "timeout" --> E["vm_powerstate, host: fail<br/>patch, tags: return the object as is"]
```

## See also

- [Architecture](architecture.md): the XO object cache and the design rules
- [Getting started](getting-started.md): a first playbook
