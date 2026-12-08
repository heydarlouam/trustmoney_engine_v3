<div dir="rtl" align="right">

# نقشه راه اجرایی TrustMoney تا Production

> **سند تاریخی/تخصصی — مرجع وضعیت جاری نیست.** وضعیت، اولویت‌ها، شاخه فعال و تست نهایی فقط در [`PRODUCTION_MASTER_CHECKLIST.md`](PRODUCTION_MASTER_CHECKLIST.md) ثبت می‌شود. این رودمپ برای نگهداری جزئیات و تصمیم‌های زمان نگارش حفظ شده است. سیاست فعلی پروژه: تست‌ها فقط در مرحله نهایی اجرا می‌شوند.

**تاریخ بازبینی:** 2026-12-07  
**مخزن Engine:** `heydarlouam/trustmoney_engine_v3`  
**برنچ مبنای تاریخی این سند:** `production-readiness`  
**برنچ یکپارچه‌سازی جاری:** `integration/engine-refactor`  
**مخازن وابسته:** `trustmoney-price-feed` و `trustmoney-order-worker`

> این سند برای اجرای مرحله‌به‌مرحله پروژه طراحی شده است. کارها به بسته‌های کوچک تقسیم شده‌اند تا هر بار فقط یک بسته ۳ تا ۴ کاری انجام شود، تست همان بسته اجرا شود، مستندات به‌روز شوند و بعد از ارائه گزارش و تأیید، سراغ بسته بعدی برویم.

> **محدودیت‌های ثابت:** برنچ `main` تغییر نکند. هیچ Deploy به Production، تغییر Secret، تغییر Schema/Data در Supabase، Merge PR یا اقدام زنده در Cloudflare بدون تأیید صریح انجام نشود. پروژه Supabase با نام `tmtrustmoney_db` استفاده نشود. فعلاً فقط یک Engine قابل اتکا می‌سازیم؛ Multi-Engine و مقیاس‌پذیری افقی خارج از محدوده نسخه اول است.

## راهنمای تیک‌ها و روش اجرا

- [x] فقط وقتی یک کار انجام شده و شواهد آن موجود است.
- [ ] هنوز انجام نشده یا شواهد/تست/تأیید کافی ندارد.
- [ ] **تیک بسته** فقط پس از تکمیل تمام کارهای آن بسته، اجرای تست پذیرش، ثبت نتیجه و به‌روزرسانی مستندات زده می‌شود.
- اگر تست بسته شکست خورد، همان بسته باز می‌ماند؛ به بسته بعدی نمی‌رویم.
- تست‌های Unit، Mock Integration، Live Integration و End-to-End از هم تفکیک می‌شوند. سبز بودن Unit Test به‌تنهایی اثبات پذیرش واقعی نیست.
- هر بسته باید خروجی قابل بررسی داشته باشد: Commit یا PR در صورت تغییر کد، دستور تست، نتیجه Passed/Failed/Skipped، شواهد، مستندات و موارد باز.
- ترتیب بسته‌ها وابستگی دارد؛ بسته بعدی فقط وقتی شروع می‌شود که معیار پذیرش بسته قبلی برآورده شده باشد.

## تصویر کلی وضعیت

| بخش | وضعیت |
|---|---|
| برنچ فعال Engine | `production-readiness` |
| PRهای Engine #24، #25، #26، #28 و #29 | [x] در برنچ فعال ادغام شده‌اند |
| CI جداگانه Head این PRها | [x] موفق گزارش شده |
| CI یکپارچه روی HEAD فعلی برنچ | وضعیت هر SHA فقط از [GitHub Actions](https://github.com/heydarlouam/trustmoney_engine_v3/actions/workflows/ci.yml?query=branch%3Aproduction-readiness) خوانده شود؛ نتیجه تاریخی در این جدول ثابت نمی‌ماند |
| Engine ↔ Price Worker protocol v1 | [ ] پذیرش زنده باقی مانده |
| Order Worker | [ ] پیکربندی و پذیرش زنده باقی مانده |
| Flutter integration | [ ] کد Flutter هنوز در این بررسی ممیزی نشده |
| SQLite/Outbox/Recovery | [ ] پذیرش نهایی روی برنچ یکپارچه باقی مانده |
| Supabase contract / Migration reproducibility | [ ] ممیزی و مستندسازی نهایی باقی مانده |
| Runtime / Backup / Monitoring / Security | [ ] باقی مانده |
| End-to-End / Release Candidate | [ ] باقی مانده |
| Production deployment | [ ] انجام نشده و مجوزی صادر نشده |

## معماری و قواعدی که نباید در بسته‌ها تغییر ناخواسته کنند

- Supabase مرجع هویت، پروفایل، حساب، Instrument، عملیات مالی و تاریخچه مالی است.
- Python Engine مالک محاسبات معاملاتی، اجرای سفارش، چرخه سفارش، مارجین، PnL و Liquidation است.
- قیمت از مسیر BiQuote → Cloudflare Price Worker/Durable Object → Engine می‌آید؛ قیمت زنده در Supabase ذخیره نمی‌شود.
- Cloudflare Order Worker فقط Gateway سفارش‌های معاملاتی است؛ واریز/برداشت و عملیات مالی از مسیر Supabase انجام می‌شوند.
- Engine نباید صف `financial_events` را Poll کند؛ این جدول دفتر ثبت/Audit/نتیجه عملیات مالی است.
- SQLite باید Snapshot آخرین وضعیت حساب، سفارش‌های فعال، Tick Journal، درخواست‌ها، Idempotency و Outbox لازم را پایدار نگه دارد.
- پس از بسته‌شدن سفارش، ابتدا Sync نهایی Supabase تأیید شود؛ سپس رکورد عملیاتی سفارش از SQLite پاک شود و Metadata لازم برای Audit/Dedupe باقی بماند.
- اهرم از Snapshot حساب خوانده می‌شود؛ مقدار فعلی مصوب ۳۰۰ است. محاسبات مالی Decimal-only هستند.
- `equity = balance + floating_pnl`
- `free_margin = equity - used_margin - pending_margin`
- `margin_level = equity / used_margin * 100` و اگر Used Margin صفر باشد NULL.
- Market Buy با Ask و Market Sell با Bid اجرا می‌شود؛ Close Buy با Bid و Close Sell با Ask.
- Buy PnL: `(exit-entry) * size * contract_size`؛ Sell PnL: `(entry-exit) * size * contract_size`.
- Margin: `(size * contract_size * price) / leverage`؛ Commission: `(size / step_size) * 0.40`.
- Pending triggers: Buy Limit با Ask<=قیمت؛ Sell Limit با Bid>=قیمت؛ Buy Stop با Ask>=قیمت؛ Sell Stop با Bid<=قیمت. در برخورد هم‌زمان SL/TP، ابتدا SL.
- بازار بسته: سفارش جدید رد؛ پوزیشن باز Freeze و Used Margin حفظ؛ Pending و Pending Margin حفظ؛ Cancel/Close/Modify عادی متوقف؛ درخواست پذیرفته‌شده‌ای که بازار هنگام پردازش آن بسته است Deferred می‌شود و Attempt مصرف نمی‌کند.
- نماد stale/unknown/disconnected نباید معامله شود. نماد آسیب‌دیده از Backpressure/Recovery متوقف می‌شود و نمادهای سالم ادامه می‌دهند.
- Liquidation حساب باید اتمیک باشد؛ برای نماد باز Quote زنده و منسجم لازم است. قیمت تخمینی یا Liquidation ناقص ممنوع است.
- Tick تحویل حداقل یک‌بار دارد و پردازش باید idempotent باشد. ACK فقط بعد از Commit پایدار SQLite صادر می‌شود. آخرین Quote یا reconnect به‌تنهایی Recovery را پاک نمی‌کند.

---

# برنامه اجرایی بسته‌بندی‌شده

## گروه A — تثبیت وضعیت و کیفیت پایه Engine

### بسته A1 — ثبت Baseline برنچ
- [x] برنچ توسعه Engine به `production-readiness` تثبیت شده است.
- [x] PRهای #24، #25، #26، #28 و #29 در همین برنچ ادغام شده‌اند.
- [x] SHA فعلی HEAD و وضعیت شاخه‌های GitHub در گزارش Baseline ثبت شد.
- [ ] وضعیت working tree محلی و شاخه checkoutشده با اجرای `git status` در محیط محلی تأیید شود؛ دسترسی GitHub این وضعیت محلی را نشان نمی‌دهد.
- [x] وضعیت `main`، اختلاف آن با برنچ فعال و PRهای باز #23 و #30 از GitHub دوباره خوانده شد.

**تست/پذیرش بسته:** ثبت SHA و وضعیت PRها؛ اطمینان از اینکه هیچ تغییری روی `main` انجام نشده است.  
**خروجی:** گزارش Baseline با لینک Commitها و وضعیت PRها.

### بسته A2 — CI یکپارچه

**نتیجه نهایی A2 — 2026-12-07:** اصلاح Trigger در Commit `2ac214628255952569bc63bd340ba61961e61306` ثبت شد. اجرای CI روی آخرین HEAD یعنی `44401bdf62b4c3409c063bfeed09aba3a833bbae` با Run [47758643621](https://github.com/heydarlouam/trustmoney_engine_v3/actions/runs/47758643621) با نتیجه `success` پایان یافت. مراحل نصب وابستگی‌ها، `pytest`، `ruff check .` و `mypy src` همگی موفق بودند. بنابراین Gate اجباری Engine CI برای A2 پاس شده است.

- [x] CI کامل روی HEAD نهایی `production-readiness` اجرا شد.
- [x] نتیجه pytest، Ruff و Mypy جداگانه بررسی و موفق ثبت شد.
- [x] Workflowهای وابسته به Supabase/Worker و Secretها شناسایی شدند؛ اجرای زنده آن‌ها جزو این Gate نبوده و Pass فرض نشده است.
- [x] Workflow اصلی فقط برای اضافه‌شدن Push روی `production-readiness` اصلاح شد؛ `pull_request` و `workflow_dispatch` حفظ شدند.

**تست/پذیرش بسته:** CI اجباری روی SHA دقیق HEAD موفق؛ مراحل اجباری Skip نشده‌اند. Workflowهای Live Integration جداگانه در بسته‌های اتصال مربوطه بررسی خواهند شد.  
**خروجی:** [Run موفق 47758643621](https://github.com/heydarlouam/trustmoney_engine_v3/actions/runs/47758643621)، SHA `44401bdf62b4c3409c063bfeed09aba3a833bbae`، نتیجه Passed برای نصب، pytest، Ruff و Mypy.

### بسته A3 — نصب تمیز و تکرارپذیری توسعه

<badge>بسته تکمیل شد</badge>

**وضعیت نهایی: بسته A3 تکمیل و بسته شد — CI نهایی روی HEAD مستندشده سبز است.**

سیاست نسخه Python: نسخه‌های 3.11، 3.12 و 3.13 به‌عنوان بازه رسمی پشتیبانی حفظ شده‌اند و Matrix آن‌ها در CI اضافه شده است.

روش مدیریت وابستگی: `uv` تثبیت شده و `uv.lock` واقعی با اجرای ابزار در GitHub Actions تولید و Commit شده است. نسخه Resolver روی `0.13.13` ثابت شده تا تولید و مصرف Lockfile با یک نسخه ابزار انجام شود.

مراحل و وضعیت:
- [x] نصب وابستگی‌ها از محیط CI تمیز با Python 3.11، 3.12 و 3.13 با Lock نهایی و نسخه‌های اصلاح‌شده تست و تأیید شد (Run `47760140007`).
- [x] `uv.lock` واقعی تولید و Commit شد؛ نسخه‌های وابستگی و دستورهای اجرای تست بررسی شدند.
- [x] CI به Matrix سه‌نسخه‌ای Python ارتقا یافت؛ نصب قفل‌شده، pytest، Ruff و Mypy در هر سه نسخه در Run `47763993973` موفق شدند.
- [x] اسکن آسیب‌پذیری وابستگی‌ها به CI اضافه شد. یافته واقعی `PYSEC-2026-1845` در `pytest 8.4.2` شناسایی و با ارتقای `pytest 9.2.0` و `pytest-asyncio 1.5.0` اصلاح شد؛ اسکن نهایی در Run `47760140007` با پیام `No known vulnerabilities found` موفق شد.
- [x] هشدارهای Deprecation و خروجی اسکن نهایی بررسی و اولویت‌بندی شدند؛ دو هشدار غیرمسدودکننده upstream مربوط به scope پیش‌فرض pytest-asyncio و TestClient/httpx ثبت شدند و برای ارتقای سازگاری آینده نگه داشته شدند؛ هشدارها پنهان یا Suppress نشده‌اند.
- [x] راهنمای `docs/DEVELOPMENT.md` با دستورهای نصب، تنظیم محیط، اجرای Engine، تست و اسکن وابستگی ایجاد و از README لینک شد.
- [x] تست Smoke برای اجرای محلی API به CI اضافه شد و در Python 3.11 در Run `47760140007` موفق شد.

**تست/پذیرش بسته:** Run `47763993973` روی SHA نهایی `9a71bc77bb50e8fdcda18260d31c0d6657a2d6f5`: هر سه Matrix موفق؛ ۲۰۹ تست در Python 3.11 موفق؛ Ruff و Mypy در هر سه نسخه موفق؛ API Smoke در 3.11 موفق؛ اسکن امنیتی `No known vulnerabilities found`. دو هشدار غیرمسدودکننده upstream بررسی و ثبت شدند. CI نهایی پس از Commit مستندات نیز با موفقیت سبز شد؛ هر چهار Job موفق هستند.

**خروجی و گزارش:** [گزارش پیشرفت A3](docs/A3_INSTALL_AUDIT_REPORT.md)، `uv.lock`، CI چندنسخه‌ای، اسکن وابستگی و راهنمای `docs/DEVELOPMENT.md`.

**نتیجه پذیرش:** CI نهایی روی HEAD مستندشده `9a71bc77bb50e8fdcda18260d31c0d6657a2d6f5` با Run `47763993973` سبز شد؛ سه Job کیفیت Python 3.11/3.12/3.13 و اسکن امنیتی همگی Passed هستند. Smoke Test در Python 3.11 Passed و در 3.12/3.13 طبق طراحی Skip شده است. بسته A3 بسته شد.

### بسته A4 — بازبینی مستندات Engine

<badge color="warning">اصلاحات مستندات انجام شد؛ Gate نهایی CI الزامی است</badge>

**وضعیت:** بازبینی سراسری اسناد اصلی انجام شد و تناقض‌های معماری/وضعیت اصلاح شدند. A4 تا اجرای موفق CI روی آخرین HEAD مستندات باز می‌ماند.

- [x] مستندات اصلی با کد و وضعیت شاخه `production-readiness` تطبیق داده شدند.
- [x] قرارداد مالی اصلاح شد: عملیات مالی در RPCهای Supabase به‌صورت synchronous انجام می‌شود؛ `financial_events` دفتر Audit/Idempotency/Result است و Engine آن را Poll یا Lease نمی‌کند.
- [x] RPCهای جاری ثبت و رد Order Intent در قرارداد Engine مستند شدند.
- [x] `FINAL_ENGINE_AUDIT_PLAN.md` به‌عنوان Audit تاریخی و منسوخ علامت‌گذاری شد؛ رودمپ ریشه مرجع جاری Release است.
- [x] تست قطع‌و‌وصل محلی Worker/Engine از تست Mixed-market روی Worker مستقر تفکیک شد؛ شواهد هر دو Run در قرارداد Market State ثبت شد.
- [x] README از ادعاهای قدیمی درباره PR #29 و شمارنده‌های تاریخی جدا شد.
- [x] Applied State تاریخچه Snapshot قدیمی را حفظ کرد و موجودی ثبت‌شده بعدی را با برچسب «عدم انجام ممیزی زنده جدید» اضافه کرد.
- [x] مرز Tick Queue دقیق نگه داشته شد: Journal محلی Engine تکمیل است؛ Worker source sequence/event ID/epoch، retention، ACK، Replay/high-watermark و retention-gap recovery همچنان بازند.
- [x] PR #23 فقط به‌عنوان منبع بررسی شد؛ Merge نشد و هیچ تغییری از آن کورکورانه وارد نشد.
- [x] هیچ تغییر کد، Migration، داده/Schema Supabase، Worker، Secret، Deploy یا Merge انجام نشد.

**شواهد Market State:**
- تست محلی قطع‌و‌وصل: Run [47675679509](https://github.com/heydarlouam/trustmoney_engine_v3/actions/runs/47675679509) موفق؛ Log شامل `ENGINE_FEED_DISCONNECT_INVALIDATION_PASS` و `ENGINE_FEED_RECONNECT_PASS` است.
- تست زنده Mixed-market: Run [47675679527](https://github.com/heydarlouam/trustmoney_engine_v3/actions/runs/47675679527) موفق؛ اما Disconnect injection در همان Run به‌علت نبودن `PRICE_WORKER_TEST_TOKEN` Skip شد. بنابراین قطع‌و‌وصل کنترل‌شده روی Worker مستقر هنوز Gate باز است.

**تست/پذیرش بسته:** آخرین Push این مستندات باید Workflow اصلی Engine CI را روی همان SHA اجرا کند. فقط وقتی هر سه Job کیفیت Python 3.11/3.12/3.13 و Job اسکن وابستگی‌ها همگی `success` شوند بسته بسته می‌شود؛ وضعیت `queued`، `cancelled`، `skipped` یا `failure` پذیرش نیست. SHA و Run دقیق باید از GitHub Actions روی HEAD نهایی خوانده شوند.

**خروجی و گزارش:** [گزارش ممیزی مستندات A4](docs/A4_DOCUMENTATION_AUDIT_REPORT.md). فایل‌های اصلاح‌شده در این Pass: README، SUPABASE_CONTRACT، SUPABASE_APPLIED_STATE، FINAL_ENGINE_AUDIT_PLAN، MARKET_STATE_CONTRACT و A4_DOCUMENTATION_AUDIT_REPORT. `IMPLEMENTATION_STATUS.md` و `TICK_QUEUE_BACKPRESSURE.md` بررسی شدند و در این Pass به اصلاح نیاز نداشتند.

**محدودیت ثبت‌شده:** موجودی ۳۳ Migration ثبت‌شده، ۱۷ منبع SQL ردیابی‌شده و ۱۶ منبع تاریخی مفقود، آخرین موجودی ثبت‌شده در رودمپ است؛ این Pass ممیزی زنده تازه Supabase انجام نداده است.

## گروه B — صحت محاسبات و Instrumentها

### بسته B1 — تطبیق قرارداد هفت نماد
- [ ] تعریف XAUUSD، XAGUSD، BTCUSD، ETHUSD، UKOIL، USOIL و US30 از Engine استخراج شود.
- [ ] contract_size، precision، min_size، max_size و step_size هر نماد در جدول تطبیق ثبت شود.
- [ ] مقادیر Engine با قرارداد مرجع تأییدشده Supabase به‌صورت فقط‌خواندنی مقایسه شوند.
- [ ] اختلاف احتمالی بدون تغییر Supabase گزارش شود تا تصمیم جداگانه گرفته شود.

**تست/پذیرش بسته:** جدول هفت نماد کامل و اختلاف‌ها تعیین تکلیف شده باشند.  
**خروجی:** ماتریس Instrument Contract.

### بسته B2 — اعتبارسنجی حجم و قیمت
- [ ] حجم کمتر از حداقل، بیشتر از حداکثر و خارج از step رد شود.
- [ ] precision قیمت و حجم برای هر Instrument آزمایش شود.
- [ ] مقادیر صفر، منفی، بسیار بزرگ، Decimal نامعتبر، NaN و Infinity رد شوند.
- [ ] مرزهای گردکردن و تبدیل ورودی/خروجی عددی آزمایش شوند.

**تست/پذیرش بسته:** تست مرزی همه هفت نماد سبز و هیچ ورودی نامعتبر قابل اجرا نباشد.  
**خروجی:** تست‌های پارامتری Instrument و گزارش مرزی.

### بسته B3 — تطبیق فرمول‌های حساب
- [ ] Equity، Free Margin و Margin Level با محاسبه مستقل تطبیق داده شوند.
- [ ] PnL خرید و فروش و قیمت Bid/Ask اجرا/بستن تست شوند.
- [ ] Margin بر اساس Leverage واقعی Snapshot و Commission طبق فرمول مصوب تست شوند.
- [ ] حالت Used Margin صفر، Equity منفی و مقادیر مرزی بررسی شوند.

**تست/پذیرش بسته:** خروجی Engine با محاسبه مستقل برای مجموعه سناریوهای ثابت برابر باشد.  
**خروجی:** جدول محاسبات مرجع و تست Regression.

## گروه C — چرخه سفارش و جلوگیری از اجرای تکراری

### بسته C1 — چرخه Market و Pending
- [ ] مسیر Market Buy/Sell از پذیرش تا وضعیت نهایی تست شود.
- [ ] هر چهار نوع Pending و شرط دقیق Bid/Ask تست شوند.
- [ ] رد Pending به علت Margin ناکافی بدون Margin رزروشده باقی‌مانده بررسی شود.
- [ ] انتقال وضعیت‌های pending/open/closed/cancelled/rejected فقط از مسیر مجاز تست شود.

**تست/پذیرش بسته:** ماتریس چرخه سفارش برای همه انواع سفارش سبز باشد.  
**خروجی:** گزارش Order Lifecycle.

### بسته C2 — SL/TP و عملیات دستی
- [ ] اولویت SL قبل از TP در برخورد هم‌زمان تست شود.
- [ ] Modify برای SL/TP و رد مقادیر نامعتبر تست شود.
- [ ] Cancel و Close دستی و نتیجه نهایی هرکدام تست شوند.
- [ ] Commission، PnL و Snapshot حساب پس از Close تطبیق داده شوند.

**تست/پذیرش بسته:** هیچ عملیات دستی یا SL/TP باعث وضعیت یا محاسبه ناسازگار نشود.  
**خروجی:** گزارش تست SL/TP و Manual Operations.

### بسته C3 — Idempotency و Replay درخواست
- [x] PR #26 شامل پیاده‌سازی Replay و Idempotency درخواست سفارش در برنچ فعال ادغام شده است.
- [ ] Retry با request_id و Payload یکسان همان نتیجه قبلی را برگرداند.
- [ ] request_id یکسان با Payload متفاوت رد شود و درخواست‌های مستقل Duplicate تلقی نشوند.
- [ ] درخواست‌های هم‌زمان با شناسه یکسان و Crash/Timeout در نقاط حساس تست شوند.

**تست/پذیرش بسته:** یک درخواست در هیچ Race/Retry بیش از یک اثر معاملاتی ایجاد نکند.  
**خروجی:** تست‌های هم‌زمانی، Replay و Crash.

### بسته C4 — رقابت و پاک‌سازی سفارش
- [ ] Race بین Pending Fill و Cancel/Close/Modify/SL/TP تست شود.
- [ ] نتیجه نامعلوم پس از Timeout با Retry امن همان درخواست مدیریت شود.
- [ ] Sync نهایی سفارش به Supabase پیش از حذف رکورد عملیاتی SQLite اثبات شود.
- [ ] پس از پاک‌سازی، Audit/Tombstone/Idempotency Metadata لازم باقی بماند.

**تست/پذیرش بسته:** هیچ سفارش نهایی قبل از Sync حذف نشود و هیچ Retry باعث اجرای دوباره نشود.  
**خروجی:** گزارش Race و چرخه عمر داده سفارش.

## گروه D — بازار، Tick و Liquidation

### بسته D1 — رفتار بازار باز و بسته
- [ ] سفارش جدید روی نماد بسته رد شود.
- [ ] پوزیشن باز Freeze و Used Margin حفظ شود؛ Pending و Pending Margin باقی بمانند.
- [ ] Cancel/Close/Modify عادی در بازار بسته متوقف شوند.
- [ ] درخواست پذیرفته‌شده هنگام بسته بودن بازار Deferred شود و Attempt مصرف نکند.

**تست/پذیرش بسته:** سناریوهای بازار باز/بسته و بازگشایی بدون اجرای ناخواسته سبز باشند.  
**خروجی:** ماتریس پذیرش Market State.

### بسته D2 — وضعیت نامعتبر بازار و بازگشایی
- [ ] UNKNOWN، stale و disconnected در مسیر سفارش Fail Closed شوند.
- [ ] آخرین Quote نماد بسته فقط در ارزش‌گذاری مجاز و با provenance استفاده شود.
- [ ] اولین Tick پس از بازگشایی به ترتیب صحیح پردازش شود.
- [ ] درخواست‌های Deferred پس از بازگشایی طبق ترتیب و قواعد عادی اجرا شوند.

**تست/پذیرش بسته:** هیچ معامله‌ای با وضعیت نامعتبر انجام نشود و بازگشایی موجب پرش یا اجرای تکراری نشود.  
**خروجی:** تست‌های State Transition و Reopen.

### بسته D3 — Liquidation اتمیک
- [ ] Liquidation حساب چندنمادی با Quote معتبر و بازارهای ترکیبی تست شود.
- [ ] نبود Quote معتبر برای نماد باز، کل عملیات را امن متوقف کند.
- [ ] خطای میانه عملیات و اجرای هم‌زمان، عدم ایجاد Liquidation نیمه‌کاره را اثبات کند.
- [ ] Restart در وضعیت `liquidating` و بازیابی idempotent تست شود.

**تست/پذیرش بسته:** Liquidation یا کامل و قابل Audit باشد یا بدون اثر نیمه‌کاره متوقف شود.  
**خروجی:** گزارش Atomic Liquidation و Recovery.

### بسته D4 — Tick Journal و Backpressure محلی
- [x] PR #29 شامل Tick Journal پایدار به تفکیک نماد و Backpressure در برنچ فعال ادغام شده است.
- [ ] تست یکپارچه Journal، ترتیب، Duplicate و بازیابی پس از Restart روی HEAD نهایی اجرا شود.
- [ ] Backlog یک نماد فقط همان نماد را متوقف کند و نمادهای سالم ادامه دهند.
- [ ] Queue depth/age/lag و وضعیت Recovery به تفکیک نماد قابل مشاهده و تست باشند.

**تست/پذیرش بسته:** Tick تکراری اثر تکراری نداشته باشد؛ خرابی یک Lane نمادهای سالم را متوقف نکند.  
**خروجی:** تست Journal و گزارش Backpressure.

### بسته D5 — Freeze و Recovery ایمن Tick
- [ ] هنگام Backpressure، سفارش جدید، Pending Trigger، SL/TP و تغییرات عادی نماد آسیب‌دیده متوقف شوند.
- [ ] تصمیم Liquidation فقط از Quote Cut منسجم گرفته شود.
- [ ] reconnect یا آخرین Quote به‌تنهایی Recovery را پاک نکند.
- [ ] Restart در حین Backlog/Recovery و رشد کنترل‌شده Queue/SQLite تست شود.

**تست/پذیرش بسته:** هیچ نماد بدون اثبات پیوستگی از Recovery خارج نشود.  
**خروجی:** سناریوهای Recovery و سیاست Freeze.

## گروه E — اتصال Price Worker و Engine

### بسته E1 — تطبیق قرارداد پروتکل
- [x] PR #4 در مخزن Price Worker، پیاده‌سازی اولیه Journal، Event ID، Sequence، Epoch، ACK و Replay را دارد.
- [ ] SHA و وضعیت جاری PR #30 و PR #4 دوباره بررسی شوند.
- [ ] Handshake، identity، provider، protocol version، resume state و پیام‌های Replay/Recovery دقیقاً تطبیق داده شوند.
- [ ] مستندات پروتکل و نمونه پیام‌های معتبر/نامعتبر نهایی شوند.

**تست/پذیرش بسته:** قرارداد Engine و Worker برای تمام پیام‌ها یکسان و بدون ابهام باشد.  
**خروجی:** ماتریس پیام‌ها و قرارداد v1.

### بسته E2 — پیاده‌سازی و تست سمت Engine
- [ ] Bearer Token و Service/Provider/Protocol identity اعتبارسنجی شوند.
- [ ] Cursor هر نماد شامل Epoch و Sequence از SQLite بازیابی شود.
- [ ] Event ID، Epoch، Sequence و Payload در یک تراکنش پایدار ثبت شوند.
- [ ] Duplicate، Event ID متناقض، Sequence gap و Epoch change تست شوند.

**تست/پذیرش بسته:** فقط Tick معتبر و پیوسته وارد Market State شود و ثبت پایدار قبل از ACK باشد.  
**خروجی:** تست پروتکل سمت Engine و مستندات تغییرات.

### بسته E3 — ACK، Replay و تحویل بدون شکاف
- [ ] ACK فقط پس از Commit موفق SQLite صادر شود.
- [ ] از دست رفتن ACK و ارسال دوباره Event تست شود.
- [ ] Replay تا high watermark و handoff به live بدون شکاف/تغییر ترتیب تست شود.
- [ ] cursor rollback/ahead، retention gap و پیام resume_required به Recovery ایمن منجر شوند.

**تست/پذیرش بسته:** Tick تأییدنشده از دست نرود و تحویل مجدد اثر تکراری ایجاد نکند.  
**خروجی:** گزارش ACK/Replay و تست‌های fault injection.

### بسته E4 — پذیرش واقعی Cloudflare Durable Object
- [ ] Restart واقعی Durable Object و حفظ Journal آزمایش شود.
- [ ] storage failure، ACK loss، disconnect و replay/live race آزمایش شوند.
- [ ] خطای upstream مشترک BiQuote از خطای یک نماد تفکیک شود؛ خرابی upstream مشترک همه Laneهای متأثر را Recovery Required کند.
- [ ] شواهد Health، Cursor، Epoch، Sequence، ACK و Recovery ذخیره شوند.

**تست/پذیرش بسته:** رفتار واقعی Durable Object با قرارداد تست‌شده مطابقت داشته باشد.  
**خروجی:** گزارش پذیرش زنده Worker؛ اجرای آن نیازمند تأیید صریح برای دسترسی/اقدام زنده است.

### بسته E5 — Soak تست Feed
- [ ] هر هفت نماد در بازار باز حداقل ۳۰ دقیقه Fresh و READY بمانند.
- [ ] Tick rate، lag، replay، ACK و reconnect ثبت شوند.
- [ ] هیچ gap یا Recovery Required حل‌نشده باقی نماند.
- [ ] روش recovery-clear دستی، Auditشده و دارای کنترل اپراتور مستند شود.

**تست/پذیرش بسته:** ۳۰ دقیقه پایداری پیوسته برای هفت نماد با شواهد کافی.  
**خروجی:** گزارش Soak و تصمیم نهایی درباره PR #30؛ Merge فقط با تأیید مالک.

## گروه F — SQLite، Outbox و تطبیق Supabase

### بسته F1 — دوام SQLite در Runtime
- [ ] WAL، synchronous، busy timeout و checkpoint روی Filesystem هدف بررسی شوند.
- [ ] تک‌پردازه بودن Engine روی دیتابیس تضمین و تست شود.
- [ ] Snapshot آخرین حساب حتی بدون سفارش فعال حفظ شود.
- [ ] Restart، SIGTERM، Crash و بازیابی فایل/Journal آزمایش شوند.

**تست/پذیرش بسته:** بعد از Restart هیچ Snapshot حساب یا وضعیت عملیاتی لازم از بین نرود.  
**خروجی:** گزارش Durability و تست Crash Recovery.

### بسته F2 — Outbox و Account Version
- [x] PR #24 بازیابی تعارض Account Version در Outbox را به برنچ فعال اضافه کرده است.
- [x] PR #25 تطبیق Snapshot حساب را به برنچ فعال اضافه کرده است.
- [ ] تست یکپارچه تعارض نسخه، Remote Commit با پاسخ گم‌شده و Retry روی HEAD فعلی اجرا شود.
- [ ] Balance/Version جدید با حفظ Floating PnL و Marginهای محلی Reconcile شود.

**تست/پذیرش بسته:** Outbox پس از تعارض یا Timeout بدون گم‌شدن/تکرار عملیات به وضعیت سازگار برسد.  
**خروجی:** گزارش Account Reconciliation.

### بسته F3 — خطاهای ذخیره‌سازی و ظرفیت محلی
- [ ] پرشدن دیسک، Permission Error، Read-only و خطای SQLite آزمایش شوند.
- [ ] Corruption و WAL recovery در محیط آزمایشی بررسی شوند.
- [ ] رشد فایل DB/WAL، Tick Journal و Outbox اندازه‌گیری و حد هشدار تعریف شود.
- [ ] Backup سازگار با WAL و Restore در محیط جداگانه آزمایش شود.

**تست/پذیرش بسته:** خطای ذخیره‌سازی Fail Closed باشد و Restore داده پایدار را بازیابی کند.  
**خروجی:** گزارش Storage Failure و Restore.

### بسته F4 — ممیزی قرارداد Supabase فقط‌خواندنی
- [ ] Schema، RPC، Trigger، RLS و Grants از روی منبع تأییدشده بررسی شوند.
- [ ] مرز مالکیت مالی Supabase و معاملاتی Engine با کد و مستندات تطبیق داده شود.
- [ ] PR #23 و مستندات آن با رفتار PRهای ادغام‌شده تطبیق داده شوند.
- [ ] اختلاف‌های Schema/Contract بدون هیچ تغییر زنده ثبت و برای تصمیم ارائه شوند.

**تست/پذیرش بسته:** قرارداد واقعی و مستندشده هم‌خوان باشد یا اختلاف‌ها با مالکیت و ریسک مشخص ثبت شده باشند.  
**خروجی:** گزارش Read-only Supabase Contract Audit.

### بسته F5 — Migration و بازتولیدپذیری Schema
- [ ] وضعیت ثبت‌شده ۳۳ Migration، ۱۷ منبع SQL ردیابی‌شده و ۱۶ منبع تاریخی مفقود دوباره بررسی شود.
- [ ] منابع تاریخی فقط از منبع معتبر بازیابی شوند؛ SQL حدسی به‌عنوان Migration اصلی ساخته نشود.
- [ ] در صورت عدم بازیابی، طرح Baseline مرجع با برچسب روشن پیشنهاد شود.
- [ ] Rebuild تمیز فقط در محیط ایزوله و بدون دست‌زدن به Production اثبات شود.

**تست/پذیرش بسته:** مسیر بازتولید Schema مستند و قابل تکرار باشد؛ داده زنده Reset یا دست‌کاری نشود.  
**خروجی:** گزارش Migration Inventory و تصمیم Baseline.

## گروه G — Order Worker و Flutter

### بسته G1 — ممیزی نهایی Order Worker
- [ ] وضعیت PRها، Branch و CI مخزن `trustmoney-order-worker` دوباره بررسی شود.
- [ ] مسیرهای مجاز فقط place/modify/cancel/close order باشند.
- [ ] JWT ES256/JWKS، issuer، audience، expiry و استخراج هویت بازبینی شوند.
- [ ] CORS، Body limit، Redirect، HTTPS، Fail Closed و مدیریت خطا بازبینی شوند.

**تست/پذیرش بسته:** مسیر ناخواسته یا دسترسی غیرمجاز وجود نداشته باشد و CI جاری سبز باشد.  
**خروجی:** گزارش ممیزی Order Worker.

### بسته G2 — Rate Limit و Origin Security
- [ ] Rate Limiter مبتنی بر Durable Object به تفکیک کاربر بررسی شود.
- [ ] سناریوی ۲۰ درخواست مجاز در ۱۰ ثانیه و درخواست بعدی 429 آزمایش شود.
- [ ] Reset پنجره و جداسازی دو کاربر تست شود.
- [ ] Origin Engine با Access/mTLS یا روش معادل خصوصی شود؛ Worker Token به‌تنهایی کافی فرض نشود.

**تست/پذیرش بسته:** محدودیت زنده و جداسازی Origin اثبات شود.  
**خروجی:** گزارش Rate Limit و Origin Isolation.

### بسته G3 — تنظیمات و پذیرش زنده Order Worker
- [ ] مقادیر ENGINE_BASE_URL، SUPABASE_URL، ALLOWED_ORIGIN و APP_ENV در محیط موردتأیید تعیین شوند.
- [ ] ENGINE_WORKER_TOKEN امن و هماهنگ بین Worker و Engine تنظیم شود؛ چرخش آن مستند شود.
- [ ] Timeout، خاموش بودن Engine، پاسخ نامعلوم، JWT نامعتبر و خطاهای upstream آزمایش شوند.
- [ ] ثبت، اصلاح، لغو و بستن سفارش در Staging از ابتدا تا انتها آزمایش شوند.

**تست/پذیرش بسته:** چهار عملیات معاملاتی از Worker به Engine به‌درستی برسند و هیچ عملیات مالی از این مسیر عبور نکند.  
**خروجی:** گزارش End-to-End Order Gateway؛ تغییر Secret/Deploy فقط با تأیید مالک.

### بسته G4 — ممیزی قرارداد Flutter
- [ ] مخزن Flutter و مسیرهای واقعی درخواست سفارش بررسی شوند.
- [ ] request_id برای درخواست جدید و Retry همان درخواست بررسی شود.
- [ ] HTTP 202، خطاهای 401/403/409/422/429/5xx و نتیجه نامعلوم بررسی شوند.
- [ ] تأیید شود Flutter مستقیماً API داخلی Engine را فراخوانی نمی‌کند.

**تست/پذیرش بسته:** رفتار Flutter با قرارداد Order Worker و Engine یکسان باشد.  
**خروجی:** ماتریس API و خطاهای Flutter.

### بسته G5 — مسیر مالی و نمایش وضعیت در Flutter
- [ ] واریز/برداشت و عملیات مالی Admin مستقیماً از مسیر Supabase انجام شوند.
- [ ] Flutter به Worker مالی Engine وابسته نباشد.
- [ ] وضعیت نهایی سفارش از مسیر خواندن توافق‌شده تازه‌سازی شود؛ HTTP 202 وضعیت نهایی تلقی نشود.
- [ ] رفتار UI برای بازار بسته، Feed قطع، Backpressure و Recovery Required بررسی شود.

**تست/پذیرش بسته:** سناریوهای مالی و معاملاتی Flutter از هم جدا و در Staging تست شوند.  
**خروجی:** گزارش پذیرش Flutter.

## گروه H — Runtime، امنیت و عملیات

### بسته H1 — طراحی و آماده‌سازی Runtime تک‌موتوره
- [ ] میزبان و روش اجرای Engine انتخاب و مستند شوند.
- [ ] نسخه Python، سیستم‌عامل، نصب تمیز و وابستگی‌ها تثبیت شوند.
- [ ] کاربر سیستم‌عامل کم‌دسترسی و مسیرهای فایل با Permission محدود تعریف شوند.
- [ ] متغیرهای محیطی Required/Optional و پیکربندی Production مستند شوند.

**تست/پذیرش بسته:** Engine از محیط تمیز با پیکربندی مستند اجرا شود؛ این بسته به‌تنهایی مجوز Deploy نیست.  
**خروجی:** Runbook نصب و پیکربندی.

### بسته H2 — پایداری سرویس و دسترسی خصوصی
- [ ] Supervisor، Restart، Graceful Shutdown، SIGTERM و Startup Recovery پیکربندی شوند.
- [ ] SQLite روی دیسک دائمی قرار گیرد و فقط یک Process مجاز باشد.
- [ ] HTTPS و Origin خصوصی برای Engine برقرار شود.
- [ ] Health، Liveness و Readiness تفکیک شوند؛ Readiness به وابستگی‌های لازم و Fresh بودن هفت نماد وابسته باشد.

**تست/پذیرش بسته:** Restart و دسترسی مجاز/غیرمجاز در محیط آزمایشی اثبات شوند.  
**خروجی:** گزارش Runtime Readiness.

### بسته H3 — لاگ، Metrics و Alert
- [ ] لاگ ساختاریافته و Correlation ID در مسیرهای اصلی برقرار شود.
- [ ] Token، JWT، Authorization، داده حساس و اطلاعات شخصی از Log حذف شوند.
- [ ] Metrics مربوط به Tick، Queue، Replay، ACK، Recovery، Outbox، Latency و SQLite ثبت شوند.
- [ ] Alert برای Feed stale، Recovery، Backlog، Outbox stall، Account conflict و Disk pressure تعریف و آزمایش شود.

**تست/پذیرش بسته:** یک سناریوی خطای آزمایشی Alert درست ایجاد کند و Log اطلاعات محرمانه نداشته باشد.  
**خروجی:** داشبورد و گزارش Alert Test.

### بسته H4 — Backup و Restore Engine
- [ ] سیاست Backup سازگار با SQLite WAL تعیین شود.
- [ ] Backup رمزنگاری‌شده و نگهداری خارج از Runtime اصلی پیاده‌سازی شود.
- [ ] کلید رمزنگاری جدا از فایل Backup نگهداری شود.
- [ ] Restore در محیط جداگانه انجام و Integrity داده بررسی شود.

**تست/پذیرش بسته:** بازیابی واقعی از Backup و اندازه‌گیری RPO/RTO موفق باشد.  
**خروجی:** Runbook و گزارش Restore Drill.

### بسته H5 — امنیت و تاب‌آوری
- [ ] Threat Model مرز Flutter، Workerها، Engine، Supabase و Host تهیه شود.
- [ ] Authentication/Authorization، SSRF، Redirect، Injection، Replay، Race و DoS بررسی شوند.
- [ ] Secret Scanning، Dependency Audit و حداقل‌سازی دسترسی‌ها اجرا شوند.
- [ ] Chaos Test برای Process Kill، Network Partition، پیام تکراری، پاسخ دیرهنگام، Storage Failure و Disk Full اجرا شود.

**تست/پذیرش بسته:** هیچ یافته Critical/High بدون رفع یا پذیرش رسمی ریسک باز نماند.  
**خروجی:** گزارش امنیت و تاب‌آوری.

## گروه I — ظرفیت، پذیرش نهایی و Release Candidate

### بسته I1 — ظرفیت پایه تک‌موتوره
- [ ] نرخ ورودی Tick برای هفت نماد اندازه‌گیری شود.
- [ ] نرخ سفارش، Throughput و Latency مسیر پذیرش/پردازش اندازه‌گیری شوند.
- [ ] CPU، RAM، Disk I/O، Network، SQLite و WAL زیر بار ثبت شوند.
- [ ] بار هم‌زمان چند حساب/نماد و Outbox Sync آزمایش شود.

**تست/پذیرش بسته:** ظرفیت واقعی و Headroom با عدد و روش تکرارپذیر ثبت شوند.  
**خروجی:** گزارش Benchmark.

### بسته I2 — Soak و Backpressure زیر بار
- [ ] تست طولانی برای Memory Leak، رشد WAL/Queue و Latency انجام شود.
- [ ] Backlog یک نماد و ادامه نمادهای سالم زیر بار بررسی شود.
- [ ] رفتار نزدیک نقطه اشباع و هشدار ظرفیت آزمایش شود.
- [ ] هیچ کار Multi-Engine یا Load-aware Routing در این مرحله اضافه نشود.

**تست/پذیرش بسته:** زیر بار هدف، صحت معامله و جداسازی خرابی نمادها حفظ شود.  
**خروجی:** گزارش Soak و ظرفیت تأییدشده.

### بسته I3 — End-to-End کامل در Staging
- [ ] محیط Staging ایزوله با SHA مشخص Engine و Workerها آماده شود.
- [ ] Market/Pending، Modify/Cancel/Close، SL/TP، Margin، PnL و Liquidation از ابتدا تا انتها تست شوند.
- [ ] بازار باز/بسته/UNKNOWN، Tick Replay، ACK loss، Restart و Recovery تست شوند.
- [ ] Supabase disconnect/reconcile، عملیات مالی مستقل از Engine و مسیر Flutter/Order Worker آزمایش شوند.

**تست/پذیرش بسته:** سناریوهای اصلی کسب‌وکار از Flutter تا سرویس‌ها و ذخیره‌سازی با شواهد کامل موفق باشند.  
**خروجی:** گزارش UAT و لیست Known Limitations.

### بسته I4 — Release Candidate و Go/No-Go
- [ ] Backup/Restore، Monitoring، Alert، Runbook و چرخش Secret مرور نهایی شوند.
- [ ] تمام یافته‌های Critical/High بسته یا رسماً پذیرفته شوند.
- [ ] گزارش Release Candidate با SHAها، CI، تست‌ها، ریسک‌ها و Rollback آماده شود.
- [ ] مالک پروژه تصمیم Go/No-Go را صریحاً ثبت کند.

**تست/پذیرش بسته:** گزارش Release Candidate کامل و تصمیم Go/No-Go ثبت شده باشد.  
**خروجی:** تصمیم رسمی انتشار؛ تیک این بسته به معنی Deploy نیست.

### بسته I5 — انتشار Production (فقط با مجوز جداگانه)
- [ ] تأیید صریح مالک برای Deploy Production ثبت شود.
- [ ] نسخه‌ها، SHAها، تنظیمات و Backup پیش از انتشار دوباره بررسی شوند.
- [ ] Deploy کنترل‌شده و Smoke Test پس از Deploy انجام شود.
- [ ] معیار Rollback و پایش پس از انتشار فعال باشد.

**تست/پذیرش بسته:** فقط با تأیید صریح مالک و موفقیت Smoke Test؛ در غیر این صورت این بسته باز می‌ماند.  
**خروجی:** گزارش انتشار و وضعیت پس از Deploy.

---

## موارد خارج از محدوده نسخه اول
- [x] Multi-Engine و مسیریابی بین موتورها فعلاً توسعه داده نمی‌شود.
- [x] مقیاس‌پذیری افقی و قفل توزیع‌شده چندمیزبانه فعلاً خارج از محدوده است.
- [x] Partial Close فعلاً خارج از محدوده است.
- [x] ایجاد جدول/Migration جدید Supabase بدون نیاز اثبات‌شده و تأیید جداگانه انجام نمی‌شود.
- [x] انتشار Production بدون تأیید صریح مالک انجام نمی‌شود.

## قالب گزارش برای بستن هر بسته

این بخش بعد از هر بسته تکمیل شود:

| فیلد | مقدار |
|---|---|
| شناسه بسته | مثال: B1 |
| تاریخ شروع/پایان | ثبت شود |
| Branch و SHA شروع/پایان | ثبت شود |
| Commit/PR | لینک دقیق |
| تغییرات | فایل‌ها و رفتارهای تغییرکرده |
| تست‌ها | دستور دقیق |
| نتیجه | Passed / Failed / Skipped |
| شواهد | CI، Log، خروجی یا محیط پذیرش |
| موارد باز | فهرست و ریسک |
| مستندات به‌روز | مسیر فایل‌ها |
| تصمیم | بسته بسته شد / باز ماند |

## تاریخچه تغییرات
| تاریخ | تغییر |
|---|---|
| 2026-12-07 | انتقال و تثبیت توسعه Engine روی برنچ `production-readiness`؛ ادغام PRهای #24، #25، #26، #28 و #29 در همان برنچ |
| 2026-12-07 | بازنویسی فارسی نقشه راه و تفکیک وضعیت انجام‌شده از کارهای باز |
| 2026-12-07 | تبدیل کارهای بزرگ به گروه‌ها و بسته‌های کوچک ۳ تا ۴ کاری، همراه با تست پذیرش و خروجی مشخص برای هر بسته |
| 2026-12-07 | تکمیل بسته A2 پس از موفقیت Engine CI روی HEAD نهایی؛ Run `47758643621`، همه Gateهای کیفیت موفق |
| 2026-12-07 | پذیرش کد و امنیت A3 روی SHA `47b28dda1e08ed350ef47d354544225897813c22`؛ Run `47760140007`، سه نسخه Python و اسکن امنیتی موفق؛ ثبت دو هشدار غیرمسدودکننده upstream برای پیگیری |
| 2026-12-07 | تکمیل و بستن A3 پس از موفقیت CI نهایی روی HEAD مستندشده `9a71bc77bb50e8fdcda18260d31c0d6657a2d6f5`؛ Run `47763993973`، هر چهار Job Passed |

**قانون نهایی:** هر بار فقط یک بسته را اجرا می‌کنیم. همان بسته را تا پایان پیاده‌سازی، تست، اصلاح، مستندسازی و گزارش کامل می‌کنیم. بعد از تأیید نتیجه، تیک کارها و تیک بسته ثبت می‌شود و سپس به بسته بعدی می‌رویم.

</div>
