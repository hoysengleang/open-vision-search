# Architecture decision records

Section 9 of the specification asks that any deviation from it, and any choice
it leaves open, be recorded here. One file per decision, numbered, never
rewritten; supersede instead.

| # | Decision | Status |
| --- | --- | --- |
| [0001](0001-evolve-the-existing-repository.md) | Evolve this repository rather than restart | Accepted |
| [0002](0002-sqlite-migrations-without-a-library.md) | Plain SQL migrations, no migration library | Accepted |
| [0003](0003-tenant-scope-in-repository-construction.md) | Tenant scope is bound at repository construction | Accepted |
| [0004](0004-api-key-storage-format.md) | API keys stored as SHA-256 hashes | Superseded by 0012 |
| [0005](0005-vector-persistence-format.md) | Vectors persisted as little-endian float32 blobs | Accepted |
| [0006](0006-lazy-native-engine-cache.md) | Native vectors load lazily per tenant and model | Accepted |
| [0007](0007-query-side-region-search.md) | Region search is query-side only, and detection ships switched off | Accepted |
| [0008](0008-shared-connection-and-in-process-jobs.md) | One SQLite connection behind one lock, and in-process sync jobs | Accepted |
| [0009](0009-snapshot-sync-and-image-serving.md) | Manifest sync is a snapshot; images are served from the source | Accepted |
| [0010](0010-crop-framing-and-title-bonus.md) | Centre-crop framing and a title bonus, chosen by measurement | Accepted |
| [0011](0011-package-name-cli-and-releases.md) | Ship as the `openvisionsearch` package, with a CLI and tagged releases | Accepted |
| [0012](0012-slow-hash-for-api-keys.md) | API keys stored with a slow password hash | Accepted |
