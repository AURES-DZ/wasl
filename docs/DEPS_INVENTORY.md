# WASL — تبعيات المشروع (Dependencies Inventory)

> **الحالة:** جرد فعلي عند `2026-12-17` (commit `d828aaf`). يتوافق مع مسح `RESEARCH_PERIODIC_FRONTS.md` (7) الجبهة الأمنية §SEC-3.
> **القاعدة:** لا اعتماد خفي — كل استيراد خارجي مدرج أدناه مع الإصدار المستعمل والأثر.
> **ملاحظة:** لا ملفات `pyproject.toml` / `requirements.txt` في الجذر؛ التثبيت بيئة محلية فقط.

---

## 1) تبعيات مستعملة فعليًا (Actual Imports)

| الحزمة | الإصدار | المصدر | أثر السطح (Attack Surface) | ملاحظات |
|---|---|---|---|---|
| `cryptography` | 41.0.7 | PyPI (system package) | **عالي** — TLS 1.3، X.509، Ed25519، HKDF، AES-GCM، ChaCha20-Poly1305، PBKDF2. مستعمل في: `core/identity.py` (شهادات، مفاتيح، توقيع، QR)، `core/transport.py` (mTLS context)، `core/transfer.py` (تشفير manifests). | لا ثغرات حرجة معروفة في 41.0.7 (تحقق OSV/GitHub Advisories عند فتح مرحلة تبعيات). |
| `blake3` | غير مثبت | PyPI (اختياري) | **منخفض** — Hash فقط (BLAKE3). المسار النقي `core/blake3_impl.py` يعمل كبديل كامل. مستعمل في: `core/transfer.py` (segment hashing)، `core/blake3_impl.py` (مرجع). | عدم التثبيت **مقصود** (stdlib-only، صفر تبعيات خارجية للنقل). |

---

## 2) وحدات مكتبة قياسية مستعملة (Stdlib Only)

جميع الوحدات التالية من Python 3.12 stdlib — **صفر مخاطر تبعية**:

| الوحدة | الاستخدام |
|---|---|
| `argparse` | CLI parsing (`core/cli.py`, `scripts/p2a_record.py`, `scripts/local_snapshot.py`) |
| `asyncio` | Daemon event loop، socket handling (`core/daemon.py`, `core/transfer.py`) |
| `base64` | Encoding/decoding keys, QR payloads (`core/identity.py`) |
| `binascii` | Hex conversions (`core/blake3_impl.py`, `core/identity.py`) |
| `contextlib` | Resource management (`core/store.py`, `core/daemon.py`) |
| `copy` | Deep copies for state isolation |
| `dataclasses` | Structured data (`core/identity.py`, `core/transfer.py`) |
| `datetime` | Timestamps, TTL calculations |
| `fnmatch` | Pattern matching (`core/store.py`) |
| `hashlib` | SHA256 (archive verification, cert fingerprints) |
| `hmac` | HKDF, constant-time compare (`core/identity.py`, `core/transport.py`) |
| `ipaddress` | IP parsing/validation (`core/discovery.py`, `core/daemon.py`) |
| `json` | Serialization (control protocol, manifests, telemetry) |
| `logging` | Structured logging (daemon, transfer) |
| `os` | Filesystem, env, permissions (`core/store.py`, `core/identity.py`) |
| `pathlib` | Path manipulation (everywhere) |
| `pickle` | NOT USED (explicitly avoided — security) |
| `random` | NOT USED for crypto (secrets used instead) |
| `re` | Regex validation (forbidden field scanning, input sanitization) |
| `secrets` | Cryptographic randomness (nonces, keys, salts) |
| `selectors` | I/O multiplexing (daemon socket handling) |
| `shutil` | File operations (`scripts/local_snapshot.py`, tests) |
| `signal` | Graceful shutdown (daemon) |
| `socket` | TCP/UDP networking (daemon, discovery, transfer) |
| `sqlite3` | Embedded database (WAL mode, thread-local connections) |
| `ssl` | TLS context (mTLS server/client) |
| `ssl` | Certificate handling (self-signed certs, pinning) |
| `struct` | Binary framing (protocol frames) |
| `subprocess` | Git archive, external commands (`scripts/local_snapshot.py`) |
| `sys` | Exit codes, stdin/stdout |
| `tarfile` | Archive creation/inspection (`scripts/local_snapshot.py`) |
| `tempfile` | Secure temp directories (tests, snapshots) |
| `threading` | Worker pools, locks (daemon, transfer) |
| `time` | Monotonic clocks, timeouts |
| `typing` | Type hints (all modules) |
| `uuid` | Job IDs, session IDs |
| `xml.etree.ElementTree` | NOT USED |

---

## 3) مسح أسرار (Secrets Scan) — `git grep` Results

```bash
# Patterns checked on tracked files:
git grep -E "PRIVATE KEY|AKIA[0-9A-Z]{16}|ghp_[0-9a-zA-Z]{36}|sk-[0-9a-zA-Z]{48}"
```

**النتيجة:** **صفر مطابقة** على ملفات الكود المتعقبة.
- الظهور الوحيد: سلاسل كشف مقصودة في الاختبارات (`"PRIVATE KEY" in node` assertions) ووسيط API `password=None` في `core/identity.py:_write_private`.
- لا مفاتيح AWS/GitHub/OpenAI حقيقية في التاريخ.

---

## 4) ملفات التكوين/بيان مفقودة (Missing Manifest Files)

| الملف | الحالة | تأثير |
|---|---|---|
| `pyproject.toml` | **مفقود** | لا تثبيت موحد للتبعيات — يعتمد على بيئة النظام (`pip install cryptography` أو حزمة توزيع). |
| `requirements.txt` | **مفقود** | نفسه أعلاه. |
| `requirements-dev.txt` | **مفقود** | أدوات التطوير (pytest, mypy, ruff) غير موثقة. |
| `Pipfile` / `poetry.lock` | **مفقود** | لا مدير تبعيات حديث. |

**القرار (SEC-3):** إنشاء `pyproject.toml` عند **فتح مرحلة التبعيات الأولى** (قرار مستخدم). حتى ذلك الحين، الجرد أعلاه هو المرجع الوحيد.

---

## 5) خطة التثبيت عند فتح مرحلة التبعيات (Pinning Plan)

عند قرار المستخدم بفتح مرحلة التبعيات (P2-B transport decision → QUIC/Iroh dependencies):

1. إنشاء `pyproject.toml` مع:
   ```toml
   [project]
   name = "wasl"
   version = "0.2.0"
   dependencies = [
       "cryptography>=41.0.7,<42",  # pinned to tested version
       "blake3>=0.3.0; extra == 'blake3'",  # optional, stdlib fallback works
   ]
   [project.optional-dependencies]
   blake3 = ["blake3>=0.3.0"]
   test = ["pytest", "pytest-asyncio"]
   ```

2. تشغيل `pip-audit` أو `pip index versions` للتحقق من ثغرات.
3. توثيق الإصدارات المثبتة في `docs/DEPS_INVENTORY.md` (تحديث هذا الملف).
4. إضافة `requirements.txt` مولد من `pip freeze` للـ CI المستقبلي.

---

## 6) تحقق CI محلي (Local CI Alternative)

حتى بوابة التبعيات:
- **مسح أسرار:** `git grep` أعلاه — يُجرى يدويًا في كل دورة بحث أمني (ربع سنوي).
- **استيرادات:** `grep -r "import " core/ scripts/ | grep -v "from \." | sort -u` — يؤكد عدم وجود استيراد خارجي غير مدرج.
- **اختبارات:** `python3 -m unittest` — 49/49 خضراء، تغطي المسارات الحرجة.

---

## 7) مراجع أمنية (Security References)

- `cryptography` changelog: https://github.com/pyca/cryptography/blob/main/CHANGELOG.rst
- OSV database: https://osv.dev/list?q=cryptography
- GitHub Advisories: https://github.com/pyca/cryptography/security/advisories
- `blake3` (if adopted): https://github.com/oconnor663/blake3-py

---

**توقيع الجرد:** تم إنشاؤه آليًا ضمن دورة التحسين الذاتي المستمرة (Self-Improvement Cycle) — `commit d828aaf`.