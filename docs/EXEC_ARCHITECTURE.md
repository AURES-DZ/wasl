# WASL — عقود التنفيذ للقلب الأول (EXEC_ARCHITECTURE)

> وثيقة تنفيذ لا تحل محل `ARCHITECTURE` البحثية (Phase 0 مفتوحة بدراسة Iroh/Quinn).
> هذه العقود ثبّتت بأمر المستخدم الفوري لقلب الطوارئ، وهي قابلة للنقل إلى النواة
> المعلنة (Rust لاحقًا) لأنها عقود بيانات/بروتوكول لا منطق واجهة.

## الوحدات (§9) وحالة كلٍّ منها في هذه الدفعة
| وحدة | مسار | حالة |
|---|---|---|
| الهوية والثقة | `core/identity.py`, peers/trust في `core/store.py` | منفّذ: Ed25519 + شهادة ذاتية، بصمة pinned، QR موقّع منتهٍ، مستويات Trusted/Limited/Unknown/Revoked، Revocation حقيقي |
| الاكتشاف | `core/discovery.py` | Orchestrator بالترتيب منفّذ؛ LAN = UDP beacons+probes (mDNS adapter صدفة منصات)؛ Wi-Fi Direct/BLE/Bluetooth أصداف صادقة `unavailable_no_adapter`؛ Rendezvous/Relay probes مشروطة بالسياسة |
| النقل | `core/transport.py`, `core/transfer.py` | mTLS TCP fallback منفّذ (TLS1.3 + تثبيت بصمة + تحدّي موقّع عند كل جلسة/استئناف)؛ QUIC واجهة `NotImplementedError` صريحة |
| الطابور/المهام | `core/store.py` | SQLite WAL + synchronous FULL؛ سياسات §7 الست + أولوية؛ استعادة إقلاع |
| التخزين | `core/store.py` | manifests مشفرة ChaCha20-Poly1305 بمفتاح خارج DB؛ أسماء/مسارات لا نصيّة في DB/WAL (مسح مثبت) |
| المزامنة/Git/Vault | `core/sync`, `core/localgit`, `core/vault` | أصداف بعقود محفوظة (مراحل 3/4/5) — لا ادعاء |
| المنصات | `core/platforms/*` | أصداف بقيود معلنة (Android G-1 خصوصًا) |

## عقد الـManifest (CORE-1)
JSON قانوني (sorted keys) يشمل: `job_id`, `nonce`, `peer_fp` (بصمة الوجهة)،
`sender{device_id,name,fingerprint,pubkey}`, `dest_dir`, `segment_size`،
ولكل ملف: `rel_path`, `size`, `whole_blake3`, `segments[{idx,offset,length,blake3}]`.
التوقيع = Ed25519(sender) على SHA-256 للصيغة القانونية (canonical) بلا حقل `signature`.
المتلقي يرفض (قبل أي كتابة) عند: توقيع فاشل، بصمة/مفتاح غير مثبّت،
`peer_fp` لا يساوي بصمته، غياب nonce، مسار غير آمن/تصادم تطبيع، dest خارج receive-root.

## عقد الأجزاء والإقرار (CORE-2)
لكل segment: المرسل يسجّل `segment_sent` في SQLite قبل الإرسال.
المتلقي: تحقق BLAKE3 للبايلود ← كتابة عند offset في `.wasl-part` ← `fsync` ملف ←
transaction تعليم chunk `verified` ← ACK. المرسل يسجّل `segment_acked` ويعلّم نسخته.
الاستئناف يرسل فقط ما ليس `verified`؛ المتلقي يعيد التحقق من بايتات المؤقت للأجزاء
الموثّقة ويصفّر الفاسد/المفقود. لا اكتمال ملف إلا BLAKE3 كلي على المؤقت ثم
journal(`prepared`) ← `os.replace` ← fsync dir ← journal(`done`).

## عقد الاكتشاف وZero-Cloud (CORE-6/7)
الترتيب المسجّل دائمًا: cached ← lan ← wifi_direct ← ble ← bluetooth ← rendezvous ← relay.
Zero-Cloud=on (الافتراضي): rendezvous/relay يعيدان `disabled_zero_cloud` **دون أي محاولة شبكة**.
Relay: `forbidden|self_only|ask`؛ ask يحجب بانتظار موافقة (لا اتصال).
كل محاولة تُخزّن في `discovery_attempts` وكل اتصال TCP فعلي في `network_log` (host/port/provider فقط).
لا DNS خارجي (عناوين IP حرفية) ولا telemetry/update-check في أي مسار.

## آلة الحالات (CORE-4، أسماء ب§6)
محفوظة في `jobs.state` مع `reason` لكل انتقال:
Initializing, Discovering Device, Authenticating, Connecting, Negotiating Transport,
Transferring, Paused, Waiting (+Waiting for Device/Waiting for Approval بأسبابها),
Verifying, Interrupted, Completed, Failed — إضافةً لحالات الطوارئ Storage Full,
Conflict, AbandonedSecurity. عند الإقلاع تتحول العابرة (Discovering..Verifying)
إلى Interrupted بأ bytes المقرّة محفوظة؛ الاستعادة لا تسمّي شيئًا Completed أبدًا.

## حدود مقاسة (CORE-8)
segment افتراضي 64KiB (قابل للضبط)، إطار نقل أقصى 64MiB،
فحص مساحة قبل أي كتابة وعند كل استئناف (needed = بايتات غير الموثّقة)،
مصادقة موقعة عند كل اتصال/استئناف، سجلات DB بلا محتويات ملفات ولا مسارات حساسة
نصية (أحداث برقم ملف/قطعة)، وتدقيق `trust_events` للربط/الرفض/الإلغاء/تغيّر المفتاح.
