# 03 — عقود البيانات

JSON Schema draft 2020-12، ملف لكل كيان. العقد يحكم: كود الباني يتحقق من مطابقة الكيانات المُخزنة والمُعادة من الـ API لهذه المخططات في الاختبارات.

## تصنيف الحساسية لكل حقل
كل خاصية تحمل الوسم الإضافي `x-sensitivity` (كلمة توضيحية، يتجاهلها المُحقق):
| القيمة | المعنى |
|---|---|
| `public` | يمكن عرضه خارج الجهة |
| `internal` | داخلي للجهة |
| `confidential` | سري؛ يتبع تصنيف المستأجر ولا يصل إلى نموذج مستضاف إن كان المستأجر `confidential`+ |
| `personal` | بيانات شخصية؛ تخضع لجدول الاحتفاظ وإخفاء الهوية (ADR-005) |

## سياسة الإصدار
- كل مخطط له `$id` يتضمن الإصدار: `.../<name>/v1.json` بصيغة SemVer في `x-version`.
- **تغيير متوافق (MINOR):** إضافة حقل اختياري، توسيع `enum` في الاستجابات فقط.
- **تغيير كاسر (MAJOR):** حذف حقل، تغيير نوع، جعل حقل إلزامياً، تضييق قيد. يتطلب ملف مخطط جديد (`v2`) وفترة دعم للإصدارين، و PR مستقلاً يراجعه الـ Consultant.
- `additionalProperties: false` في كل الكيانات لمنع الحقول غير الموثقة.

## الفهرس
| الملف | الكيان | النطاق |
|---|---|---|
| [organization-unit.schema.json](organization-unit.schema.json) | وحدة تنظيمية | Organization Model |
| [framework-criterion.schema.json](framework-criterion.schema.json) | معيار أو معيار فرعي | Framework Catalog |
| [evidence-item.schema.json](evidence-item.schema.json) | دليل | Evidence Ledger |
| [kpi-series.schema.json](kpi-series.schema.json) | سلسلة مؤشر بقيمها | Evidence Ledger |
| [coverage-result.schema.json](coverage-result.schema.json) | نتيجة التغطية والفجوات | Readiness & Gap Engine |
| [draft-section.schema.json](draft-section.schema.json) | مسودة قسم بإسناداتها | Drafting & Quality |
| [audit-event.schema.json](audit-event.schema.json) | حدث تدقيق | Audit & Governance |
| [model-invocation.schema.json](model-invocation.schema.json) | استدعاء نموذج | Model Gateway |

## OpenAPI
المرحلة 0 تولّد `openapi.yaml` من FastAPI وتحفظه في المستودع؛ اختبار CI يفشل إن تغير دون تحديث الملف. مخططات الطلب والاستجابة تشير (`$ref`) إلى هذه الملفات.
