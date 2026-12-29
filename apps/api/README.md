# Ledger API Kernel

نواة مستقلة لمعاملات ledger تحت `apps/api`، لا تغيّر تطبيق BLACKWOLF الحالي.

## الضمانات

- `schema.sql` ينشئ PostgreSQL ledger برجلين أو أكثر، مع منع العملات غير القياسية.
- `postTransaction` يتحقق من توازن debit/credit ويكتب المعاملة والرجلين في معاملة واحدة.
- HMAC Anti-Replay يربط التوقيع بالـ timestamp والـ nonce والـ raw body، مع نافذة زمنية ±300 ثانية.
- `replay_guards` يمنع إعادة استخدام `(actor, auth key, nonce)` لمدة 660 ثانية، لتغطية كامل نافذة HMAC المستقبلية والماضية البالغة 600 ثانية مع هامش 60 ثانية. حارس idempotency دائم ويرفض نفس المفتاح مع body مختلف حتى بعد إعادة التشغيل.
- PostgreSQL يستخدم `SERIALIZABLE` وإعادة محاولة محدودة ثلاث مرات لأخطاء `40001` و`40P01` فقط.
- مسار HTTP لا يقبل `parsed.legs` أو `currency` إلا بعد تحقق صارم، ولا يحوّل مبالغ `number` إلى floating point؛ المبلغ integer decimal أو `bigint`.

## مراجعة المخاطر

**Deadlock / serialization:** ترتيب الكتابة ثابت: تنظيف replay ثم claim ثم قراءة idempotency ثم insert transaction ثم insert legs. لا توجد معاملات متداخلة. تعاد المحاولة بحد أقصى 3 مرات فقط عند `40001` أو `40P01` مع backoff صغير؛ بقية الأخطاء تفشل فوراً.

**Connection pool:** كل طلب PostgreSQL يحصل على client من `Pool` ثم ينفذ `COMMIT` أو `ROLLBACK` ويستدعي `release()` داخل `finally`. لا توجد اتصالات طويلة العمر داخل repository، ويجب ضبط `idleTimeoutMillis` و`connectionTimeoutMillis` في مستهلك الإنتاج حسب بيئته.

**HMAC / replay / idempotency:** لا توجد فجوة بين ±300s وTTL: nonce مخزن في PostgreSQL لمدة 660 ثانية، بينما `actor_id + idempotency_key` فريد ودائم ولا يُحذف من مسار posting. تنظيف replay المنتهي لا يلمس سجل idempotency أو المعاملة المالية.

**Database invariants:** PostgreSQL يفرض إيجابية `BIGINT`، اتجاه الرجل، تطابق العملة، وعدد الرجلين وتوازن مجموع debit/credit عبر deferred constraint trigger داخل نفس المعاملة.

## بوابات القبول

```text
npm run typecheck  # PASS
npm test           # PASS: unit + HTTP، وPostgreSQL integration عند DATABASE_URL
npm run test:g2    # PASS
npm run test:g3    # PASS
```

حالة PostgreSQL integration دون `DATABASE_URL`: `NOT_VERIFIED` وليس `PASS`. في CI يجب تشغيل PostgreSQL وتعيين `DATABASE_URL`، ثم حفظ raw output كدليل.

## التراجع

```bash
git revert <commit-sha>
```
