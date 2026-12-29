"""ai_analyzer.py - Google Gemini integration (generative AI, NOT machine learning training).

Only compact statistical summaries are sent to Gemini, never the whole dataset.
Plain HTTPS (requests) is used so no extra SDK is needed.
"""
import json
import os
import re
from pathlib import Path
from datetime import date

import requests

import analyzer as an
from insights import budget_status

PLACEHOLDER_KEY = "PASTE_YOUR_GEMINI_API_KEY_HERE"
DEFAULT_MODEL = "gemini-2.5-flash"
API_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

SYSTEM_PROMPT = (
    "You are SmartSpend's friendly personal-finance assistant for an Indian user (currency: INR, use the ₹ symbol). "
    "Use ONLY the JSON expense summary provided. Never invent expenses, income, dates or history. "
    "If something is missing from the data, say so plainly. Give simple, practical, realistic advice. "
    "Format answers in short markdown sections and bullet points. "
    "Estimates are AI-generated approximations, never guaranteed predictions. "
    "If 'data_includes_demo_records' is true, mention once that the figures include demonstration data."
)


class AIError(Exception):
    """Raised for any Gemini problem; the message is safe to show to the user."""


# ------------------------------------------------------------ configuration
SECRETS_FILE = Path(__file__).resolve().parent / ".streamlit" / "secrets.toml"
MODEL_CANDIDATES = ["gemini-flash-latest", "gemini-2.5-flash", "gemini-2.0-flash", "gemini-flash-lite-latest"]
_working_model = {"name": ""}          # remembers the model that last worked


def _read_secrets_file(name):
    """Read NAME = "value" straight from .streamlit/secrets.toml (works whatever folder you launch from)."""
    try:
        text = SECRETS_FILE.read_text(encoding="utf-8")
    except OSError:
        return ""
    m = re.search(r'^\s*' + re.escape(name) + r'\s*=\s*["\']([^"\']+)["\']', text, re.MULTILINE)
    return m.group(1).strip() if m else ""


def _setting(name, default=""):
    try:                                   # Streamlit secrets
        import streamlit as st
        value = st.secrets.get(name, "")
        if value:
            return str(value)
    except Exception:
        pass
    return os.getenv(name, "") or _read_secrets_file(name) or default


def get_api_key(session_key=""):
    key = (session_key or "").strip() or _setting("GEMINI_API_KEY")
    return "" if key in ("", PLACEHOLDER_KEY) else key


def has_api_key(session_key=""):
    return bool(get_api_key(session_key))


# ------------------------------------------------------------- Gemini call
def _error_detail(r):
    try:
        return str(r.json().get("error", {}).get("message", ""))[:200]
    except (ValueError, AttributeError):
        return ""


def _discover_models(api_key):
    """Ask Google which models this key can use (last-resort fallback)."""
    try:
        r = requests.get("https://generativelanguage.googleapis.com/v1beta/models?pageSize=100",
                         headers={"x-goog-api-key": api_key}, timeout=20)
        items = r.json().get("models", []) if r.status_code == 200 else []
    except (requests.exceptions.RequestException, ValueError):
        return []
    names = [m["name"].split("/")[-1] for m in items
             if "generateContent" in m.get("supportedGenerationMethods", []) and "flash" in m.get("name", "")]
    return [n for n in names if not any(x in n for x in ("image", "tts", "live", "audio", "thinking-exp"))]


def _call_gemini(contents, api_key, system_text=SYSTEM_PROMPT, temperature=0.4):
    if not api_key:
        raise AIError("No Gemini API key found. Add GEMINI_API_KEY to .streamlit/secrets.toml "
                      "(or paste a temporary key under 'Use a temporary API key' on this page).")
    body = {"contents": contents,
            "systemInstruction": {"parts": [{"text": system_text}]},
            "generationConfig": {"temperature": temperature, "maxOutputTokens": 8192}}
    configured = _setting("GEMINI_MODEL")
    tried, queue = [], [m for m in [_working_model["name"], configured] + MODEL_CANDIDATES if m]
    discovered = False
    while queue:
        model = queue.pop(0)
        if model in tried:
            continue
        tried.append(model)
        try:
            r = requests.post(API_URL.format(model=model), json=body, timeout=90,
                              headers={"Content-Type": "application/json", "x-goog-api-key": api_key})
        except requests.exceptions.Timeout:
            raise AIError("Gemini took too long to respond. Please try again.")
        except requests.exceptions.RequestException:
            raise AIError("Could not reach Gemini. Check your internet connection.")
        if r.status_code == 200:
            _working_model["name"] = model
            break
        detail = _error_detail(r)
        low = detail.lower()
        if r.status_code in (401, 403) or (r.status_code == 400 and "api key" in low):
            raise AIError(f"Gemini rejected the API key (HTTP {r.status_code}). {detail}")
        if r.status_code == 429:
            raise AIError("Gemini rate limit or free quota reached. Wait a minute and try again.")
        if r.status_code in (400, 404, 503):
            # model missing/retired/overloaded -> try the next one
            if not queue and not discovered:
                discovered = True
                queue = _discover_models(api_key)
            if queue:
                continue
            if r.status_code == 404:
                raise AIError("Gemini model not found. Set GEMINI_MODEL in secrets.toml to a model your key supports.")
        raise AIError(f"Gemini returned an error (HTTP {r.status_code}). {detail}")
    else:
        raise AIError("No Gemini model could be used with this key.")
    try:
        data = r.json()
        parts = data["candidates"][0]["content"]["parts"]
        text = "".join(p.get("text", "") for p in parts).strip()
    except (KeyError, IndexError, ValueError, TypeError):
        text = ""
    if not text:
        raise AIError("Gemini returned an empty or blocked response. Please try again.")
    return text


def test_connection(api_key=""):
    """Tiny request used by the 'Test connection' button. Returns (ok, message)."""
    try:
        _call_gemini([{"role": "user", "parts": [{"text": "Reply with the single word: OK"}]}],
                     get_api_key(api_key), system_text="Reply briefly.", temperature=0)
        return True, f"Connected to Gemini (model: {_working_model['name']})."
    except AIError as e:
        return False, str(e)


def _run(task, context, api_key, history=None):
    """Send task + data summary to Gemini. Returns (ok, text)."""
    data = "EXPENSE DATA SUMMARY (JSON):\n" + json.dumps(context, indent=1, ensure_ascii=False)
    contents = list(history or [])
    contents.append({"role": "user", "parts": [{"text": f"{data}\n\nTASK:\n{task}"}]})
    try:
        return True, _call_gemini(contents, get_api_key(api_key))
    except AIError as e:
        return False, str(e)


# ------------------------------------------------- context from statistics
def _r(x):
    return round(float(x), 2)


def build_context(df, budget, today=None):
    """Turn cleaned expenses into the compact, real-data summary sent to Gemini."""
    today = today or date.today()
    cur = an.month_df(df, today)
    prog = an.month_progress(today)
    stats = an.summary_stats(df)
    monthly = an.monthly_spending(df)
    monthly = monthly[monthly["Month"] != an.month_key(today)].tail(6)
    comp = an.month_comparison(df, today)
    spent = float(cur["Amount"].sum())
    budget_amt = float(budget.get("monthly_budget", 0))
    income = float(budget.get("monthly_income", 0))
    bs = budget_status(spent, budget_amt)
    daily = an.daily_average(df, today)
    top = cur.nlargest(5, "Amount")
    return {
        "today": today.isoformat(), "currency": "INR",
        "data_includes_demo_records": bool((df["Source"] == "sample").any()) if not df.empty else False,
        "overall": {"transactions": stats["count"], "total_spent": _r(stats["total"]),
                    "average_transaction": _r(stats["mean"]), "median_transaction": _r(stats["median"]),
                    "highest_transaction": _r(stats["max"])},
        "current_month": {
            "month": an.month_key(today), "total_spent": _r(spent), **prog,
            "daily_average_so_far": _r(daily),
            "spending_by_category": {r.Category: _r(r.Total) for r in an.category_summary(cur).itertuples()},
            "largest_transactions": [{"description": r.Description, "category": r.Category,
                                      "amount": _r(r.Amount)} for r in top.itertuples()]},
        "previous_complete_months": [{"month": r.Month, "total_spent": _r(r.Total)} for r in monthly.itertuples()],
        "vs_same_period_last_month": {
            "this_month_so_far": _r(comp["current_total"]),
            "last_month_same_period": _r(comp["previous_same_period_total"]),
            "change_percent": None if comp["change_pct"] is None else _r(comp["change_pct"])},
        "budget": {"monthly_budget": _r(budget_amt) if budget_amt else None,
                   "remaining": _r(bs["remaining"]) if budget_amt else None,
                   "utilization_percent": _r(bs["pct"]) if budget_amt else None,
                   "monthly_income_provided_by_user": _r(income) if income else None},
        "statistical_projection_for_reference": _r(daily * prog["days_in_month"]),
    }


def history_note(context):
    """Tell the user when the history is too short for a good estimate (or None)."""
    if context["overall"]["transactions"] == 0:
        return "There is no expense data yet."
    if not context["previous_complete_months"]:
        return ("Limited history: there are no previous months to learn spending patterns from, "
                "so the estimate relies only on this month's data.")
    if context["current_month"]["total_spent"] == 0:
        return "No spending is recorded for the current month yet, so the estimate relies on past months."
    return None


# --------------------------------------------------------------- features
def summarize(context, api_key=""):
    return _run("Write a 4-5 sentence spending behaviour summary: total so far this month, the highest "
                "category and one quick tip. No headings.", context, api_key)


def analyze(context, api_key=""):
    return _run(
        "Analyse these expenses. Use these markdown sections: **Spending behaviour summary**, "
        "**Highest spending category explained**, **Unusual or unnecessary spending** (point to specific "
        "transactions/categories in the data), **Where to reduce expenses**, **Better expense-management tips**.",
        context, api_key)


def estimate(context, api_key=""):
    note = history_note(context)
    if context["overall"]["transactions"] == 0:
        return False, "Add some expenses first - there is nothing to base an estimate on."
    task = ("Estimate the likely TOTAL expenses for the current month using month-to-date spending, daily "
            "average, days remaining, category spending and previous months. Sections: **Estimated monthly "
            "total** (a single figure plus a plausible range), **Expected category-wise expenses** (a small "
            "markdown table), **Comparison with budget**, **How this was estimated**, **Tips to control "
            "spending**. Start by labelling it 'AI-generated estimate - not a guaranteed prediction'."
            + (f" Mention this limitation: {note}" if note else ""))
    return _run(task, context, api_key)


def recommend(context, api_key=""):
    return _run(
        "Give personalised budget recommendations: **Recommended category-wise budget** (markdown table with "
        "category, suggested monthly limit in ₹, and current spending), **Categories to reduce**, **Ways to "
        "control unnecessary expenses**, **Keeping within the monthly budget**, **Practical saving strategies**. "
        "Use the user's income only if it is provided; if no budget or income is given, say so and base limits "
        "on actual spending.", context, api_key)


def chat(question, history, context, api_key=""):
    """Answer a chat question from the real data. history = [{'role','content'}, ...]."""
    if context["overall"]["transactions"] == 0:
        return True, ("I don't have any expense data for you yet. Add expenses (or load the demo data in "
                      "Data Manager) and I can answer questions about your spending.")
    past = [{"role": "user" if m["role"] == "user" else "model", "parts": [{"text": m["content"]}]}
            for m in (history or [])[-8:]]
    task = ("Answer the user's question using only the data above. Keep it short and simple.\n"
            f"USER QUESTION: {question}")
    return _run(task, context, api_key, history=past)
