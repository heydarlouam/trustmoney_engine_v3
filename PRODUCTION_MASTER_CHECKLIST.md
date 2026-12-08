# TrustMoney V3 — نقشه‌راه و چک‌لیست واحد آمادگی انتشار

> **مرجع واحد وضعیت پروژه:** از این فایل برای ثبت پیشرفت، موانع، شواهد و قدم بعدی استفاده می‌شود. رودمپ‌ها و گزارش‌های قدیمی‌تر صرفاً مرجع تاریخی/تخصصی هستند و نباید وضعیت جاری را جداگانه اعلام کنند.
>
> **سیاست اجرای کار:** هر بسته ابتدا بررسی و پیاده‌سازی می‌شود؛ تست‌های نهایی، یکپارچه و سراسری همگی به انتهای پروژه موکول شده‌اند. در طول توسعه تست اجرا نمی‌کنیم. هیچ موردی صرفاً به‌دلیل وجود کد «تکمیل‌شده» محسوب نمی‌شود.
>
> **محدوده:** دمو تریدینگ TrustMoney V3، یک Engine فعال، Supabase، Cloudflare Price Worker، Cloudflare Order Worker و اپ Flutter.
>
> **آخرین ثبت وضعیت:** 2026-12-08  
> **شاخه پیش‌فرض مخزن Engine:** `main`  
> **مخزن مرجع این فایل:** `heydarlouam/trustmoney_engine_v3`

## راهنمای وضعیت

- [ ] انجام‌نشده
- [~] در حال انجام / نیازمند بررسی
- [x] پیاده‌سازی یا بررسی مستند شده؛ پذیرش نهایی همچنان تابع Gateهای این فایل است
- **مسدود:** وابسته به دسترسی، تصمیم یا سرویس بیرونی

هر آیتم باید با مسیر فایل/کامپوننت، تغییر موردنیاز، وابستگی، نتیجه و مدرک نهایی بسته شود. وضعیت تست‌های تاریخی با پذیرش نهایی اشتباه گرفته نشود.

---

## 0. کنترل نسخه‌ها و یکپارچه‌سازی

| شناسه | کار | وضعیت | وابستگی / مدرک |
|---|---|---|---|
| V0.1 | تعیین `main` به‌عنوان شاخه پیش‌فرض و نقطه انتشار نهایی Engine | [x] | GitHub default branch |
| V0.2 | بررسی اختلاف `main` با شاخه یکپارچه‌سازی و تعیین تکلیف تغییرات دو طرف | [x] | پنج commit اختصاصی main فقط مستنداتی بودند؛ با حفظ نسخه کامل‌تر integration در merge commit حل شدند. PR #32 با موفقیت به main ادغام شد |
| V0.3 | بررسی زنجیره PRهای Engine، به‌خصوص PRهای #23، #29 و #30 و وابستگی‌هایشان | [x] | تغییرات منتخب کد/مستندات در شاخه یکپارچه‌سازی جمع و از طریق PR #32 به main منتقل شد؛ پذیرش زنده Price Worker همچنان Gate بیرونی است |
| V0.4 | تعیین تکلیف PR #31 اسنپ‌شات Schema فقط پس از بازبینی محتوای DDL | [~] | PR باز؛ Snapshot نباید روی Supabase اعمال شود |
| V0.5 | حفظ تاریخچه و جلوگیری از حذف/ادغام شاخه‌ها بدون تأیید صریح | [x] | قاعده عملیاتی پروژه |

## 1. معماری و مرز مالکیت سرویس‌ها

| شناسه | کار | وضعیت | خروجی مورد انتظار |
|---|---|---|---|
| A1 | تثبیت مرز مالکیت: Engine مسئول تصمیم و محاسبات معاملاتی؛ Supabase مرجع حساب و تاریخچه؛ Flutter مصرف‌کننده APIها | [x] | قرارداد معماری واحد |
| A2 | تثبیت مسیر قیمت BiQuote → Price Worker / Durable Object → Engine و عدم ذخیره Feed قیمت در Supabase | [x] | قرارداد Price Feed |
| A3 | تثبیت مالکیت مالی: واریز، برداشت، تأیید/رد و اصلاح موجودی مستقیماً در Supabase | [x] | Engine هیچ Financial Worker یا مصرف‌کننده صف مالی نداشته باشد |
| A4 | تثبیت Order Worker به‌عنوان Gateway صرفاً سفارش؛ بدون پردازش واریز/برداشت | [~] | کد و README هر سه مخزن با این مرز هماهنگ شوند |
| A5 | تثبیت هدف استقرار: یک Engine فعال با SQLite پایدار؛ Multi-Engine و Multi-host فعلاً خارج از محدوده | [x] | تصمیم معماری ثبت‌شده |
| A6 | تطبیق تمام READMEها، قراردادها و Roadmapها با معماری نهایی | [~] | حذف تناقض‌ها و ارجاع همه اسناد وضعیت به همین فایل |

## 2. Engine V3 — کد و پایداری

| شناسه | کار | وضعیت | مسیر / معیار تکمیل |
|---|---|---|---|
| E1 | تکمیل و بازبینی محاسبات Decimal، Margin، Commission، PnL و Account Metrics | [x] | ماژول‌های trading و account؛ پذیرش نهایی در بخش تست |
| E2 | تکمیل چرخه Market/Pending، Fill، Cancel، Close، Modify و SL/TP | [x] | processor، intake و مدل Order؛ پذیرش نهایی در بخش تست |
| E3 | تکمیل Liquidation اتمیک حساب و حفظ provenance قیمت | [x] | liquidation processor و Supabase sync |
| E4 | حفظ Account Snapshot در SQLite حتی وقتی حساب سفارش فعال ندارد | [x] | account repository؛ حذف نشدن رکورد حساب |
| E5 | حذف سفارش بسته از دیتابیس عملیاتی SQLite فقط پس از تأیید ثبت نهایی در Supabase | [x] | Outbox acknowledgement؛ حفظ audit/tombstone/idempotency metadata |
| E6 | تکمیل Account Bootstrap و Reconciliation بدون بازنویسی سفارش‌های فعال یا Floating PnL محلی | [~] | اختلاف نسخه/حساب و recovery پس از conflict باید بررسی و نهایی شود |
| E7 | اصلاح قرارداد Close خودکار SL/TP با RPC Supabase؛ شامل حفظ margin، close_reason و closed_at | [x] | بررسی دقیق processor و migration قرارداد Sync؛ رفع هر mismatch پیش از پذیرش |
| E8 | اعمال اولویت Liquidation حساب نسبت به پردازش SL/TP نمادمحور | [x] | مسیر market loop و ترتیب پردازش حساب |
| E9 | یکسان‌سازی اعتبارسنجی precision در سفارش اولیه و Protection Modification | [x] | validation در Engine با قواعد Instrument/Supabase هم‌راستا شود |
| E10 | تکمیل مدیریت خطا، Timeout، Retry، Idempotency و جلوگیری از اجرای دوباره | [~] | Intake، Outbox، receipt و request lock |
| E11 | تکمیل Tick Journal، Backpressure، Freeze و Recovery محلی | [~] | کد موجود بازبینی شود؛ پذیرش سراسری در انتهای پروژه |
| E12 | نهایی‌سازی تنظیمات محیطی، Logging، Health/Readiness و Shutdown امن | [~] | بدون افشای Token/Secret؛ runbook عملیاتی |

## 3. Price Worker و قرارداد زنده قیمت

مخزن: `heydarlouam/trustmoney-price-feed`

| شناسه | کار | وضعیت | خروجی مورد انتظار |
|---|---|---|---|
| P1 | تثبیت اتصال upstream به BiQuote و نگاشت هفت نماد | [x] | XAUUSD، XAGUSD، BTCUSD، ETHUSD، UKOIL، USOIL، US30 |
| P2 | تثبیت Durable Object و WebSocket health/handshake/tick | [x] | قرارداد پایه Worker |
| P3 | تکمیل Feed Status و وضعیت Open/Closed/Unknown هر نماد | [x] | جلوگیری از انتشار قیمت بسته به‌عنوان Tick جدید |
| P4 | بازبینی PR #4 و پیاده‌سازی Journal، Event ID، Sequence، Epoch، ACK و Replay | [~] | PR باز؛ قبل از Merge باید با Engine تطبیق کامل شود |
| P5 | تطبیق ایستا و نسخه‌بندی پیام‌های Worker با پروتکل v1 سمت Engine | [x] | handshake، resume، replay، ACK، recovery و retention gap |
| P6 | بررسی ماندگاری Journal بعد از Restart و رفتار Storage Failure | [ ] | مدرک Durable Object واقعی |
| P7 | بررسی مدیریت Token و دسترسی WebSocket | [~] | Secretها فقط در محیط امن؛ بدون درج در کد یا مستند عمومی |
| P8 | تکمیل مشاهده‌پذیری per-symbol: cursor، lag، queue، replay و recovery | [ ] | Health/metrics و runbook |
| P9 | آماده‌سازی استقرار و بازگشت نسخه (Rollback) | [ ] | فقط پس از تأیید صریح انتشار |

## 4. اتصال Engine ↔ Price Worker

| شناسه | کار | وضعیت | خروجی مورد انتظار |
|---|---|---|---|
| I1 | انتقال اتصال احراز هویت‌شده Engine به WebSocket Worker به شاخه یکپارچه‌سازی | [x] | PR #30 و شاخه وابسته؛ هنوز پذیرش زنده نشده |
| I2 | ذخیره اتمیک Tick و Source Cursor در SQLite | [x] | هیچ ACK قبل از Commit پایدار صادر نشود |
| I3 | مدیریت Duplicate، Event ID متناقض، Sequence Gap و Epoch Change | [x] | Fail Closed و جلوگیری از اثر تکراری |
| I4 | تکمیل Engine-side Replay تا High Watermark و تحویل بدون شکاف به Live | [~] | کد Engine منتقل و cursor boundary اعتبارسنجی شده؛ Worker PR #4 و پذیرش زنده هنوز باز است |
| I5 | تکمیل Recovery Pending و Recovery Clear فقط پس از replay_complete معتبر Worker | [x] | reconnect یا آخرین قیمت به‌تنهایی Recovery را پاک نکند |
| I6 | پذیرش مشترک Durable Object و Engine شامل Restart، قطع ACK، Replay و Retention Gap | [ ] | گزارش E2E با شواهد هر دو سرویس |
| I7 | اثبات آمادگی هفت نماد در زمان باز بودن بازار | [ ] | هر هفت نماد Fresh و Ready؛ پنجره و مدت Soak در برنامه پذیرش نهایی تعیین شود |

## 5. Supabase — Schema، RPC و داده

مخزن کد/مستندات: `heydarlouam/trustmoney_engine_v3`  
پروژه Supabase: `trustmoney_tm`

| شناسه | کار | وضعیت | خروجی مورد انتظار |
|---|---|---|---|
| S1 | حفظ Supabase به‌عنوان مرجع User، Account، Balance، Transaction و Order History | [x] | قرارداد داده |
| S2 | حفظ Financial RPCهای مستقیم و تراکنشی؛ مستقل از روشن بودن Engine | [x] | مهاجرت Cutover و قرارداد فعلی |
| S3 | اطمینان از اینکه Engine، `financial_events` را Poll/Claim/Lease/Apply نمی‌کند | [x] | مجوزهای RPC و کد Engine |
| S4 | تکمیل و بازبینی Order Intent و Order/Pending Fill/Liquidation Sync RPCها | [~] | قرارداد idempotent و محدود به service_role |
| S5 | بررسی و تعیین تکلیف اختلاف مستندات مالی قدیمی با Cutover جدید | [~] | به‌روزرسانی اسناد قدیمی؛ عدم تغییر منطق مالی بدون نیاز |
| S6 | بازبینی PR #31 اسنپ‌شات Schema و اطمینان از DDL-only بودن آن | [~] | بدون داده، Secret یا اعمال خودکار روی Live |
| S7 | بازیابی ۱۶ منبع اصلی Migration مفقود از منبع معتبر | [ ] | فقط نسخه‌های اصلی؛ SQL تاریخی حدس زده نشود |
| S8 | اگر بازیابی دقیق ممکن نبود، تولید Canonical Schema Baseline با برچسب روشن | [ ] | Snapshot مرجع و اثبات Rebuild روی دیتابیس ایزوله |
| S9 | تثبیت روش Backup، نگهداری Snapshot و Restore Drill | [ ] | نسخه پشتیبان قابل بازیابی و گزارش Restore |
| S10 | بازبینی RLS، Policies، Grants، SECURITY DEFINER، search_path و دسترسی نقش‌ها | [~] | ماتریس مجوزها و گزارش امنیتی |
| S11 | بررسی هشدارهای باقیمانده Supabase و تعیین اقدام/پذیرش ریسک | [~] | هشدار Auth leaked-password protection قبلاً ثبت شده؛ وضعیت روز باید دوباره خوانده شود |
| S12 | عدم ایجاد Table/Column/Migration جدید بدون نیاز اثبات‌شده و تأیید صریح | [x] | قاعده ثابت پروژه |

**یادداشت صحت داده:** اعداد ۳۳ Migration ثبت‌شده، ۱۷ فایل SQL موجود و ۱۶ منبع تاریخی مفقود، آخرین اعداد ثبت‌شده در مستندات هستند و ممیزی زنده جدید محسوب نمی‌شوند. پیش از پذیرش نهایی باید وضعیت Live دوباره فقط‌خواندنی بررسی شود.

## 6. Cloudflare Order Worker

مخزن: `heydarlouam/trustmoney-order-worker`

| شناسه | کار | وضعیت | خروجی مورد انتظار |
|---|---|---|---|
| W1 | بازبینی مسیرهای HTTP، احراز هویت، اعتبارسنجی و Idempotency | [~] | کد موجود و PRهای قبلی؛ تطبیق با Engine فعلی |
| W2 | محدود نگه‌داشتن Worker به Gateway سفارش | [x] | مرز کد سفارش‌محور است؛ README در شاخه `integration/architecture-doc-sync` مخزن Order Worker اصلاح شد؛ هنوز Merge نشده است |
| W3 | تطبیق API Request/Response با Intake و Order Intent Engine | [ ] | قرارداد نسخه‌بندی‌شده و خطاهای استاندارد |
| W4 | مدیریت Timeout، Retry و درخواست‌های تکراری بدون سفارش تکراری | [ ] | Retry امن و شناسه درخواست پایدار |
| W5 | تکمیل Observability، Rate Limit، Abuse Protection و Runbook | [ ] | لاگ امن، بدون Token و اطلاعات حساس |
| W6 | پذیرش زنده Worker → Engine و رفتار قطع/وصل Engine | [ ] | فقط بعد از آماده بودن Engine |
| W7 | استقرار و Rollback | [ ] | پس از بسته‌شدن Gateهای Engine و تأیید صریح |

**قید انتشار:** Order Worker تا بسته‌شدن Gateهای Single Engine و تأیید صریح، به Production متصل یا Deploy نشود.

## 7. Flutter و تجربه کاربر

**وضعیت دسترسی:** مخزن Flutter در GitHub متصل‌شده فعلی در دسترس نیست؛ بنابراین این بخش هنوز ممیزی کد نشده است.

| شناسه | کار | وضعیت | وابستگی / خروجی |
|---|---|---|---|
| F1 | اتصال مخزن Flutter به دسترسی GitHub پروژه | مسدود | دسترسی مخزن لازم است |
| F2 | تطبیق Login/Profile/Account با قرارداد Supabase | [ ] | مخزن Flutter |
| F3 | تطبیق درخواست Deposit/Withdrawal و پاسخ synchronous RPC | [ ] | پاسخ مالی بدون نیاز به Engine |
| F4 | تطبیق Admin/Deputy permissions و نمایش عملیات مالی | [ ] | Admin مجاز؛ Deputy فقط خواندنی |
| F5 | اتصال قیمت‌ها به Price Worker و مدیریت stale/disconnected/closed | [ ] | قرارداد Feed |
| F6 | اتصال سفارش‌ها از مسیر Order Worker و نمایش وضعیت واقعی سفارش | [ ] | قرارداد Gateway و Engine |
| F7 | مدیریت خطا، Retry، Idempotency و قطع اینترنت در UI | [ ] | جلوگیری از ارسال چندباره سفارش |
| F8 | بررسی امنیت Client، عدم وجود Service Role Key و مدیریت Session | [ ] | بازبینی امنیتی Flutter |
| F9 | پذیرش کامل مسیر کاربر از ثبت‌نام تا معامله و تاریخچه | [ ] | پس از دسترسی به مخزن و تکمیل سرویس‌ها |

## 8. امنیت، عملیات و آمادگی انتشار

| شناسه | کار | وضعیت | خروجی مورد انتظار |
|---|---|---|---|
| O1 | بازبینی کامل احراز هویت و مجوزهای بین Flutter، Worker، Engine و Supabase | [~] | ماتریس اعتماد و مجوز |
| O2 | بازبینی Secretها، Rotation و عدم ثبت در Log | [ ] | فهرست Secretهای لازم و محل نگهداری امن |
| O3 | تکمیل Health، Readiness، Monitoring و Alerting | [~] | وضعیت مستقل Engine، Price Worker، Order Worker و Supabase |
| O4 | تکمیل Runbook شروع/توقف، Restart، Recovery و Rollback | [ ] | دستورالعمل عملیاتی |
| O5 | تکمیل Backup/Restore و Reconciliation پس از بازیابی | [ ] | Restore Drill موفق |
| O6 | بررسی ظرفیت، Queue Age، Outbox، SQLite growth و محدودیت‌های تک‌نمونه‌ای | [ ] | آستانه و هشدار |
| O7 | آماده‌سازی محیط سرور Engine و تنظیمات Production | [ ] | هنوز استقرار نهایی تأیید نشده |
| O8 | تعیین سیاست نگهداری Log، Audit و داده‌های عملیاتی | [ ] | بدون حذف تاریخچه مالی/سفارش |
| O9 | تهیه Release/Rollback Plan برای هر سرویس | [ ] | ترتیب انتشار و برگشت نسخه |
| O10 | پذیرش نهایی Demo Production و ثبت تصمیم Go/No-Go | [ ] | فقط پس از عبور از همه Gateها |

## 9. مرحله آخر — اجرای یک‌جای تمام تست‌ها و پذیرش

> **طبق تصمیم پروژه، هیچ تست جدیدی در مراحل توسعه اجرا نمی‌شود.** این بخش آخرین مرحله است و پس از بسته‌شدن اصلاحات کد، قراردادها، مستندات و زیرساخت اجرا خواهد شد. تست‌های تاریخی صرفاً شواهد قبلی‌اند و جای این پذیرش نهایی را نمی‌گیرند.

| شناسه | مجموعه تست نهایی | وضعیت | معیار قبولی |
|---|---|---|---|
| T1 | Engine Unit/Integration و Regression کامل | [ ] | تمام تست‌ها سبز؛ بدون تست Skip/Cancelled غیرموجه |
| T2 | Python Version Matrix، Ruff، Mypy و Dependency Security Scan | [ ] | تمام Jobها روی SHA نهایی موفق |
| T3 | محاسبات مالی، هفت Instrument، Precision و Boundary | [ ] | تطبیق با مرجع مستقل و قرارداد Supabase |
| T4 | چرخه کامل Market/Pending، SL/TP، Cancel، Close و Modify | [ ] | بدون وضعیت نامعتبر یا اثر تکراری |
| T5 | Race و Concurrency: Fill در برابر Cancel/SLTP/Modify و سفارش هم‌زمان | [ ] | نتیجه اتمیک و Idempotent |
| T6 | Liquidation چندنمادی، Restart و بازیابی | [ ] | کامل یا توقف Fail-Closed؛ بدون Liquidation نیمه‌کاره |
| T7 | SQLite Crash/Restart، Outbox، Idempotency و پاک‌سازی سفارش | [ ] | Sync پیش از حذف؛ حفظ Tombstone و Audit |
| T8 | Supabase PostgREST، RLS، RPC، Grants و Financial Workflow | [ ] | مسیرهای User/Admin/Deputy و Exact-once |
| T9 | Price Worker Durable Object: Restart، Storage Failure، ACK Loss و Replay | [ ] | هیچ Tick تأییدنشده از دست نرود |
| T10 | Engine ↔ Worker هفت‌نمادی، Sequence/Epoch/Gap/Recovery | [ ] | تحویل بدون شکاف و Ready معتبر |
| T11 | Network Chaos، Disconnect/Reconnect، Timeout و Rate Limit | [ ] | بازیابی امن و عدم اجرای معامله با داده نامعتبر |
| T12 | Mixed Load و Soak | [ ] | Queue/Latency/SQLite در حدود تعیین‌شده |
| T13 | Backup/Restore و تطبیق مجدد با Supabase | [ ] | بازیابی واقعی و بدون از دست‌رفتن تاریخچه |
| T14 | Order Worker ↔ Engine E2E | [ ] | Auth، Validation، Idempotency و Retry |
| T15 | Flutter ↔ Supabase/Price Worker/Order Worker E2E | [ ] | مسیر کامل کاربر و نقش‌ها |
| T16 | Security Review و Release Checklist | [ ] | هیچ Blocker امنیتی باز نماند |
| T17 | Smoke نهایی پس از Deploy آزمایشی و Rollback Drill | [ ] | سلامت همه سرویس‌ها و برگشت‌پذیری |

**قانون بستن پروژه:** فقط وقتی تمام Gateهای لازم این بخش با SHA، لینک Run، گزارش و نتیجه روشن ثبت شدند، وضعیت پروژه می‌تواند «آماده انتشار دمو» شود. سبز بودن CI به‌تنهایی مجوز Deploy یا استفاده با پول واقعی نیست.

---

## 10. گزارش پیشرفت و ثبت تغییرات

برای هر بسته تکمیل‌شده این اطلاعات ثبت شود:

- تاریخ و شناسه بسته:
- مخزن / شاخه:
- SHA قبل و بعد:
- فایل‌ها و تغییرات:
- مواردی که عمداً تغییر نکردند:
- وابستگی‌ها و ریسک‌های باقی‌مانده:
- شواهد بازبینی کد:
- شواهد تست نهایی (فقط در مرحله ۹):
- PR / Commit:
- وضعیت نهایی و قدم بعدی:

### قواعد غیرقابل‌تغییر

1. کارها یکی‌یکی پیش می‌روند؛ هر بسته قبل از شروع بسته بعدی مستند می‌شود.
2. تست‌های جدید تا مرحله ۹ اجرا نمی‌شوند.
3. هیچ Merge، حذف Branch، تغییر Schema/Data، تغییر Secret یا Deploy بدون مجوز صریح انجام نمی‌شود.
4. Migration تاریخی مفقود بازسازی حدسی نمی‌شود.
5. هیچ‌گاه اطلاعات مالی، تاریخچه سفارش یا Audit برای ساده‌سازی حذف نمی‌شود.
6. وضعیت «پیاده‌سازی شده» با «پذیرفته‌شده برای انتشار» یکی نیست.


---

## 11. ممیزی تمام برنچ‌های Engine و تصمیم انتقال

**تاریخ ممیزی:** 2026-12-08  
**مخزن:** `heydarlouam/trustmoney_engine_v3`  
**شاخه کاری یکپارچه‌سازی:** `integration/engine-refactor`  
**تعداد برنچ‌ها:** 32 برنچ در ممیزی اولیه؛ با ایجاد شاخه یکپارچه‌سازی اکنون 33 برنچ  
**مبنای انتخاب:** `production-readiness`؛ در مقایسه با `main` در زمان ممیزی 174 commit جلو و 5 commit عقب بود. مقایسه‌ها بر اساس GitHub Compare و PRهای ثبت‌شده انجام شدند. هیچ شاخه‌ای حذف یا Merge نشده است.

| برنچ | حوزه / نتیجه ممیزی | تصمیم |
|---|---|---|
| `main` | شاخه پیش‌فرض؛ مبنای نسخه‌های ادغام‌شده PRهای اولیه | مرجع اصلی انتشار؛ فعلاً بدون تغییر |
| `production-readiness` | تجمیع اصلاحات PRهای 24 تا 29 و پایهٔ مناسب‌تر برای Engine | مبنای شاخه یکپارچه‌سازی |
| `integration/engine-refactor` | شاخه تجمیع نهایی؛ ادغام‌شده در `main` از طریق PR #32 | نسخه‌های منتخب PR #30، اصلاحات SL/TP، اولویت Liquidation، Recovery و اسناد منتخب Supabase در PR #32 ادغام شدند؛ شاخه نگه داشته شده و حذف نشده است |
| `feat/engine-price-feed-protocol-v1` | پروتکل v1، احراز هویت، Source Cursor، Replay و ACK؛ 50 commit جلو و 69 عقب نسبت به production-readiness | فایل‌های کد و تست مربوط به پروتکل به‌صورت انتخابی منتقل شدند؛ شاخه اصلی حفظ شد |
| `fix/outbox-account-version-recovery` | اصلاح بازیابی تعارض نسخه حساب؛ PR #24 | در production-readiness موجود؛ انتقال مجدد لازم نیست |
| `fix/account-snapshot-reconciliation` | Reconciliation حساب‌های دارای سفارش و حساب‌های Idle؛ PR #25 | در production-readiness موجود؛ انتقال مجدد لازم نیست |
| `fix/order-idempotency-replay` | Idempotency و Replay درخواست سفارش؛ PR #26 | در production-readiness موجود؛ انتقال مجدد لازم نیست |
| `fix/order-intent-replay-idempotency` | تلاش قبلی برای Replay؛ PR #27 | توسط PR #26 جایگزین شده؛ انتقال نشود |
| `fix/closed-market-margin-liquidation` | حسابداری Margin در بازار بسته و Liquidation؛ PR #28 | در production-readiness موجود؛ انتقال مجدد لازم نیست |
| `fix/tick-queue-backpressure-engine` | Tick Journal پایدار، پردازش نمادمحور و Recovery؛ PR #29 | در production-readiness موجود؛ انتقال مجدد لازم نیست |
| `feature/atomic-liquidation-outbox-recovery` | پیاده‌سازی قدیمی Liquidation/Outbox؛ تاریخچه قدیمی‌تر از نسخه فعلی | با PR #2 و اصلاحات بعدی جایگزین شده؛ انتقال نشود |
| `phase-1-foundation-hardening` | سخت‌سازی اولیه؛ PR #1 | در main ادغام شده و بسیار قدیمی است |
| `work/financial-http-acceptance` | پذیرش مالی و چرخه HTTP؛ PR #3 | در main ادغام شده؛ انتقال مجدد لازم نیست |
| `work/supabase-schema-sync` | مالکیت مالی Supabase و همگام‌سازی Schema؛ PR #4 | در main ادغام شده؛ انتقال مجدد لازم نیست |
| `work/order-http-lifecycle-coverage` | پوشش HTTP چرخه سفارش؛ PR #5 | در main ادغام شده؛ انتقال مجدد لازم نیست |
| `work/docs-sync-current-state` | همگام‌سازی وضعیت مستندات؛ PR #6 | در main ادغام شده؛ مرجع وضعیت اکنون این چک‌لیست است |
| `work/auth-advisory-status` | ثبت هشدار امنیتی Auth؛ PR #8 | در main ادغام شده؛ وضعیت زنده در Gate امنیتی دوباره بررسی شود |
| `work/market-state-worker-compat` | سازگاری اولیه Feed و Market State؛ PR #9 | توسط PR #21 جایگزین شده؛ انتقال نشود |
| `work/remove-engine-financial-workflow` | انتقال مالکیت مالی از Engine به Supabase؛ PR #12 | در main ادغام شده؛ معماری فعلی حفظ شود |
| `work/admin-deputy-read-only` | محدودیت نقش Deputy؛ PR #11 | در main ادغام شده؛ انتقال مجدد لازم نیست |
| `work/admin-deputy-access-audit` | ممیزی اولیه دسترسی Admin/Deputy؛ PR #14 | توسط PR #15 جایگزین شده |
| `work/admin-deputy-access-audit-v2` | دسترسی فقط‌خواندنی مدیریت؛ PR #15 | در main ادغام شده؛ انتقال مجدد لازم نیست |
| `ci/isolated-admin-deputy-rls` | برنچ موقت اجرای تست RLS؛ PR #16 | فقط CI؛ بسته شده و نباید به‌عنوان کد محصول منتقل شود |
| `ci/admin-deputy-rls-postgrest-verification` | برنچ موقت تأیید JWT/RLS؛ PR #17 | فقط CI/تأیید؛ مبنای محصول نیست |
| `ops/production-backup-before-admin-deputy-migration` | نسخه اولیه Backup؛ PR #18 | در main ادغام شده و توسط نسخه بعدی Backup تکمیل شده |
| `ops/public-repo-encrypted-backup` | Backup رمزنگاری‌شده برای مخزن Public؛ PR #19 | در main ادغام شده؛ Run/Restore عملیاتی هنوز Gate جداگانه است |
| `work/phase-3-engine-resilience` | تاب‌آوری پردازش نماد و حساب؛ PR #20 | در main ادغام شده؛ انتقال مجدد لازم نیست |
| `work/phase-3-market-state-contract` | قرارداد Market State و Reopen؛ PR #21 | در main ادغام شده؛ انتقال مجدد لازم نیست |
| `work/admin-deputy-security-audit` | ممیزی امنیتی اولیه Admin/Deputy؛ PR #13 | توسط PR #22 جایگزین شده |
| `security/admin-deputy-global-read-audit` | ممیزی Global Read برای Deputy؛ PR #22 | در main ادغام شده؛ انتقال مجدد لازم نیست |
| `work/docs-final-verification` | تکمیل شواهد و مستندات قدیمی | تاریخی؛ مرجع وضعیت جاری نیست |
| `docs/live-supabase-engine-contract-audit` | ممیزی مستندات قرارداد زنده Supabase؛ PR #23 باز | اسناد منتخب مالی، Schema، Contract، Security، Backup و GitHub Sync به integration منتقل شدند؛ PR باز و مستقل باقی بماند |
| `automation/supabase-schema-snapshot` | Snapshot زنده Schema؛ PR #31 باز | جداگانه بازبینی شود؛ بدون Merge یا اعمال DDL |
 
### نتیجه انتخاب نسخه‌ها به تفکیک حوزه

| حوزه | نسخه منتخب | وضعیت انتقال |
|---|---|---|
| Foundation، Order Lifecycle، Supabase financial ownership | main و PRهای ادغام‌شده 1 تا 23 | در مبنای production-readiness وجود دارد |
| Outbox account-version recovery | PR #24 | از قبل در مبنا وجود دارد |
| Account snapshot reconciliation | PR #25 | از قبل در مبنا وجود دارد |
| Order request idempotency | PR #26؛ نه PR #27 | از قبل در مبنا وجود دارد |
| Closed-market margin/liquidation | PR #28 | از قبل در مبنا وجود دارد |
| Durable per-symbol Tick journal/backpressure | PR #29 | از قبل در مبنا وجود دارد |
| Worker protocol v1 و Engine source cursor | PR #30 + Worker PR #4 | کد Engine به integration منتقل شده؛ Worker هنوز Draft/open است |
| Live Supabase schema snapshot | PR #31 | جداگانه برای بازبینی نگه داشته شده |

### ثبت تغییرات شاخه یکپارچه‌سازی

- شاخه `integration/engine-refactor` از `production-readiness` ساخته شد.
- کد پروتکل v1، Source Cursor، Replay/ACK و تست‌های متناظر از PR #30 به‌صورت انتخابی منتقل شدند.
- مسیر Recovery اصلاح شد: فقط `replay_complete` با `recoveryRequired: false` می‌تواند Recovery محلی را از طریق callback صریح پاک کند.
- ACK فقط وقتی صف می‌شود که callback ذخیره پایدار صریحاً `True` برگرداند؛ Tick قبل از `resume_state` نماد پذیرفته نمی‌شود.
- `replay_complete` فقط وقتی recovery را پاک می‌کند که cursor پایدار SQLite دقیقاً به `highWatermark` Worker رسیده باشد؛ mismatch باعث fail-closed می‌شود.
- قرارداد بسته‌شدن خودکار SL/TP با RPC Supabase هم‌راستا شد: Margin اصلی حفظ، `close_reason` و `closed_at` ثبت می‌شوند.
- Liquidation حساب در Equity غیرمثبت بر اجرای SL/TP و Pending نمادمحور اولویت دارد؛ اگر Quote لازم برای Liquidation در دسترس نباشد، اجرای معاملاتی متوقف و حساب برای تصمیم منسجم بعدی نگه داشته می‌شود.
- اعتبارسنجی Precision قیمت‌های SL/TP در ایجاد سفارش و Protection Modification یکسان شد.
- اسناد زنده Supabase از PR #23 به‌صورت انتخابی منتقل شدند؛ گزارش 33 Migration، 17 SQL source و 16 source تاریخی مفقود به‌عنوان آخرین inventory شناخته‌شده ثبت شد. PR #24 account-version recovery gap را بسته و در قرارداد Supabase منعکس شد.
- تست‌های Regression متناظر اضافه/اصلاح شدند، اما عمداً اجرا نشده‌اند.
- آخرین commit کد پروتکل و قرارداد Replay: `8944074c83cc83215a1aaf2bcb96a366b48ea36d`؛ پس از آن فقط مستندات و چک‌لیست به‌روزرسانی شده‌اند. تست یا CI روی تغییرات شاخه اجرا نشده است.
- مخزن Order Worker نیز شاخه `integration/architecture-doc-sync` دارد که متن نادرست مالکیت مالی را اصلاح می‌کند؛ هنوز Merge نشده است.

### مواردی که هنوز انتقال یا تأیید نشده‌اند

1. PR #4 در مخزن Price Worker هنوز Draft/open است؛ هیچ Worker deploy یا merge نشده است.
2. پذیرش واقعی Cloudflare Durable Object ↔ Engine برای Restart، ACK loss، Replay، Retention Gap و Storage Failure اجرا نشده است.
3. PR #23 اسناد Supabase و PR #31 Schema Snapshot هنوز جداگانه نیازمند بازبینی‌اند.
4. Flutter repository هنوز در دسترسی GitHub موجود نیست.
5. تست‌های نهایی تمام مخازن و تست‌های E2E طبق تصمیم پروژه فقط در مرحله پایانی اجرا می‌شوند.



---

## 12. ممیزی عمیق فایل‌به‌فایل شاخه‌ها — در حال انجام

**محدوده جاری طبق دستور کاربر:** فقط مخزن `trustmoney_engine_v3`. بررسی Flutter و مخزن Order Worker متوقف است. کد Engine مربوط به دریافت و پردازش Price Feed داخل همین مخزن همچنان در محدوده است؛ کد خارجی Worker در این مرحله بررسی/تغییر نمی‌شود.

**شاخه هدف:** `integration/engine-refactor`  
**SHA مبنای این دور ممیزی:** `8b7550e50f9ff03d2a4c321ab7727544c4ad6d68`  
**وضعیت:** ممیزی اولیه همه ۳۲ شاخه انجام شده؛ ممیزی محتوایی پوشه‌ها و فایل‌های کاندید هنوز ادامه دارد. هیچ تستی اجرا نشده است.

### یافته‌های تأییدشده در دور اول مقایسه محتوا

| پوشه / فایل | شاخه مقایسه‌شده | یافته واقعی در محتوا | تصمیم فعلی |
|---|---|---|---|
| `src/trustmoney_engine/api/app.py` و `storage/sqlite_store.py` | `fix/order-intent-replay-idempotency` | نسخه شاخه قدیمی‌تر است؛ تست منفرد replay در آن با مجموعه دقیق‌تر تست‌های replay، ثبت مجدد Intent، هم‌زمانی retry و تفکیک شناسه‌های مستقل در شاخه هدف جایگزین شده است | کد شاخه هدف حفظ شود؛ انتقال مجدد انجام نشود |
| `marketdata/price_feed.py` | `work/market-state-worker-compat`، `work/phase-3-market-state-contract`، `work/phase-3-engine-resilience` | نسخه‌های قدیمی فاقد بخش‌هایی از parser پروتکل، اعتبارسنجی پیام، source cursor، persist-before-ACK، callbackهای recovery و مدیریت کامل پیام‌های replay هستند | نسخه شاخه هدف کامل‌تر است؛ انتقال از این شاخه‌ها انجام نشود |
| `marketdata/state.py` | `work/market-state-worker-compat`، `work/phase-3-market-state-contract` | نسخه قرارداد phase-3 با شاخه هدف هم‌خوان است؛ شاخه سازگاری قدیمی‌تر بخشی از بازیابی/restore را با API قدیمی‌تری پیاده می‌کند | نسخه شاخه هدف حفظ شود |
| `trading/market_loop.py` | سه شاخه phase-3 بالا | نسخه‌های قدیمی فاقد مسیرهای کامل per-symbol recovery، symbol lane مستقل، coherent account pass، replay handoff و metricهای جدید هستند | نسخه شاخه هدف کامل‌تر است؛ انتقال نشود |
| `trading/processor.py` | سه شاخه phase-3 بالا | نسخه شاخه هدف اعتبارسنجی مشترک precision برای Protection را اضافه دارد و منطق پردازش بازار بسته/لیکوییدیشن را کامل‌تر نگه می‌دارد | نسخه شاخه هدف حفظ شود |
| `trading/outbox.py`، `trading/outbox_recovery.py` و `storage/sqlite_store.py` | `feature/atomic-liquidation-outbox-recovery` | شاخه قدیمی فاقد ماژول مستقل `outbox_recovery.py` است؛ پیاده‌سازی فعلی در شاخه هدف شامل مسیر بازیابی و هماهنگی SQLite است | نسخه شاخه هدف حفظ شود؛ شاخه قدیمی کاندید انتقال نیست |
| `supabase/snapshots/live_schema.sql` | `automation/supabase-schema-snapshot` | فایل یکتا با ۱۰٬۱۸۱ خط است. اسکن کامل متن هیچ دستور `COPY` یا `INSERT INTO` نشان نداد؛ اما شامل Schemaهای مدیریت‌شده `auth`، `storage` و `vault`، مجوزها، Triggerها و تعریف RPCهای قدیمی مالی Engine نیز هست | فعلاً به کد فعال منتقل یا روی دیتابیس اعمال نشود؛ به‌عنوان Snapshot مرجع نیازمند بازبینی امنیتی/دامنه‌ای مستقل است |
| `README.md` و `docs/FINANCIAL_WORKFLOW_CUTOVER.md` | `main` در برابر شاخه هدف | پنج commit جلوتر main صرفاً مستنداتی‌اند. متن main در فایل Cutover چند عبارت تاریخی متناقض دارد؛ نسخه شاخه هدف شرح معماری، شواهد و Gateهای باقی‌مانده کامل‌تری دارد | محتوای فعلی شاخه هدف حفظ شود؛ commitهای مستنداتی main عیناً cherry-pick نشوند |

### شاخه‌هایی که در این دور هنوز ممیزی محتوایی‌شان کامل نشده است

- نسخه‌های مختلف CI و RLS: `ci/admin-deputy-rls-postgrest-verification`، `ci/isolated-admin-deputy-rls`
- نسخه‌های مختلف Admin/Deputy و Security: `work/admin-deputy-access-audit`، `work/admin-deputy-access-audit-v2`، `work/admin-deputy-read-only`، `work/admin-deputy-security-audit`، `security/admin-deputy-global-read-audit`
- اسناد زنده Supabase و نسخه‌های قدیمی Roadmap: `docs/live-supabase-engine-contract-audit`، `work/docs-final-verification`، `work/docs-sync-current-state`، `work/auth-advisory-status`
- Backup و عملیات: `ops/production-backup-before-admin-deputy-migration`، `ops/public-repo-encrypted-backup`
- Supabase schema/financial history و smoke scripts: `work/supabase-schema-sync`، `work/remove-engine-financial-workflow`، `work/financial-http-acceptance`، `work/order-http-lifecycle-coverage`
- بازبینی دقیق نسخه‌های کاندید در `automation/supabase-schema-snapshot` شامل `database.types.ts` و metadata snapshot
- تطبیق نهایی همه فایل‌های شاخه‌های اصلی با درخت کامل شاخه هدف و ثبت فایل‌های حذف‌شده/اضافه‌شده

**قانون ادامه:** اختلاف SHA یا تعداد commit به‌تنهایی معیار انتخاب نیست. برای هر فایل کاندید باید محتوای واقعی، وابستگی‌ها، قراردادهای مصرف‌کننده و اثر آن بر معماری فعلی بررسی شود. فقط بعد از این بررسی می‌توان فایل را منتقل یا رد کرد. تست‌ها همچنان فقط در مرحله نهایی اجرا می‌شوند.


### دور دوم ممیزی محتوایی و اصلاحات — 2026-12-08

#### بررسی قرارداد Pending در بازار بسته

- در ممیزی اولیه، تست قدیمی `work/financial-http-acceptance` و یک بند قدیمی‌تر مستندات به ثبت Pending در بازار بسته اشاره می‌کردند.
- تطبیق کامل `docs/MARKET_STATE_CONTRACT.md` نشان داد بخش صریح و نهایی `New-order gate clarification` تصمیم جدیدتر را مشخص کرده است: در بازار بسته ثبت هر سفارش جدید، شامل Market/Limit/Stop، رد می‌شود.
- اگر درخواست زمانی که بازار باز بوده پذیرفته شود ولی قبل از پردازش Intake بازار بسته شود، باید بدون مصرف تلاش مجدد در صف بماند و پس از بازگشایی پردازش شود. Pendingهای موجود مارجین رزروشده را حفظ می‌کنند و تا اولین Tick تازه پس از بازگشایی اجرا نمی‌شوند.
- تست قدیمی `test_pending_order_can_be_registered_while_market_is_closed` از شاخه قدیمی، به‌دلیل تعارض با این تصمیم نهایی منتقل نشد.
- تغییر موقتی API/Intake که در دور ممیزی بر اساس برداشت اولیه ایجاد شده بود، کاملاً برگردانده شد. API و Intake دوباره تمام سفارش‌های جدید را در بازار بسته رد/تعویق می‌کنند؛ `unknown` نیز fail-closed باقی می‌ماند.
- تست API به رد Pending در بازار بسته برگشت؛ تست Intake رفتار «بازار پس از پذیرش بسته می‌شود» را پوشش می‌دهد و تا بازگشایی بدون مصرف attempt منتظر می‌ماند. تست واحد Processor فقط quote-independent بودن محاسبه Pending را می‌سنجد و نامش برای جلوگیری از برداشت اشتباه اصلاح شد.
- اسناد `MARKET_STATE_CONTRACT.md` و `FINAL_ENGINE_AUDIT_PLAN.md` با تصمیم نهایی هم‌راستا شدند.
- هیچ تستی اجرا نشده است؛ اجرای همه تست‌ها به مرحله نهایی موکول است.

#### بررسی Admin / Deputy و CI

- Migration شمارهٔ `20261206143317_admin_deputy_management_read_access.sql` و فایل‌های Fixture/Audit/PostgREST در `work/admin-deputy-access-audit-v2` با فایل‌های شاخه هدف از نظر Blob SHA یکسان بودند.
- Workflow شاخه هدف نسبت به نسخه قدیمی CI، triggerهای قدیمی/Stacked PR را حذف کرده و migration filename جدید را اجرا می‌کند. فایل `docs/CI_RLS_TEST_TRIGGER.md` صرفاً trigger موقت PR بوده و منتقل نشد.
- Script امنیتی Admin/Deputy در شاخه‌های `work/admin-deputy-security-audit` و `security/admin-deputy-global-read-audit` عیناً با شاخه هدف یکسان بود؛ سند قدیمی `SECURITY_ADMIN_DEPUTY.md` در شاخه هدف به سیاست زندهٔ فعلی به‌روزرسانی شد.
- نسخه‌های قدیمی‌تر migration با timestamp `20261206120000` همان محتوای SQL migration فعلی `20261206143317` را داشتند؛ فایل قدیمی جداگانه منتقل نشد.

#### بررسی Backup، Schema Sync و PostgREST

- Workflow رمزنگاری‌شدهٔ Backup در `ops/public-repo-encrypted-backup` با نسخه شاخه هدف یکسان است؛ مستندات شاخه هدف سه خط تکمیلی دربارهٔ وضعیت Migration و محرمانگی Artifact دارند.
- Workflow و `supabase/config.toml` در `work/supabase-schema-sync` با شاخه هدف یکسان‌اند؛ سه migration مالی این شاخه نیز عیناً در شاخه هدف وجود دارند.
- `database.types.ts` شاخه قدیمی 446 خط داشت؛ نسخه زنده تولیدشده 998 خط است و RPCهای `engine_register_order_intent_v1` و `engine_reject_order_intent_v1` را نیز دارد. فایل types شاخه هدف با خروجی read-only پروژه زنده جایگزین شد.
- `migration_history.json` از خروجی read-only فهرست Migrationهای زنده بازتولید شد: 33 نسخه.
- `supabase/snapshots/README.md` و اسناد وضعیت/قرارداد Sync با موجودی 33 Migration و 17 فایل SQL هماهنگ شدند.
- Snapshot کامل `live_schema.sql` از PR #31 منتقل نشد: فایل 10,181 خطی شامل Schemaهای مدیریت‌شده `auth`، `storage` و `vault` و تعریف RPCهای legacy است؛ فایل schema-only است، اما Migration قابل اجرا نیست و موجودی 28 Migration آن از Snapshot جدید عقب‌تر است.

#### مغایرت Migration که مانع پذیرش نهایی است

- خروجی read-only Supabase، نسخهٔ زندهٔ `withdrawal_review_policy_v2` را `20261205121420` ثبت می‌کند.
- تمام شاخه‌های بررسی‌شده فایل `supabase/migrations/20261205115000_withdrawal_review_policy_v2.sql` را دارند و هیچ فایلی با پیشوند نسخهٔ زنده `20261205121420` پیدا نشد.
- بررسی read-only با `pg_get_functiondef` نشان داد تابع زنده `public.engine_complete_financial_event_v1` از `p_request_id` استفاده می‌کند، اما فایل SQL موجود به `v_request_id` اعلام‌نشده ارجاع می‌دهد. بنابراین فقط timestamp متفاوت نیست؛ body فایل نیز عین تعریف زنده نیست و ممکن است نسخهٔ تاریخی قبل از اصلاح باشد.
- این اختلاف صرفاً با Rename حدسی حل نمی‌شود. فایل فعلی دست‌نخورده باقی ماند و در اسناد ثبت شد.
- تا تعیین منشأ اختلاف، اجرای `supabase db push` یا هر Migration replay ممنوع است.

#### بررسی Market State و Outbox

- تست‌های `work/phase-3-market-state-contract`، `work/phase-3-engine-resilience` و `work/market-state-worker-compat` در حوزه Market Loop/Price Feed قدیمی‌ترند؛ شاخه هدف تست‌های بیشتر و مسیرهای مستقل symbol lane، durable replay، recovery و coherent liquidation دارد.
- تست‌های `feature/atomic-liquidation-outbox-recovery` در Outbox/Processor از نسخه فعلی محدودترند؛ شاخه هدف پوشش FIFO، rebase تعارض نسخه حساب، ACK مبهم، بازیابی runtime و Fail-Closed بیشتری دارد.
- در `work/order-http-lifecycle-coverage`، نسخه شاخه هدف `supabase_postgrest_integration_smoke.py` شامل تابع اضافه `register_order_intent` و 33 خط بیشتر است؛ نسخه قدیمی منتقل نشد.
- در `fix/order-intent-replay-idempotency`، تست قدیمی replay با تست‌های دقیق‌تر retry ثبت Intent و هم‌زمانی در شاخه هدف جایگزین شده است.

#### وضعیت تست و اجرای خودکار

- هیچ تستی در این دور اجرا نشده است.
- Workflow اصلی CI فقط روی Push به `main` و `production-readiness`، Pull Request و اجرای دستی فعال است؛ شاخه integration به‌تنهایی trigger آن نیست.
- اجرای Workflowهای زنده Supabase/Backup/Price Feed به‌صورت دستی انجام نشده است.
- هیچ تغییر Schema/Data در Supabase و هیچ Deploy انجام نشده است.


### دور سوم — تعیین تکلیف فایل‌های یکتای شاخه‌ها و قراردادهای متعارض

#### فایل‌های یکتای شاخه‌ها

| فایل/محتوای یکتا | شاخه | تصمیم |
|---|---|---|
| `docs/ORDER_INTENT_IDEMPOTENCY.md` | `fix/order-intent-replay-idempotency` | مفاهیم جدید UUID برای هر اقدام عمدی، عدم Dedup بر اساس symbol/side/size و معنای HTTP 202 به `docs/ORDER_IDEMPOTENCY.md` منتقل شد. تست مستقل `get_request_receipt` با payload/identity binding نیز به `tests/test_sqlite_store.py` منتقل شد. |
| `docs/WORKER_FEED_STATUS_PATCH.md` | `work/market-state-worker-compat` | سند وضعیت Worker قدیمی بود؛ الزام feed-status broadcast، جلوگیری از stale-sweep هنگام upstream disconnect و نیاز به resume مجدد در سند Engine Price Feed ثبت شد. کد خارجی Worker وارد مخزن Engine نشد. |
| `.github/workflows/protocol-debug.yml` | `feat/engine-price-feed-protocol-v1` | Workflow تشخیصی محدود به همان feature branch بود؛ در CI نهایی لازم نیست و منتقل نشد. |
| `docs/CI_RLS_TEST_TRIGGER.md` | `ci/admin-deputy-rls-postgrest-verification` | فایل trigger موقت PR بود؛ Workflow نهایی PostgREST/RLS و اسکریپت‌های پایدار در شاخه هدف موجودند. منتقل نشد. |
| `supabase/snapshots/live_schema.sql` | `automation/supabase-schema-snapshot` | Snapshot قدیمی 28-Migration و شامل schemaهای مدیریت‌شده بود؛ به‌عنوان migration یا کد فعال منتقل نشد. |
| `docs/PROJECT_ROADMAP.md` | چند شاخه قدیمی و `main` | با `PRODUCTION_MASTER_CHECKLIST.md` و Roadmap فعلی جایگزین شده است؛ منتقل نشد. |
| `src/trustmoney_engine/trading/financial.py` و `tests/test_financial_events.py` | شاخه‌های قدیمی Admin/Deputy، Worker Compatibility، Docs و Order HTTP | متعلق به Engine financial-event worker قدیمی است؛ با Cutover مستقیم مالی در Supabase تعارض دارد و عمداً منتقل نشد. |

#### شاخه‌های قدیمی که محتوای کدشان از نسخه هدف عقب‌تر است

- `fix/account-snapshot-reconciliation`، `fix/closed-market-margin-liquidation`، `fix/order-idempotency-replay`، `fix/outbox-account-version-recovery` و `fix/tick-queue-backpressure-engine`: فایل‌های کد/تست ارزشمندشان در شاخه هدف موجود است؛ اختلاف باقی‌مانده عمدتاً اسناد Roadmap تاریخی است.
- `work/phase-3-market-state-contract`، `work/phase-3-engine-resilience` و `work/market-state-worker-compat`: نسخه‌های قدیمی‌تر Market Loop/Price Feed تست‌های کمتری دارند؛ موارد معادل یا قوی‌تر در شاخه هدف موجود است.
- `feature/atomic-liquidation-outbox-recovery`: Outbox/Processor و تست‌های آن از نسخه فعلی محدودترند؛ شاخه هدف مسیر recovery مستقل و تست‌های جدیدتر دارد.
- `work/order-http-lifecycle-coverage`: اسکریپت PostgREST شاخه هدف تابع `register_order_intent` و پوشش بیشتری دارد؛ فایل قدیمی منتقل نشد.
- `work/admin-deputy-read-only`، `work/admin-deputy-access-audit`، `ci/isolated-admin-deputy-rls`: شامل migration timestamp قدیمی، مستندات تاریخی و کد مالی قدیمی‌اند؛ migration محتوای یکسان با نسخه نهایی دارد و فایل قدیمی منتقل نشد.
- `work/docs-final-verification`، `work/docs-sync-current-state` و `work/auth-advisory-status`: نسخه‌های قدیمی‌تر docs و Engine financial worker هستند؛ هیچ کد مالی قدیمی منتقل نشد.
- `work/remove-engine-financial-workflow` و `work/supabase-schema-sync`: مسیر مستقیم مالی و migrationهای موجود در شاخه هدف هستند؛ فایل یکتای مفید باقی‌مانده در آن‌ها وجود ندارد، جز Roadmap تاریخی.
- `ops/production-backup-before-admin-deputy-migration`: نسخه قدیمی Backup فقط برای قبل از migration و با شرط Private repository بود؛ نسخه شاخه هدف برای backup پس از migration، محدود به main، با رمزنگاری/اعتبارسنجی و هش SHA-256 کامل‌تر است. Workflow قدیمی منتقل نشد.
- `ci/isolated-admin-deputy-rls`: Workflow قدیمی CI و کد مالی پیش از Cutover دارد؛ CI نهایی شاخه هدف ماتریس Python، uv lock، API smoke و dependency audit را پوشش می‌دهد.

#### وضعیت Auth advisory

- شاخه `work/auth-advisory-status` یک هشدار قدیمی `auth_leaked_password_protection` را ثبت کرده بود.
- بررسی read-only فعلی Supabase در 2026-12-08 با وضعیت `complete` و بدون هیچ warning/critical finding برگشت.
- هیچ تنظیم Auth تغییر نکرد و هشدار قدیمی به‌عنوان وضعیت فعلی منتقل نشد.

#### قراردادهای نهایی

- `MARKET_STATE_CONTRACT.md` بخش نهایی `New-order gate clarification` را مرجع قرار می‌دهد: هر نوع سفارش جدید در بازار بسته رد می‌شود؛ سفارش پذیرفته‌شده پیش از بسته‌شدن بازار در Intake بدون مصرف attempt معطل می‌ماند؛ Pending موجود margin خود را حفظ می‌کند.
- `ENGINE_PRICE_FEED_PROTOCOL_V1.md` اکنون قرارداد `feed_status` را مستند می‌کند؛ Engine آن را پشتیبانی می‌کند، اما تطبیق زندهٔ Worker خارج از این ممیزی Engine است.
- `ORDER_IDEMPOTENCY.md` جزئیات قرارداد client و عدم Dedup عمدی را نیز پوشش می‌دهد.
- Migration mismatch با نسخه live `20261205121420` در برابر فایل `20261205115000` همچنان باز و مانع هرگونه `db push` است.

**نتیجه این دور:** همه شاخه‌های فهرست اولیه از نظر درخت فایل/مسیرهای یکتا مقایسه شده‌اند؛ فایل‌های یکتای مهم یا منتقل/در مستندات فعلی ادغام شده‌اند، یا با دلیل روشن کنار گذاشته شده‌اند. بازبینی معنایی فایل‌های اجرایی در بخش‌های حساس انجام شده است؛ بازبینی نهایی diff کل شاخه و اجرای یک‌باره تست‌ها هنوز باقی است.


### دور چهارم — بازبینی عمیق پوشه‌های اصلی Engine

پوشه‌های `api`، `integrations`، `marketdata`، `runtime`، `storage` و `trading` به‌صورت ایستا مرور شدند؛ فایل‌های اجرایی و تست‌های متناظر از شاخه هدف خوانده شدند. این مرور جای اجرای تست را نمی‌گیرد.

#### API و Integrations

- API داخلی فقط برای Order Intent است؛ مسیرهای deposit/withdrawal یا مصرف `financial_events` در Engine وجود ندارد.
- درخواست‌ها با Worker token مستقل از Supabase service-role محافظت می‌شوند.
- Idempotency بر اساس request_id و payload/identity binding است؛ شناسهٔ یکسان با payload یا identity متفاوت conflict می‌شود.
- Order Intent قبل از پردازش در Supabase ثبت می‌شود و replay همان receipt را برمی‌گرداند.
- درخواست‌های جدید روی بازار بسته یا نامشخص رد می‌شوند؛ درخواست پذیرفته‌شده قبل از بسته‌شدن که به Intake برسد defer می‌شود.

#### Market Data و Readiness

- MarketState از ابتدا برای هر هفت نماد وضعیت مستقل دارد؛ freshness بر اساس زمان دریافت محلی Engine محاسبه می‌شود.
- Worker sequence/epoch و event identity در SQLite به‌صورت durable نگهداری می‌شوند؛ duplicate دقیق ACK مجدد می‌گیرد و conflict/gap به recovery می‌رود.
- Tick و source cursor در یک transaction ثبت می‌شوند؛ ACK فقط پس از موفقیت persistence صادر می‌شود.
- هر نماد قبل از Tick به resume_state نیاز دارد؛ Engine برای هر نماد highWatermark و streamEpoch همان resume_state را نگه می‌دارد و replay_complete باید دقیقاً هر دو را echo کند. acknowledgedSequence نباید از highWatermark جلوتر باشد؛ در recoveryRequired=false، sequence پایدار SQLite باید دقیقاً برابر highWatermark و epoch محلی نباید از Worker epoch جلوتر باشد. هر mismatch fail-closed است.
- `feed_status` در Engine پشتیبانی می‌شود؛ وضعیت upstream ناسالم همه بازارها را unknown می‌کند. در این دور، resume/replay authorization قبلی در لحظه قطع Feed باطل شد، resume تا healthy شدن Feed متوقف شد و `resume_state`، `replay_complete` و `tick_event` در بازه ناسالم رد می‌شوند. handshake نسخه 1 باید feed status صریح داشته باشد؛ feed_status ناقص/بدون timestamp نیز fail-closed است. با outage یا resume_required، صف ACK حافظه‌ای پاک می‌شود و SQLite source cursor برای reconciliation بعدی حفظ می‌ماند. تست‌های regression برای outage، malformed status، handshake اولیه و replay watermark/epoch اضافه شدند. مستندات Engine الزام Worker برای broadcast transition و توقف stale-sweep هنگام upstream disconnect را ثبت می‌کنند.
- Readiness به وضعیت feed و بازارها وابسته است؛ یک نماد باز و تازه می‌تواند سرویس را آماده نگه دارد، درحالی‌که نمادهای دیگر مستقل recovery می‌شوند؛ اگر همه بازارها صریحاً بسته باشند سرویس در حالت امن آماده است.

#### Trading و Liquidation

- محاسبات با Decimal انجام می‌شوند؛ قیمت ورود Market برای Buy از Ask و Sell از Bid، خروج Buy از Bid و Sell از Ask است.
- Margin بر اساس size × contract_size × price ÷ leverage و Commission بر اساس (size ÷ step_size) × 0.40 محاسبه می‌شود.
- SL قبل از TP ارزیابی می‌شود؛ Limit/Stop triggerها از Bid/Ask صحیح استفاده می‌کنند.
- Market Loop نمادها را در laneهای مستقل پردازش می‌کند و برای تصمیم liquidation از coherent account pass استفاده می‌کند.
- وقتی equity به صفر یا کمتر برسد، اجرای symbol lane برای SL/TP و pending fill متوقف می‌شود تا تصمیم account-wide liquidation انجام شود.
- اگر quote لازم برای هر پوزیشن باز تازه/قابل اتکا نباشد، liquidation fail-closed defer می‌شود؛ stale/unknown quote برای liquidation قابل استفاده نیست.
- Pending-only symbol بدون quote نباید valuation یا پردازش پوزیشن‌های باز نمادهای دیگر را متوقف کند.
- تست‌های موجود برای precision protection، margin، close contract، replay/recovery و account-wide liquidation در شاخه هدف کامل‌تر از شاخه‌های قدیمی‌اند؛ هنوز اجرا نشده‌اند.

#### Runtime و SQLite Durability

- آخرین account snapshot در جدول محلی `account_snapshots` باقی می‌ماند؛ نبودن order فعال باعث حذف snapshot نمی‌شود.
- Active accounts با cadence کوتاه‌تر و idle accounts با cadence بلندتر با Supabase reconcile می‌شوند؛ mismatch هویت account/user یا active orderها fail-closed است.
- `RuntimeManager` فقط runtime cache را evict می‌کند؛ snapshot پایدار SQLite را حذف نمی‌کند.
- Outbox به‌صورت FIFO per account پردازش می‌شود؛ ACK مبهم یا account-version conflict باعث پاک‌کردن زودهنگام state نمی‌شود و مسیر rebase/recovery وجود دارد.
- `acknowledge_outbox` فقط پس از تأیید نهایی Supabase، order عملیاتی terminal را از SQLite حذف می‌کند؛ ردیف outbox با وضعیت delivered و request receiptها باقی می‌مانند. Account snapshot نیز حفظ می‌شود.
- SQLite در WAL mode با synchronous FULL، foreign keys و process lock تک‌نمونه‌ای اجرا می‌شود؛ JSON Decimal بدون تبدیل float round-trip می‌شود.

#### کیفیت ایستا و باقی‌مانده

- در فایل‌های اصلی مرورشده TODO/FIXME یا NotImplemented placeholder پیدا نشد؛ `pass`های دیده‌شده در مسیرهای cancellation/cleanup برای بلعیدن CancelledError هستند.
- این نتیجه static review است، نه اثبات runtime correctness. اجرای کامل pytest، Ruff، mypy و smoke/acceptance فقط در مرحله نهایی انجام می‌شود.
- هنوز مغایرت Migration filename `20261205121420` در live در برابر فایل `20261205115000` در repo باز است؛ تا تعیین provenance هیچ migration replay یا db push مجاز نیست.
- آخرین Supabase security issues scan در 2026-12-08 با وضعیت complete و بدون warning/critical finding بود؛ تنظیم Auth تغییر نکرد.


### وضعیت ادغام و پذیرش CI روی main — 2026-12-08

- اختلاف اولیه: `main` پنج commit جلوتر بود؛ هر پنج commit فقط مستنداتی بودند و تغییر اجرایی جاافتاده‌ای وجود نداشت. نسخه کامل‌تر مستندات شاخه یکپارچه‌سازی حفظ و تاریخچه هر دو شاخه ادغام شد.
- PR #32: ادغام موفق شاخه یکپارچه‌سازی به `main`: https://github.com/heydarlouam/trustmoney_engine_v3/pull/32
- PR #33: اصلاح هفت شکست تست، ادغام موفق به `main`: https://github.com/heydarlouam/trustmoney_engine_v3/pull/33
- آخرین SHA شاخه `main`: `767812e54bf8129db3f6b9d5cd34233cf7059b60`.
- Engine CI روی همین SHA موفق است: 242 تست از 242 تست در هر یک از Python 3.11، 3.12 و 3.13؛ Ruff، Mypy و Dependency Vulnerability Audit نیز موفق شدند.
- API startup smoke در Python 3.11 موفق شد؛ در نسخه‌های 3.12 و 3.13 طبق تنظیم Workflow اجرا نشد.
- Supabase PostgREST smoke موفق شد: bootstrap، order/pending-fill/liquidation sync، idempotency، مسیرهای مالی deposit/withdrawal، Admin review/adjustment/retry و کنترل دسترسی Deputy.
- تمام Auth userها، Wallet و رکوردهای موقت ساخته‌شده برای تست مالی/معاملاتی حذف و پاک‌سازی آن‌ها تأیید شد.
- تست مستقل Admin/Deputy/User RLS روی PostgreSQL/PostgREST ایزوله موفق شد.
- هیچ Migration یا تغییر Schema روی Supabase اجرا نشد. تست‌های زنده فقط داده‌های موقت ساختند و پاک‌سازی آن‌ها را تأیید کردند.
- Gateهای باقی‌مانده: تعیین provenance مغایرت Migration source، پذیرش زنده و سازگاری پروتکل Price Worker، و سایر Gateهای عملیاتی/انتشار در همین چک‌لیست.
- این موفقیت CI به‌معنای تأیید Production یا Deploy نیست؛ وضعیت پروژه همچنان «در حال تکمیل» است.

- `MarketLoop.notify_quote` توضیح duplicate ACK اصلاح شد؛ source duplicate دقیق پس از تأیید cursor پایدار، قابل ACK مجدد است. در `scripts/price_feed_smoke.py` نیز callback برای duplicate دقیق durable به‌درستی `True` برمی‌گرداند تا smoke harness با قرارداد production یکسان باشد.


#### مرز سازگاری Price Worker — بررسی فقط‌خواندنی

- Price Worker شاخه `main` در handshake پیام `connected`، فیلد `protocolVersion: 1` را نمی‌فرستد؛ بنابراین Engine V1 عمداً آن را نمی‌پذیرد.
- شاخه Draft با نام `feat/durable-tick-delivery-protocol` در مخزن Price Worker، handshake نسخه 1، feed status صریح، timestamped `feed_status` و فیلدهای resume/tick/replay موردنیاز Engine را دارد و با قرارداد فعلی سازگار است.
- آن PR هنوز Draft و Merge/Deploy نشده است. در این دور هیچ تغییری در مخزن Price Worker انجام نشد؛ این فقط یک وابستگی بیرونی برای پذیرش نهایی Engine است.
