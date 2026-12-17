# RESEARCH: PhoneRes Storage Architecture Applicability to WASL

**Project:** WASL (local-first secure device transfer/sync)
**Session:** WASLRes (research)
**Date:** 2026-12-17
**Type:** Cross-project idea distribution — adapted per project (per guidance)

---

## 1. PhoneRes Decision Summary (from Phone Server)

| Component | Decision | Rationale (PhoneRes) |
|-----------|----------|---------------------|
| **SQLite JSONB** | ✅ Adopted | JSON storage/query within SQLite; flexible schema for heterogeneous telemetry/events |
| **libSQL embedded replicas** | ✅ Adopted | SQLite-compatible replication; read scaling, multi-node sync |
| **DuckDB OLAP** | ✅ Adopted | Analytical queries on telemetry/events; columnar, vectorized |
| **etcd** | ❌ Rejected | Overkill for coordination; adds operational complexity |
| **NATS** | ❌ Rejected | Overkill for messaging; adds dependency, not needed for local-first |

**PhoneRes Context:** Multi-node telemetry aggregation server, heterogeneous event schemas, analytical dashboarding, read scaling across replicas.

---

## 2. WASL Current Storage Architecture

| Aspect | Implementation (core/store.py) |
|--------|-------------------------------|
| **Engine** | SQLite WAL mode, `synchronous=FULL`, thread-local connections, `busy_timeout=30000` |
| **Schema** | Relational tables: `jobs`, `chunks`, `peers`, `trust_events`, `manifests` (encrypted), `notifications`, `discovery_attempts`, `network_log`, `job_events`, `rename_journal`, `settings` |
| **Manifests** | Encrypted JSON blobs (ChaCha20-Poly1305) keyed by SHA-256 hash; storage key in OS keystore (F3) or 0600 file fallback |
| **Policy Queue** | 6 policies: `immediately`, `when_available`, `wifi_only`, `charging_only`, `night_sync`, `manual_approval` — evaluated via `policy_eligibility()` against runtime env |
| **Job States** | 18 states including `Queued`, `Transferring`, `Paused`, `Waiting`, `StorageFull`, `Conflict`, `Interrupted`, `Completed`, `Failed` |
| **Schedulable States** | `Queued`, `Waiting`, `WaitingForDevice`, `Interrupted`, `StorageFull` + transient in-flight states (auto-retried) |
| **Boot Recovery** | Transient states → `Interrupted` (progress preserved); `Queued` → rescheduled immediately |
| **Offline-First** | Explicit `zero_cloud=1` default; policies enforce network/power constraints; no background sync without eligibility |
| **Indices** | `idx_jobs_sched(state, priority, created_at)`, `idx_chunks_job(job_id, state)` |

---

## 3. Applicability Analysis

### 3.1 SQLite JSONB

| Factor | Assessment |
|--------|------------|
| **Manifest Storage** | Currently encrypted blobs — JSONB cannot query encrypted content without decryption. No benefit. |
| **Settings Table** | Currently `key/value` TEXT — simple, no JSON querying needed. |
| **Peer/Trust Data** | Relational columns — structured, indexed, no schema variation. JSONB adds complexity without gain. |
| **Job Events/Network Log** | Append-only, simple columns — JSONB not needed. |
| **Heterogeneous Payloads** | WASL has no heterogeneous event schemas (unlike PhoneRes telemetry aggregation). All job/peer/manifest structures are fixed. |
| **Verdict** | **Not applicable** — WASL's relational schema is stable, encrypted manifests block JSONB queries, no schema-flexibility need. |

### 3.2 libSQL Embedded Replicas

| Factor | Assessment |
|--------|------------|
| **Replication Need** | WASL is explicitly **single-node, local-first** (Zero-Cloud default). No multi-node sync, no read replicas. |
| **Read Scaling** | WASL query patterns: point lookups (`get_job`), small scans (`schedulable_jobs` ≤ hundreds), policy checks. No read contention or scaling pressure. |
| **Offline Work** | libSQL replicas imply networked replication — contradicts offline-first, no-cloud design. |
| **Embedded Replica Use Case** | PhoneRes: multiple server instances syncing telemetry. WASL: one SQLite per device, no sync. |
| **Verdict** | **Not applicable** — Replication contradicts WASL's architectural constraints (local-only, no multi-node). |

### 3.3 DuckDB OLAP

| Factor | Assessment |
|--------|------------|
| **Analytical Queries** | WASL has no analytical workloads: no dashboards, no aggregations over millions of rows, no columnar scans. |
| **Query Patterns** | Scheduling (indexed), job listing (small), policy evaluation (pure function), manifest decrypt (per-job). All OLTP. |
| **Data Volume** | Jobs: hundreds to low thousands per device. Chunks: thousands per job. Well within SQLite OLTP capacity. |
| **Verdict** | **Not applicable** — No OLAP workload exists or planned. |

### 3.4 etcd/NATS Rejection (Alignment)

| Component | WASL Status | Alignment |
|-----------|-------------|-----------|
| **etcd** | Not used, not planned | ✅ Aligned — no distributed coordination needed |
| **NATS** | Not used, not planned | ✅ Aligned — no pub/sub messaging needed |

---

## 4. WASL-Specific Requirements vs. PhoneRes Architecture

| WASL Requirement | PhoneRes Fit | Notes |
|------------------|--------------|-------|
| **Policy-based scheduling** (wifi_only, charging_only, night_sync) | ❌ No support | PhoneRes has no policy engine; WASL's `policy_eligibility()` is pure Rust/Python logic on relational columns |
| **Encrypted manifests at rest** | ❌ Blocks JSONB | JSONB requires plaintext JSON; WASL encrypts manifests (CORE-5, F3) |
| **Boot recovery with state transitions** | ❌ No equivalent | PhoneRes has no job state machine with `Interrupted`/`StorageFull`/`Conflict` recovery |
| **Offline-first, zero-cloud** | ❌ Contradicted | libSQL replicas imply networked sync; WASL explicitly avoids |
| **Single-node, no scaling pressure** | ❌ Over-engineered | PhoneRes solves multi-node read scaling; WASL has none |
| **Stdlib-only, minimal deps** | ❌ Adds deps | libSQL, DuckDB are significant dependencies; WASL policy: stdlib + `cryptography` only |

---

## 5. Documented Position

### Decision: **ARCHIVE WITH LOGGED REASON**

**Reason:** PhoneRes storage architecture (SQLite JSONB + libSQL embedded replicas + DuckDB OLAP) solves problems WASL does not have:
- Multi-node replication (WASL: single-node, local-first)
- Heterogeneous JSON schemas (WASL: fixed relational schema, encrypted blobs)
- Analytical OLAP workloads (WASL: pure OLTP scheduling/transfer)
- Read scaling (WASL: negligible query volume)

WASL's current architecture (SQLite WAL + relational tables + encrypted manifests + policy engine + boot recovery) is **purpose-built** for offline-first transfer/sync with explicit policy queue and state machine. Adopting PhoneRes components would add dependencies, complexity, and architectural contradiction without solving any WASL problem.

**No WASL research spec created.** No implementation changes. This analysis is archived for cross-project traceability.

---

## 6. Cross-Project Traceability

| Project | Storage Decision | Applicability to WASL |
|---------|------------------|----------------------|
| PhoneRes (Server) | JSONB + libSQL replicas + DuckDB OLAP | ❌ Archived — different problem space |
| WASL (Client/Daemon) | SQLite WAL + relational + encrypted manifests + policy queue | ✅ Retained — purpose-fit |

**Policy Compliance:** Cross-project ideas distributed adapted per project (per guidance). No priority over RA-3/central schema in progress.

---

*Generated by WASLRes research seat — rotation mode, cross-project idea evaluation*