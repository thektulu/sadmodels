# Runtime Namespace Guard And Reset

## Concept

We want strict runtime scoping:

- `configure(namespaces=...)` defines the only namespaces allowed for the current runtime.
- Any model usage must fail if `model._meta.namespace` is not in currently configured namespaces.
- This must be checked on runtime use paths, not only at model class creation time.

Target rule:

- If runtime namespaces are `{a, b}`, then any query/save/migration operation touching namespace `c` must raise immediately.

## Why

Current model/registry state is process-global and sticky:

- Imported model classes stay in memory.
- Global namespace/model registries retain loaded classes and caches.
- Reconfiguring runtime can leave old models still reachable.

So reconfigure without strict guards can mix old and new runtime state.

## Current workaround for reset/switch

There is no full safe in-process reset yet.

Use this workaround:

1. Treat one Python process as one runtime configuration.
2. For a different runtime config, start a new process.
3. In tests, isolate runtime variants by process boundaries (separate test process/subprocess).

What `configure(...)` currently resets:

- Database connection handler settings cache.
- Open DB connections.
- Router cache.

What it does not fully reset:

- Already imported model classes.
- Global model registry contents/caches tied to previously loaded models.
- All cross-model relation/cache state.

## TODO

- Add runtime-use guard in core model/query/migration entry points.
- Remove remaining fallback paths that allow non-runtime namespaces.
- Optionally add explicit hard-fail API for unsafe reconfigure-after-model-load.
