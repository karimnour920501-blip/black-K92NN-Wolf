# Ledger API Contract

## Scope

هذه الدفعة تضيف نواة معاملات ledger مستقلة تحت `apps/api`: مخطط PostgreSQL، عملية posting ذرّية، HMAC Anti-Replay، وحارس idempotency لمدة 60 ثانية، مع اختبارات G2/G3 وCI.

## Non-Goals

لا تشمل هذه الدفعة ربطاً بواجهة BLACKWOLF الحالية، أو نظام أرصدة/تسويات خارج ledger، أو مصادقة مستخدمين كاملة، أو migrations تدميرية، أو نشر إنتاجي.

## Frozen / Read-Only Scope

ملفات BLACKWOLF الحالية خارج `apps/api` و`.github/workflows/api-g2-g3.yml` مجمّدة في هذه الدفعة. لا يجوز تعديلها.

## HALT Rule

إذا تطلّب تنفيذ شرط القبول تعديل ملف خارج النطاق أعلاه، يجب التوقف وتحديث هذا العقد أولاً؛ لا يتم تجاوز القاعدة تلقائياً.

## Evidence States

- `PASS`: exit code 0 مع raw output محفوظ.
- `FAIL`: الاختبار نفّذ وفشل.
- `BLOCKED`: لم يمكن تشغيل الاختبار بسبب اعتماد خارجي.
- `NOT_VERIFIED`: لا يوجد دليل تشغيلي كافٍ.

## Rollback

التراجع التنفيذي لهذه الدفعة: `git revert <commit-sha>` بعد التأكد من عدم وجود تغييرات لاحقة تعتمد على `apps/api`.
