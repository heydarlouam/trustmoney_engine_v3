# A1 — گزارش Baseline برنچ Engine

**تاریخ ممیزی:** 2026-12-07  
**وضعیت:** در انتظار تأیید وضعیت working tree محلی؛ هیچ تغییر کد یا Merge انجام نشد.

## 1. شاخه فعال و Commitها

| مورد | مقدار |
|---|---|
| Repository | `heydarlouam/trustmoney_engine_v3` |
| شاخه توسعه | `production-readiness` |
| HEAD فعلی | [`0cae3211bfa091cf7a57fbe538aaa3dd08d79d92`](https://github.com/heydarlouam/trustmoney_engine_v3/commit/0cae3211bfa091cf7a57fbe538aaa3dd08d79d92) |
| پیام Commit | docs: break production roadmap into testable work packages |
| شاخه main | [`577d183f63b0480f92a346648f9f2c9211eda14e`](https://github.com/heydarlouam/trustmoney_engine_v3/commit/577d183f63b0480f92a346648f9f2c9211eda14e) |
| اختلاف main تا production-readiness | 117 commit جلوتر، 0 عقب‌تر |
| Merge base | همان HEAD شاخه main |

نتیجه: شاخه `production-readiness` بر پایه HEAD فعلی `main` است و 117 commit جلوتر قرار دارد. هیچ Merge یا Push به `main` در این بسته انجام نشد.

## 2. PRهای باز

| PR | وضعیت | Base | Head | تصمیم فعلی |
|---|---|---|---|---|
| [#23 — مستندات قرارداد Engine/Supabase](https://github.com/heydarlouam/trustmoney_engine_v3/pull/23) | Open، غیر Draft | `main` | `docs/live-supabase-engine-contract-audit` | فعلاً Merge نشود؛ محتوای مستنداتی باید با وضعیت جدید شاخه فعال و تغییرات بعدی تطبیق داده شود. |
| [#30 — اتصال پروتکل پایدار Price Worker](https://github.com/heydarlouam/trustmoney_engine_v3/pull/30) | Open، Draft | `production-readiness` | `feat/engine-price-feed-protocol-v1` | فعلاً Draft بماند؛ پذیرش زنده Engine ↔ Durable Object هنوز انجام نشده است. |

در زمان ممیزی، PR باز دیگری در این مخزن مشاهده نشد.

## 3. PRهای ادغام‌شده در شاخه فعال

| PR | موضوع | Merge commit |
|---|---|---|
| #24 | بازیابی تعارض Account Version در Outbox | `8611149dc85f28055b98f2bbe83c13bf7d83dd43` |
| #25 | تطبیق Snapshot حساب | `3336839886ce31d9372ea06b53f8be12b89a4b9e` |
| #26 | Idempotency و Replay درخواست سفارش | `f6055a99c877a4492754f0160dc6c84c13f89c23` |
| #28 | Margin و Liquidation در بازار بسته | `7221795c581cbdd4eef24ca6c3dac675815c523e` |
| #29 | Tick Queue پایدار و Backpressure به‌ازای نماد | `ec3d8fb676893b4ad12afb937065d23645fb2ce2` |

هر پنج PR در `production-readiness` ادغام شده‌اند، نه در `main`.

## 4. Branch inventory

GitHub در زمان ممیزی **32 شاخه** نشان می‌داد: `main`، `production-readiness` و 30 شاخه دیگر. تمام 30 شاخه دیگر با `production-readiness` مقایسه شدند.

### شاخه‌هایی که PR آن‌ها در شاخه فعال ادغام شده است
- `fix/outbox-account-version-recovery` — PR #24
- `fix/account-snapshot-reconciliation` — PR #25
- `fix/order-idempotency-replay` — PR #26
- `fix/closed-market-margin-liquidation` — PR #28
- `fix/tick-queue-backpressure-engine` — PR #29

این شاخه‌ها از نظر محتوای PR مربوطه در شاخه فعال ادغام شده‌اند؛ باقی‌ماندن ref آن‌ها به‌تنهایی به معنی نیاز به Cherry-pick نیست.

### شاخه‌های دارای PR باز
- `feat/engine-price-feed-protocol-v1` — PR #30؛ نیازمند پذیرش زنده.
- `docs/live-supabase-engine-contract-audit` — PR #23؛ نیازمند تطبیق مستندات.

### سایر شاخه‌های باقی‌مانده
`automation/supabase-schema-snapshot`، `ci/admin-deputy-rls-postgrest-verification`، `ci/isolated-admin-deputy-rls`، `feature/atomic-liquidation-outbox-recovery`، `fix/order-intent-replay-idempotency`، `ops/production-backup-before-admin-deputy-migration`، `ops/public-repo-encrypted-backup`، `phase-1-foundation-hardening`، `security/admin-deputy-global-read-audit`، `work/admin-deputy-access-audit`، `work/admin-deputy-access-audit-v2`، `work/admin-deputy-read-only`، `work/admin-deputy-security-audit`، `work/auth-advisory-status`، `work/docs-final-verification`، `work/docs-sync-current-state`، `work/financial-http-acceptance`، `work/market-state-worker-compat`، `work/order-http-lifecycle-coverage`، `work/phase-3-engine-resilience`، `work/phase-3-market-state-contract`، `work/remove-engine-financial-workflow`، `work/supabase-schema-sync`.

**تفسیر:** تعداد زیادی از این شاخه‌ها از تاریخچه قدیمی‌تر منشعب شده‌اند و مقایسه GitHub آن‌ها را `diverged` نشان می‌دهد. عدد ahead در این حالت به معنی تغییرات مستقلِ قابل ادغام نیست؛ بخشی از تغییرات ممکن است بعداً با PRهای دیگر جایگزین یا ادغام شده باشند. بنابراین در A1 هیچ شاخه‌ای حذف، آرشیو، Cherry-pick یا Merge نمی‌شود. تصمیم پاک‌سازی شاخه‌ها باید پس از بررسی محتوای مستقل هر شاخه و ارتباط آن با PRها در یک کار جداگانه گرفته شود.

## 5. CI و شواهد

- در فهرست آخرین GitHub Actions، اجراهای Push موفق برای Merge commitهای PRهای #24، #25، #26 و #28 مشاهده شد. برای Merge commit مربوط به PR #29 در جست‌وجوی مستقیم اجرا شاهدی برنگشت؛ بنابراین CI آن را در این گزارش تأییدشده علامت نمی‌زنم.
- CI مربوط به PR #30 روی HEAD آن با SHA `a09939c797bb35a4b6054023698249dfec4f90c7` موفق گزارش شده است؛ این تست‌ها پذیرش زنده Cloudflare Durable Object را اثبات نمی‌کنند.
- برای HEAD دقیق فعلی `0cae3211bfa091cf7a57fbe538aaa3dd08d79d92` اجرای CI مستقلی در فهرست اجراهای خوانده‌شده مشاهده نشد. آخرین Commit ثبت‌شده پیش از آن، تغییر مستندات Roadmap است؛ بنابراین وضعیت CI دقیق HEAD به‌عنوان «اجرا نشده/شاهدی یافت نشد» ثبت می‌شود، نه Passed.

## 6. محدودیت دسترسی محلی

GitHub API وضعیت شاخه‌های remote را نشان می‌دهد، نه شاخه checkoutشده و تغییرات unstaged/staged روی رایانه محلی. بنابراین این موارد هنوز تأیید نشده‌اند:
- شاخه‌ای که محیط محلی روی آن checkout شده است.
- تمیز یا کثیف بودن working tree.
- وجود commit محلی که هنوز Push نشده باشد.

برای تکمیل این بخش، در ریشه مخزن اجرا شود:

```bash
git branch --show-current
git status --short --branch
git rev-parse HEAD
git log -1 --oneline
```

خروجی این چهار دستور باید با HEAD remote بالا تطبیق داده شود. تا آن زمان A1 بسته نمی‌شود.

## 7. تغییرات انجام‌شده در این بسته

- فقط این گزارش Baseline و وضعیت چک‌لیست A1 در Roadmap ثبت می‌شود.
- هیچ فایل Source تغییر نمی‌کند.
- هیچ Branch حذف یا تغییر داده نمی‌شود.
- هیچ PR ادغام یا بسته نمی‌شود.
- هیچ تغییری روی `main`، Supabase، Cloudflare یا Production انجام نمی‌شود.

## 8. تصمیم A1

**A1 هنوز کامل نیست.** بخش GitHub baseline، اختلاف main، وضعیت PRها و inventory شاخه‌های remote بررسی شد. تنها مانع باقی‌مانده، دریافت و تطبیق وضعیت working tree محلی است. پس از آن می‌توان A1 را نهایی و تیک بسته را ثبت کرد.
