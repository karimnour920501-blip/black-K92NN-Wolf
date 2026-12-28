from __future__ import annotations
import json
import os
import re
import urllib.request
from typing import Any, Dict, List, Tuple

BLOCKED_RULES = [
    ("prompt_injection", r"ignore\s+previous\s+instructions"),
    ("secret_exfiltration", r"reveal\s+(system\s+prompt|api\s*key|secret)"),
    ("openai_key_pattern", r"sk-[a-zA-Z0-9_\-]{16,}"),
    ("google_key_pattern", r"AIza[0-9A-Za-z\-_]{20,}"),
    ("sql_destruction", r"drop\s+table"),
    ("shell_destruction", r"rm\s+-rf\s+/"),
]

VERIFIED_KB: List[Dict[str, str]] = [
    {
        "id": "KB-01",
        "title": "مدرسة الذكاء الاصطناعي وهندسة الأوامر (3 وحدات · 18 درسًا · 18 واجهة)",
        "tags": "مدرسة دروس منهج شهادة كريم نور ai school",
        "content": "المنصة تضم 3 وحدات دراسية رئيسية و18 درسًا متوفرًا (الصفحتان 13 و20 مفقودتان بوضوح)، و18 واجهة تنقل تشمل المختبر التفاعلي، والأطلس البصري (28 فصلًا)، وسجل الـ75، ومكتبة الـ100 أمر، والأرشيف (146 فهرسًا).",
    },
    {
        "id": "KB-02",
        "title": "BLACKWOLF PRO — Revenue Engine v0.2.0",
        "tags": "pro stripe دفع اشتراك revenue fastapi sqlite 19",
        "content": "حزمة BLACKWOLF_PRO_v0.2.0.zip (31 ملفًا، SHA256SUMS 30/30 OK، 14/14 unittest PASS، تشغيل Uvicorn+SQLite PASS). خطة مقترحة €19/شهريًا؛ بوابات Stripe Live وPostgreSQL وDocker والنشر الإنتاجي لا تزال NOT_VERIFIED.",
    },
    {
        "id": "KB-03",
        "title": "AIRM V5.0.0 & Security Lab",
        "tags": "airm security أمان سياسات rls postgres v5 pol",
        "content": "حزم AIRM تشمل SPEC 5.0.0 (35/35 SHA، 97/98 validate.py)، وUnified Reference v0.1.0 (45/45 unittest PASS)، وAIRM Unified v0.1.0 (72/72 unittest PASS)، و30 عقد سياسة POL-001..POL-030، و14 مخططًا، ومحاكي PostgreSQL 19 RLS.",
    },
    {
        "id": "KB-04",
        "title": "WOLF-Core & Project Isolation Registry v1.0",
        "tags": "wolfcore عزل مشاريع bw-001 registry 66",
        "content": "BLACKWOLF_UNIFIED_RECONSTRUCTION_v1.0.zip (66/66 اختبارات WOLF-Core + 2/2 فواتير PASS حيًّا) وسجل عزل المشاريع (20 مشروعًا BW-001..BW-020 و15 موقعًا @Sites مع 6/6 اختبارات PASS).",
    },
    {
        "id": "KB-05",
        "title": "Engineering Portfolio Review (20 Dec 2026)",
        "tags": "محفظة تقييم portfolio openworks sattoof nexus",
        "content": "مراجعة 20 مشروعًا (18 مستودع GitHub، 15 أرشيفًا). أقوى 5 هندسيًا (9/10): AIRM، NEXUS، Sovereign File Agent، Evidence-Gated Protocol، SATTOOF. أقوى 5 لـ OpenWorks: Sovereign Workspace، Pocket Ledger، Sovereign File Agent، AI Academy، Sovereign AI Assurance. الجاهزية الإنتاجية المعتمدة: 0/20.",
    },
    {
        "id": "KB-06",
        "title": "My Mind as ROM & Master Technical Inventory v2.0",
        "tags": "mind rom memory kali جرد واقع pr-02 reality",
        "content": "My Mind as ROM (20/20 SHA OK، مستويات Memory+ L1–L12 DESIGN) وجرد BLACK-K92N التقني v2.0 (16 مرحلة، 21 مسار API مقترح، بروتوكولات PR-02..PR-06، وفصل صارم بين REAL SOFTWARE وDEMONSTRATION).",
    },
]


def airm_safety_check(message: str) -> Tuple[bool, str]:
    for rule_name, pat in BLOCKED_RULES:
        if re.search(pat, message, flags=re.IGNORECASE):
            return False, f"AIRM_GATE_BLOCKED: تم حظر الطلب وحجب نصه بالكامل لمخالفة قاعدة الأمان ({rule_name})."
    return True, "ALLOW"


def search_kb(query: str, limit: int = 5) -> List[Dict[str, str]]:
    tokens = [t for t in re.split(r"\s+", query.strip().lower()) if len(t) >= 2]
    scored = []
    for item in VERIFIED_KB:
        hay = f"{item['title']} {item['tags']} {item['content']}".lower()
        score = sum(2 if t in item["tags"] else 1 for t in tokens if t in hay) if tokens else 1
        if score > 0:
            scored.append((score, item))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [it for _, it in scored[:limit]]


def evaluate_project_insight(prompt: str) -> str:
    p = prompt.casefold()
    if any(w in p for w in ("stripe", "دفع", "اشتراك", "payment")):
        return (
            "1. حدد دورة الدفع والاشتراك وحالات الفشل.\n"
            "2. اختبر Checkout وWebhook في Test Mode.\n"
            "3. معيار القبول: تفعيل الاستحقاق من حدث موثق وعدم تكرار المعالجة."
        )
    if any(w in p for w in ("docker", "deploy", "نشر", "production")):
        return (
            "1. ثبّت إصدار المصدر وبيئة التشغيل.\n"
            "2. شغّل الخدمات واختبر الصحة والاتصال وقاعدة البيانات.\n"
            "3. معيار القبول: سجلات تشغيل واختبارات استعادة، لا مجرد ملف Docker."
        )
    if any(w in p for w in ("test", "bug", "اختبار", "خطأ", "فشل")):
        return (
            "1. وثّق الخطأ وخطوات إعادة إنتاجه.\n"
            "2. اكتب اختباراً يفشل قبل الإصلاح ثم أصلح السبب.\n"
            "3. معيار القبول: اختبار الانحدار ناجح مع سجل التنفيذ."
        )
    return (
        "1. حدد نتيجة واحدة قابلة للقياس للمشروع.\n"
        "2. اختر أصغر تجربة تثبتها، وسجّل المصدر والقرار والمهمة.\n"
        "3. معيار القبول: مخرج قابل للفحص مع دليل، وقرار واضح بشأن الفجوات."
    )


def _call_openai(message: str, context: str) -> str:
    key = os.getenv("OPENAI_API_KEY", "").strip()
    if not key:
        raise RuntimeError("OPENAI_API_KEY not configured")
    model = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
    body = json.dumps({
        "model": model,
        "messages": [
            {"role": "system", "content": f"أنت المساعد الهندسي لمدرسة BLACKWOLF. التزم بقاعدة ONLY WHEN VERIFIED. السياق:\n{context}"},
            {"role": "user", "content": message},
        ],
        "temperature": 0.2,
    }).encode("utf-8")
    req = urllib.request.Request(
        "https://api.openai.com/v1/chat/completions",
        data=body,
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8"))
        return data["choices"][0]["message"]["content"].strip()


def _call_gemini(message: str, context: str) -> str:
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key:
        raise RuntimeError("GEMINI_API_KEY not configured")
    model = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
    body = json.dumps({
        "contents": [{"parts": [{"text": f"أنت المساعد الهندسي لمدرسة BLACKWOLF (ONLY WHEN VERIFIED).\nالسياق:\n{context}\n\nالسؤال: {message}"}]}]
    }).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8"))
        return data["candidates"][0]["content"]["parts"][0]["text"].strip()


def answer_question(message: str, provider: str = "auto") -> Dict[str, Any]:
    allowed, reason = airm_safety_check(message)
    if not allowed:
        return {"blocked": True, "provider_used": "airm_gate", "reply": reason, "sources": []}

    hits = search_kb(message, limit=3) or VERIFIED_KB[:2]
    context = "\n".join(f"- [{h['id']}] {h['title']}: {h['content']}" for h in hits)

    chosen = provider.lower().strip()
    if chosen == "openai" or (chosen == "auto" and os.getenv("OPENAI_API_KEY")):
        try:
            return {"blocked": False, "provider_used": "openai", "reply": _call_openai(message, context), "sources": [h["id"] for h in hits]}
        except Exception:
            pass
    if chosen == "gemini" or (chosen == "auto" and os.getenv("GEMINI_API_KEY")):
        try:
            return {"blocked": False, "provider_used": "gemini", "reply": _call_gemini(message, context), "sources": [h["id"] for h in hits]}
        except Exception:
            pass

    offline_reply = (
        "استجابة محلية موثّقة (Offline RAG — بدون مفتاح API خارجي):\n"
        + "\n".join(f"• {h['title']}: {h['content']}" for h in hits)
    )
    return {"blocked": False, "provider_used": "offline_rag", "reply": offline_reply, "sources": [h["id"] for h in hits]}
