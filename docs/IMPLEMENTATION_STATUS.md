# WASL — حالة التنفيذ الصادقة (تُحدّث عند كل محطة)

آخر تحديث: 2026-12-15 — M1+M2 مثبّتتان؛ M3 قلب الطوارئ اكتمل وشُغّلت بوابة OFF على دفعات خفيفة (نتائج حرفية في `OFF_TEST_RESULTS.md`).

## المحطات
| محطة | الوصف | commit محلي | التحقق |
|---|---|---|---|
| M1 | git init محلي بلا remote + هيكل §9 أصداف + .gitignore + RECOVERY | `505e38d` | — |
| M2 | SQLite WAL + طابور سياسات §7 + identity/QR/ثقة + BLAKE3 نقي + daemon اقتران/نقل (smoke) | `27cdeae` | smoke حي: اقتران متبادل + نقل 200KB بتطابق BLAKE3 |
| M3 | نقل ذري/استئناف + Orchestrator/Zero-Cloud + استعادة إقلاع/قتل + حالات §6 + اختبارات OFF-1..10 + CORE-1..8 | `0d27d20` (WIP) + `2f15612` + دفعة إصلاح GAP لاحقة في git log | دفعات A–G ثم إعادة متأثرات R-A..R-E: OFF-1,2,3,5,6,7,8,9,10 PASS؛ OFF-4 سطح مكتب PASS وأندرويد **NOT VERIFIED**؛ SUP حية + إصلاحات GAP-1/6/7/9 وOFF-6b خضراء (انظر OFF_TEST_RESULTS.md) — الادعاء بانتظار حكم البحث الختامي |

## ما هو منفّذ فعلًا في القلب
- **المخزون (1):** SQLite WAL + `synchronous=FULL`؛ جداول jobs/chunks/peers/trust_events (+manifests/notifications/discovery/network/journal)؛
  manifest موقّع Ed25519 مرتبط بـjob_id وبصمة وجهة وnonce، مثبت قبل النقل ومشفّر عند الراحة
  (ChaCha20-Poly1305، مفتاح خارج DB)؛ سياسات Immediately/When Available/Wi-Fi Only/Charging Only/Night Sync/Manual Approval + Priority؛
  استعادة عند كل إقلاع بلا إعادة موثّق.
- **النقل الذري (2):** أجزاء BLAKE3؛ إقرار بعد كتابة+تحقق+fsync+transaction؛ dedup بهاش كلي؛
  فحص مساحة قبل البدء وعند كل استئناف؛ تعارض بلا كتابة فوق؛ temp `.wasl-part` ثم journal+rename ذري.
  الناقل: mTLS TCP (TLS 1.3 + بصمة مثبتة + تحدّي موقّع عند كل استئناف) — **QUIC غير منفّذ** (واجهة صريحة، Phase 0 مفتوحة).
- **الاكتشاف (3):** Cached ← LAN ← Wi-Fi Direct ← BLE ← Bluetooth(صغير فقط) ← Rendezvous ذاتي ← Relay مالك-مستخدم،
  كل محاولة مسجّلة بسببها؛ Zero-Cloud افتراضي يعطّل الخارجي دون أي محاولة؛ Relay بسياسة forbidden/self_only/ask.
  Wi-Fi Direct/BLE/Bluetooth/mDNS الحقيقي أصداف منصات (`unavailable_no_adapter`) — لا ادعاء أجهزة.
- **الاستعادة (4):** قتل SIGKILL وإعادة تشغيل عمليتين (جهازان محاكيان) مثبتان باختبارات؛ قيود Android معلنة في
  `core/platforms/android` وOFF-4 للأندرويد موسومة **NOT VERIFIED** (لا جهاز OEM في هذه البيئة).
- **الحالات (5):** آلة حالات §6 محفوظة مع أسبابها عربي/إنجليزي (منها Waiting for Device/Interrupted/
  Storage Full/Conflict/Paused)؛ إشعارات عند تغيّر جوهري فقط.

## فجوات صريحة لا تُجمَّل
- **CORE-5 مفاتيح في مخزن نظامي:** مفتاح الهوية والتخزين الحاليان ملفات `0600` في مجلد الجهاز (محاكاة).
  لا أداة Keystore/Secret Service في هذه الحاوية؛ التكامل النظامي التزام منصة لاحق (SUP-2) — لا يُدّعى أنه تم.
- **QUIC/Iroh، mDNS حقيقي، Wi-Fi Direct/BLE/Bluetooth فعلي، Android/Desktop UI، Sync/Git/Vault engines:** غير منفّذة (مراحل 1-5/Phase 0).
- **OFF-6 بدليل التقاط شبكة:** الدليل الحالي سجلّ شبكة التطبيق (`network_log`) + غياب أي وجهة خارجية،
  وOFF-5 أقوى منه بفضاء شبكة معزول فعليًا. التقاط حزم خارجي (`tcpdump`) غير موجود في الحاوية.

## بوابة القبول
- `tests/test_offline_emergency.py` (OFF-1..10 حرفيًا + SUP حية) + `tests/test_core3_reconcile.py` (CORE-3)
  + `tests/test_queue_policies.py` + `tests/test_blake3_vectors.py`.
- أي اختبار OFF ساقط = الدفعة غير مكتملة ولا إعلان اكتمال.
