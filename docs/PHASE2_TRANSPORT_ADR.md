# WASL — ADR النقل Phase 2: حزمة أدلة QUIC/Iroh مقابل Quinn مقابل mTLS/TCP الحالي

> **الحالة: قرار مؤجل محظور — هذه وثيقة أدلة (Evidence Pack) لا قرار اعتماد.**
> المعايير الحاكمة الحرفية: `docs/BACKLOG.md` ‏P2B-1.1..1.5 و`docs/ROADMAP.md` بند P2-B.
> القرار ممنوع قبل نشر قياسات P2-A بحالة `MEASURED` (P2B-1.2/1.5)، ولا يُكتب أي كود نقل
> قبل حكم البحث على هذه الوثيقة (P2B-1.5). عند اكتمال الشروط تُستبدل حالة هذه الوثيقة بقرار
> مسبب بالأرقام (ويجوز صراحة إبقاء mTLS/TCP إن فاز قياسًا).
>
> **حارس القرص (حرفي):** عند بدء كتابة هذه الوثيقة `avail=10788004KB` (استخدام 96%، حر ≈4.9%)
> ولم تُقاس الحرية بعدها إلا في سجل الجلسة؛ العمل وثائقي فقط بلا تنزيل حزم/أدوات/بيئات.

## 1) سياق القرار ومحركاته
- المنتج (مقترح المستخدم أ§§2–4،9): LAN أولًا، Zero-Cloud افتراضي، QUIC/TLS 1.3 أساسًا مقترحًا
  مع بديل TCP+TLS عند تعذّر UDP/QUIC، وRelay مملوك اختياري لا يفك.
- القائم المثبت بالاختبارات: محرك نقل ذري/استئناف فوق mTLS/TCP (fallback) مع Orchestrator
  وZero-Cloud افتراضي وسياسة Relay ‏`forbidden|self_only|ask` — بوابة محاكاة OFF مقبولة مشروطًا
  (`docs/VERIFICATION_M3_WIP.md`). هذا القائم هو **خط الأساس** الذي يجب أن يفوز عليه أي بديل قياسًا.
- محركات القرار: أداء LAN على أندرويد فيزيائي، سلوك UDP محجوب، NAT/CGNAT، هوية WASL القائمة
  (Ed25519 + بصمات مثبتة)، بطارية/CPU على OEMَين، وكلفة بناء/صيانة الاكتشاف وNATTraversal.

## 2) حزمة الأدلة الرسمية المؤرخة (P2B-1.1) — جُلبت 2026-12-15 من المصادر الرسمية
| ادعاء قدرة | الدليل الرسمي | المصدر |
|---|---|---|
| Iroh افتراضيًا يستخدم relays إنتاج n0 عامة محدودة المعدل بلا ضمانات؛ `RelayMode::Disabled` متاح صراحة لإلغاء Relay كليًا، وCustom بعناوين مستخدم | FAQ: «By default iroh is configured with several public rate-limited relay servers run by number 0» + مثال `RelayMode::Disabled`؛ Relays: «Public relays… suitable for development and testing» | docs.iroh.computer/about/faq، ‏docs.iroh.computer/concepts/relays (جُلبا 2026-12-15) |
| Relay يمرّر مشفّرًا طرفيًا موجّهًا بـEndpointId ولا يفك؛ يعرف EndpointId الطرفين وIPهما وحجم الحركة حتى قيام المباشر | FAQ: «all connections in iroh are end-to-end encrypted… relay theoretically knows that Endpoint ID X talks to Endpoint ID Y and how many bytes»؛ Relays: «cannot read any of the traffic» | المرجعان أعلاه |
| Iroh يساعد hole-punching عبر Relay ثم يهاجر لمباشر UDP، ويبقى على Relay سقوطًا عند التعذر؛ ~9/10 اتصالات مباشرة (ادعاء ناشر لا قياسنا) | FAQ/Relays: أدوار Relay (NAT Traversal + Encrypted fallback)، «roughly 9 out of 10 connections go direct» | المرجعان أعلاه |
| تشغيل Relay ذاتي موثق رسميًا: كود `iroh-relay` مفتوح، خادم بـIP عام+DNS+ACME مدمج، وضبط URL في Endpoint؛ Dedicated بإصدار مقفل | FAQ: «running your own is possible… self-host on a server with a public IP and a DNS name… Automatic TLS via ACME is built in»؛ Relays: «Deploy your own relay» | المرجعان أعلاه — **وجود التشغيل الذاتي موثق؛ تشغيله ضمن WASL ‏NOT VERIFIED حتى تجربة P2-F** |
| اتصال Iroh بـEndpointId (مفتاح Ed25519 عام) + EndpointAddr (RelayUrl وعناوين مباشرة) + ALPN؛ الاكتشاف قابل للتركيب (`address_lookup`، DNS)؛ الهوية مصادقة عند القبول وقرار القبول للتطبيق/hooks | docs.rs/iroh ‏1.7.0 ‏(جُلب 2026-12-15): §Connection Establishment/§Encryption/§Address Lookup؛ FAQ ‏(hooks/allowlist) | docs.rs/iroh/1.7.0 |
| Endpoint IDs منحصرة بـEd25519 في Iroh | FAQ: «No. Iroh endpoint IDs are Ed25519 keys» | docs.iroh.computer/about/faq |
| 0-RTT في Iroh اختياري مع تحذيرات forward-secrecy موثقة | FAQ: «opt-in 0-RTT feature» مع تنبيه | المرجع نفسه |
| Quinn: QUIC بـTLS 1.3 (تشفير وتحقق هوية مدمجان)، شهادات CA أو self-signed للتشفير وحده، streams بلا حظر ترتيب بين التدفقات وتحكم ازدحام موحد | docs.rs/quinn ‏0.11.12 ‏(جُلب 2026-12-15): §About QUIC | docs.rs/quinn/0.11.12 |
| Quinn وحده لا اكتشاف/NAT/Relay مدمجة — الاتصال بعنوان ويُبنى الاكتشاف/العبور في التطبيق | بحث P2B-1.1 ‏(`Endpoint::connect(addr, server_name)`) — docs.rs/quinn | docs.rs/quinn |
| Iroh بلا Relay يعمل بعناوين مباشرة/بحث محلي LAN؛ عند حجب UDP يبقى Relay (TCP 443) سقوطًا إن سمحت السياسة | FAQ ‏(ports: ‏TCP 443 للـRelay إلزامي وحيدًا، UDP للمباشر؛ ‏«will work behind TCP-only firewalls… fall back to the relay») | المرجع نفسه |

> تثبيت الإصدارات: أرقام الحزم أعلاه كما ظهرت على docs.rs بتاريخ الجلب (iroh 1.7.0، quinn 0.11.12)؛
> عند أي قرار لاحق يُعاد التثبيت على الإصدارات المرشحة فعلًا للدمج. أدلة بحث سابقة عبر Context7
> (iroh 0.95.1، ‏RelayMode::Custom ≥1 وDnsDiscovery/Pkarr/DHT) متوافقة في الجوهر وتبقى إحالة لا أساس وحيد.

## 3) الخيارات والفروق الحاسمة (بلا أرقام مختلقة)
| البعد | O1 إبقاء mTLS/TCP (الحالي) | O2 Quinn QUIC + rustls | O3 Iroh (QUIC + اكتشاف/عبور مدمج) |
|---|---|---|---|
| LAN throughput | مثبت محاكاةً فقط؛ قياس فيزيائي P2-A غير منشور بعد | متوقع منافسة QUIC نظريًا — **غير مقاس** | ‏**غير مقاس** |
| UDP محجوب | يعمل (TCP) — مثبت | لا مسار QUIC ولا Relay مدمج ← فشل حتى يبني WASL بديلًا | مباشر يفشل؛ Relay عبر TCP 443 سقوط ممكن **إن سمحت سياسة Relay** (Zero-Cloud يمنعه) |
| شبكتان/NAT/CGNAT | لا عبور حاليًا (LAN/Cached/يدوي فقط) | لا عبور مدمج — يلزمه Rendezvous/Relay من P2-F | hole-punching + Relay سقوط مدمجان (ادعاء ناشر ~9/10، غير مقاس عندنا) |
| الاكتشاف | Orchestrator الحالي (Cached/LAN beacons تجريبية) | يبنيه WASL كاملًا (لا شيء مدمج) | قابل للتركيب (Static/mDNS/DNS/DHT…) + بحث محلي |
| الهوية | بصمات شهادات مثبتة + تحدّي Ed25519 (مثبت) | شهادة/server_name تُربط بالبصمات المثبتة (تصميم، غير مختبر) | EndpointId ‏Ed25519 يلائم مفاتيح WASL طبيعيًا + hooks للسماح (تصميم، غير مختبر) |
| افتراضي خارجي | صفر (Zero-Cloud افتراضي) | صفر افتراضيًا (لا شيء مدمج) | **افتراضي n0 عام — ممنوع في WASL بأي وضع**؛ يلزم Disabled/Custom صريح |
| كلفة البناء | صفر إضافي (قائم ومختبَر) | اكتشاف+NAT+Relay كاملة على WASL | أقل بناء عبور، لكن اعتماد سلوك افتراضي يجب تعطيله/ضبطه وتدقيقه |

## 4) خطة القياس المانع قبل أي قرار (P2B-1.2/1.3/1.4 — لم تُنفّذ بعد)
1. على خلايا P2A-1.1 بحالة `MEASURED` فقط (بعد تصحيحات المصفوفة الخمسة المنفذة في `f46c54a` لاحقًا)،
   بنفس حزمة P2-A: LAN واحد ← شبكتان مختلفتان ← UDP محجوب/مقيّد ← CGNAT/متماثل موثق؛
   لكل وسيلة مجرّبة فعلًا (mTLS/TCP أساسًا حتمًا، وQuinn، وIroh إن جُرّب نموذجَها) تُنشر السرعة
   وزمن الاستئناف والاكتشاف والفشل وأسبابه. خلية `NOT VERIFIED` تُسقط خلية مقارنتها ولا تُقدَّر.
2. سياسة Relay ثلاثية مختبَرة حيًا لكل وضع: **ممنوع** (RelayMode::Disabled/لا relay + اكتشاف Static/mDNS فقط + صفر اتصال n0 مثبت بسجل/التقاط)، **ذاتي** (عناوين مستخدم فقط، عقد P2-F)، **اسأل** (تصريح لكل اتصال + مسار Direct/Relay مرئي دائمًا) — وZero-Cloud يعلو الثلاثية ويُختبَر داخل سيناريو القرار. بيانات وسيط وصفية مصرح بها: EndpointId/عناوين IP/توقيت/أحجام.
3. هوية وسلامة فوق الوسيلة المعتمدة: ربط مثبت بالبصمات ورفض غير المثبت، 0-RTT معطّل افتراضيًا
   (لا أوامر نقل early-data)، BLAKE3 وتوقيع manifest كما هما، وإعادة اختبار الإطارات الخبيثة (GAP-7) على الوسيلة قبل اعتمادها.
4. الترتيب الإجرائي: حكم البحث على حزمة الأدلة هذه ← نموذج قياس مقارن (كود تجريبي خلف علم) ← تعديل هذه الوثيقة بقرار مسبب بالأرقام ← حكم بحث ختامي. لا كود نقل اعتماد قبل الحكم.

## 5) القرار (مؤجل) والتراجع
- **القرار: مؤجل حتى اكتمال §4.** أي اختيار الآن (بما فيه «إبقاء TCP نهائيًا») بلا قياسات P2-A المقارنة
  مرفوض شكليًا بموجب P2B-1.5. الفرضيات المراد حسمها قياسًا: ‏H1 تكافؤ/تفوق LAN، H2 أثر Iroh في
  الاكتشاف/الاستئناف عابر NAT، H3 تفوق TCP عند حجب UDP.
- **مرفوض من الآن بلا انتظار قياس:** أي افتراضي Relay عام (n0) في أي وضع WASL؛ والقرار من أدبيات/أرقام طرف ثالث.
- **التراجع المحفوظ:** mTLS/TCP الحالي يبقى خلف واجهة النقل (`core.transport`) مختبَرًا ببوابة OFF،
  ولا يُزال حتى إغلاق بوابة Phase 2 — وأي اعتماد QUIC مشروط ببقائه سقوطًا عند حجب UDP ما لم تُثبت القياسات عكس ذلك مع قرار موثق.
