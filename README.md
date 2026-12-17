# WASL — وَصْل

[![License](https://img.shields.io/badge/license-all--rights--reserved-blue)](LICENSE)
[![Latest Release](https://img.shields.io/github/v/release/AURES-DZ/wasl?include_prereleases&label=latest%20snapshot)](https://github.com/AURES-DZ/wasl/releases/latest)

**منصة نقل ومزامنة آمنة بين الأجهزة الشخصية (Local-first) — بلا خوادم تخزين خارجية، للمطورين والمراجعين الذين يريدون بديلًا محليًا موثوقًا.**

---

## كيف تتحقق وتراجع (لا منتج قابل للتشغيل بعد)

لا يوجد تطبيق Android/Desktop منشور. هذا المستودع يحتوي على **لقطات محاكاة موثقة** (`wasl-v0.1.0-sim`، `wasl-v0.2.0-sim` — وسوم خارج SemVer مع pre-release). للتحقق من الحالة الفعلية:

1. **اقرأ وثيقة الحالة**: [IMPLEMENTATION_STATUS.md](docs/IMPLEMENTATION_STATUS.md) — ما نُفّذ وما لم يُنفّذ بصراحة
2. **راجع نتائج بوابات الطوارئ**: [OFF_TEST_RESULTS.md](docs/OFF_TEST_RESULTS.md) — نتائج OFF-1..10 حرفية (OFF-4 Android: NOT VERIFIED)
3. **افحص لقطة النسخة**: [VERSION_SNAPSHOT.md](docs/VERSION_SNAPSHOT.md) — حزمة التحقق وبوابات NOT VERIFIED المجمدة
4. **شغّل الاختبارات محليًا** (بيئة CI فقط): `python3 -m unittest discover tests -v`

> **ملاحظة**: البوابات الفيزيائية (مطابقة مخطط Phone المركزي، خلايا P2-A، Android الحقيقي، قرار النقل P2-B) تبقى **NOT VERIFIED** حرفيًا في وثائقها — لا تُدّعى مغلقة هنا.

---

## ما هو منفّذ فعلاً (قلب المحاكاة)

- طابور دائم بست سياسات (Immediately / When Available / Wi-Fi Only / Charging Only / Night Sync / Manual Approval) فوق SQLite WAL، مع استعادة عند الإقلاع
- نقل ذري قابل للاستئناف بأجزاء BLAKE3 وإقرار بعد كتابة+تحقق+fsync؛ الناقل الحالي mTLS/TCP (QUIC/Iroh: واجهة صريحة، غير منفّذين)
- اكتشاف مرتب Cached → LAN → Wi-Fi Direct → BLE → Bluetooth → Rendezvous/Relay ذاتيان؛ Zero-Cloud افتراضي يعطّل الخارجي
- مفاتيح الهوية والتخزين ملفات `0600` في مجلد الجهاز (محاكاة) — تكامل Keystore/Secret Service التزام لاحق
- غير منفّذ: mDNS حقيقي، Wi-Fi Direct/BLE/Bluetooth فعلي، واجهات Android/Desktop، محركات Sync/Git/Vault

القائمة الكاملة والفجوات: [IMPLEMENTATION_STATUS.md](docs/IMPLEMENTATION_STATUS.md)

---

## الحالة (هادئة، موثقة)

هذا المستودع **لقطات محاكاة** (`wasl-v0.1.0-sim`، `wasl-v0.2.0-sim` — آخرها pre-release). البوابات الفيزيائية مجمدة **NOT VERIFIED** في وثائقها: مطابقة مخطط Phone المركزي حتى نقل حي، خلايا قياس P2-A الفيزيائية، Android الفيزيائي، قرار النقل P2-B مؤجل للقياسات. لا تطبيق منشور، لا CI مخصص (مقصود — Dependabot فقط). التفاصيل في [IMPLEMENTATION_STATUS.md](docs/IMPLEMENTATION_STATUS.md) و[VERSION_SNAPSHOT.md](docs/VERSION_SNAPSHOT.md).

---

## الوثائق

| الوثيقة | ماذا فيها |
|---|---|
| [حالة التنفيذ](docs/IMPLEMENTATION_STATUS.md) | ما نُفّذ وما لم يُنفّذ، والفجوات الصريحة |
| [لقطة النسخة](docs/VERSION_SNAPSHOT.md) | حزمة التحقق وبوابات NOT VERIFIED المجمدة وديون SEC-1/SEC-2 |
| [خطة الطوارئ دون اتصال](docs/EMERGENCY_OFFLINE_PLAN.md) | بوابات OFF-1..OFF-10 ومعاييرها |
| [نتائج اختبارات OFF](docs/OFF_TEST_RESULTS.md) | النتائج الحرفية (OFF-4 Android: NOT VERIFIED) |
| [خارطة المراحل](docs/ROADMAP.md) | Phase 0..2 وبوابات كل مرحلة |
| [سجل الأعمال](docs/BACKLOG.md) | بنود CORE/REP/P2 ومعايير قبولها |
| [معمارية التنفيذ](docs/EXEC_ARCHITECTURE.md) · [الاستعادة](docs/RECOVERY.md) | عقود التنفيذ وخطة الاستعادة |
| [مقترح WASL](docs/WASL_PROPOSAL_NOTES.md) | خلاصة المقترحين الأصليين (§§1–15 و§§1–25) |
| [تحليل البحث](docs/RESEARCH_FEATURE_ANALYSIS.md) · [التحقق M3](docs/VERIFICATION_M3_WIP.md) | سجلات بحث وتحقق مؤرخة |

---

## التكامل المخطط

- **Phone Server** (مخطط): جرد التداخل (mDNS، mTLS cluster، Forgejo، نسخ سحابية) — تكامل واعٍ لا إعادة اختراع. انظر [القواعد الحاكمة](docs/ROADMAP.md#الحوكمة) و[RESEARCH_PERIODIC_FRONTS.md](docs/RESEARCH_PERIODIC_FRONTS.md).

---

## قواعد حاكمة منذ اليوم

- جرد التداخل مع المشاريع الشقيقة قبل أي بناء مكرر — تكامل واعٍ لا إعادة اختراع
- خطة طوارئ واستعادة في كل محطة: انقطاع/إعادة تشغيل، حالة محلية حرفية قبل أي دفع
- لا أسرار حرفية في أي سجل/تقرير؛ مفاتيح الأجهزة في مخازن النظام الآمنة فقط، إلغاء ثقة حقيقي
- بحث يصمّم ويضع معايير القبول ← تنفيذ بدفعات ← تحقق مستقل ← محطة للمراقبة

---

## الملكية الفكرية

المستودع **عام للرؤية والشفافية والمراجعة فقط**، وجميع الحقوق محفوظة — لا إذن استخدام/نسخ/تعديل/توزيع دون إذن كتابي مسبق. التفاصيل: [IP_POLICY المنظمة](https://github.com/AURES-DZ/.github/blob/main/IP_POLICY.md) + [LICENSE](LICENSE). للإبلاغ عن ثغرة: [SECURITY.md](SECURITY.md).