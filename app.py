"""app.py - SmartSpend main Streamlit application (navigation, pages, forms)."""
import html as _html
import random
from contextlib import contextmanager
import uuid
from datetime import date, datetime
from pathlib import Path

import pandas as pd
import streamlit as st

import ai_analyzer as ai
import analyzer as an
import charts
import expense_manager as em
import insights as ins
from analyzer import format_inr as inr

st.set_page_config(page_title="SmartSpend", page_icon="💸", layout="wide", initial_sidebar_state="expanded")
st.markdown(f"<style>{(Path(__file__).parent / 'assets' / 'styles.css').read_text(encoding='utf-8')}</style>",
            unsafe_allow_html=True)

PAGES = ["📊 Dashboard", "💳 Expenses", "📈 Analytics", "🎯 Budget",
         "💡 Insights", "🤖 AI Assistant", "📄 Reports", "👤 My Profile"]
AI_MOTIVATION_LINES = [
    "Small steps today create stronger financial habits tomorrow. 🌱",
    "Every thoughtful choice brings your goals a little closer. ✨",
    "You are building a brighter financial future, one decision at a time. ☀️",
    "Progress matters more than perfection—keep moving forward. 💪",
    "Your goals are worth the patience and care you give them. 🎯",
    "A mindful moment today can make tomorrow feel lighter. 🌼",
]


# ------------------------------------------------------------------ helpers
def html(s):
    st.markdown(s, unsafe_allow_html=True)


@contextmanager
def panel():
    """A white glossy card (styled in styles.css through the invisible marker)."""
    with st.container():
        html('<span class="cardmark"></span>')
        yield


def show_chart(fig, key):
    cfg = {"displayModeBar": False}
    try:
        st.plotly_chart(fig, use_container_width=True, key=key, config=cfg)
    except TypeError:                       # newest Streamlit versions
        st.plotly_chart(fig, width="stretch", key=key, config=cfg)


def show_table(df, **kw):
    try:
        st.dataframe(df, hide_index=True, use_container_width=True, **kw)
    except TypeError:
        st.dataframe(df, hide_index=True, width="stretch", **kw)


def flash(kind, msg):
    st.session_state["flash"] = (kind, msg)


def show_flash():
    item = st.session_state.pop("flash", None)
    if item:
        {"success": st.success, "error": st.error, "info": st.info, "warning": st.warning}[item[0]](item[1])


ACCENTS = {"💰": "a", "🗓️": "b", "📆": "c", "🔥": "d", "🎯": "e", "🧾": "b", "🧪": "c", "🗃️": "d", "✍️": "a"}


def card(label, value, sub="", icon="", tone=""):
    acc = ACCENTS.get(icon, "abcde"[sum(map(ord, icon)) % 5] if icon else "a")
    return (f'<div class="ss-card a-{acc} {tone}"><div class="ss-icon">{icon}</div><div class="ss-label">{label}</div>'
            f'<div class="ss-value">{value}</div><div class="ss-sub">{sub}</div></div>')


def header(title, sub):
    """Gradient page header with date and user chips."""
    user = _html.escape(st.session_state.get("user", ""))
    html(f'<div class="hero"><div><div class="hero-title">{title}</div><div class="hero-sub">{sub}</div></div>'
         f'<div><span class="chip">📅 {date.today():%d %b %Y}</span><span class="chip">👤 {user}</span></div></div>')


def progress_bar(pct):
    color = "#F43F5E" if pct > 100 else "#F59E0B" if pct > 80 else "linear-gradient(90deg,#22C55E,#38BDF8)"
    html(f'<div class="pbar"><div style="width:{min(pct, 100):.1f}%;background:{color}"></div></div>')


def display_df(df):
    out = df[["ID", "Date", "Category", "Description", "Amount", "Payment Method", "Source"]].copy()
    out["Date"] = out["Date"].dt.strftime("%d %b %Y")
    out["Source"] = out["Source"].map({"sample": "🧪 demo", "user": "✍️ you"}).fillna("✍️ you")
    return out


AMOUNT_CFG = {"Amount": st.column_config.NumberColumn("Amount", format="₹%.2f")}


def insight_cards(items):
    for it in items:
        html(f'<div class="insight {it["level"]}"><div class="ic">{it["icon"]}</div><div><b>{_html.escape(it["title"])}</b>'
             f'<span>{_html.escape(it["text"])}</span></div></div>')


def has_demo(df):
    return (not df.empty) and bool((df["Source"] == "sample").any())


def demo_banner(df):
    if has_demo(df):
        st.info("🧪 Your data includes **demonstration records**, marked 🧪 demo and kept separate from your records.")


def month_label(key):
    return datetime.strptime(key, "%Y-%m").strftime("%B %Y")


# -------------------------------------------------------------------- auth
def auth_page():
    _, mid, _ = st.columns([1, 1.3, 1])
    with mid:
        html('<div class="login-hero"><div class="logo">💸</div><h1>SmartSpend</h1>'
               '<p>Make every rupee count</p>'
             '<span class="chip">📊 Analytics</span><span class="chip">🎯 Budgets</span><span class="chip">✨ Gemini AI</span></div>')
        with panel():
            tab_in, tab_up = st.tabs(["Log in", "Create account"])
            with tab_in:
                with st.form("login_form"):
                    u = st.text_input("Username")
                    p = st.text_input("Password", type="password")
                    if st.form_submit_button("Log in", type="primary"):
                        if em.authenticate(u, p):
                            st.session_state.clear()
                            st.session_state["user"] = u.strip().lower()
                            st.rerun()
                        else:
                            st.error("Incorrect username or password.")
            with tab_up:
                with st.form("register_form"):
                    u = st.text_input("Choose a username", help="3-20 letters, numbers or underscore")
                    p1 = st.text_input("Choose a password", type="password", help="At least 6 characters")
                    p2 = st.text_input("Confirm password", type="password")
                    if st.form_submit_button("Create account", type="primary"):
                        if p1 != p2:
                            st.error("Passwords do not match.")
                        else:
                            ok, msg = em.register_user(u, p1)
                            (st.success if ok else st.error)(msg)


# ----------------------------------------------------------------- filters
def filter_panel(df, key):
    """Reusable filter bar. Returns the filtered dataframe."""
    with st.expander("🔎 Search, filter & sort", expanded=(key == "exp")):
        c1, c2 = st.columns([1.2, 1.8])
        search = c1.text_input("Search", key=f"{key}_q", placeholder="Description, category, payment...")
        cats = c2.multiselect("Category", em.CATEGORIES, key=f"{key}_cats")
        c3, c4, c5 = st.columns(3)
        use_dates = c3.checkbox("Filter by date", key=f"{key}_usedate")
        sort_by = c4.selectbox("Sort by", ["Date", "Amount"], key=f"{key}_sort")
        order = c5.selectbox("Order", ["Descending", "Ascending"], key=f"{key}_order")
        start = end = None
        if use_dates:
            lo = df["Date"].min().date() if not df.empty else date.today()
            d1, d2 = st.columns(2)
            start = d1.date_input("From", value=lo, key=f"{key}_from")
            end = d2.date_input("To", value=date.today(), key=f"{key}_to")
            if start > end:
                st.warning("'From' is after 'To' - no records can match.")
    return em.filter_expenses(df, search, cats, start, end, sort_by, order == "Ascending")


# --------------------------------------------------------------- dashboard
def page_dashboard(df, budget):
    today = date.today()
    header(f"Heyy, {_html.escape(display_name(st.session_state['user']))}",
           st.session_state.get("dashboard_motivation", AI_MOTIVATION_LINES[0]))
    demo_banner(df)
    cur = an.month_df(df, today)
    month_total = float(cur["Amount"].sum())
    stats = an.summary_stats(df)
    bs = ins.budget_status(month_total, budget["monthly_budget"])
    hi = df.loc[df["Amount"].idxmax()] if not df.empty else None
    remaining = inr(bs["remaining"]) if budget["monthly_budget"] > 0 else "Set budget"
    tone = {"over": "bad", "warn": "warn", "ok": "good", "none": ""}[bs["level"]]
    cols = st.columns(5)
    items = [("Total Expenses", inr(stats["total"]), f"{stats['count']} transactions", "💰", ""),
             ("This Month", inr(month_total), month_label(an.month_key(today)), "🗓️", ""),
             ("Daily Average", inr(an.daily_average(df, today)), "this month so far", "📆", ""),
             ("Highest Expense", inr(hi["Amount"]) if hi is not None else inr(0),
              _html.escape(str(hi["Description"]))[:28] if hi is not None else "no data", "🔥", ""),
             ("Remaining Budget", remaining, f"{bs['pct']:.0f}% used" if budget["monthly_budget"] > 0 else "no budget", "🎯", tone)]
    for col, it in zip(cols, items):
        col.markdown(card(*it), unsafe_allow_html=True)
    st.write("")
    left, right = st.columns([1.1, 1])
    with left:
        with panel():
            st.markdown('<div class="section-title">Budget utilisation</div>', unsafe_allow_html=True)
            if budget["monthly_budget"] > 0:
                progress_bar(bs["pct"])
                st.caption(f"{inr(month_total)} of {inr(budget['monthly_budget'])} - {bs['pct']:.1f}%")
                {"over": st.error, "warn": st.warning, "ok": st.success}[bs["level"]](bs["message"])
            else:
                st.info(bs["message"])
        with panel():
            st.markdown('<div class="section-title">Recent transactions</div>', unsafe_allow_html=True)
            if df.empty:
                st.caption("No transactions yet.")
            else:
                recent = em.filter_expenses(df, sort_by="Date", ascending=False).head(8)
                show_table(display_df(recent)[["Date", "Category", "Description", "Amount", "Source"]],
                           column_config=AMOUNT_CFG)
    with right:
        with panel():
            st.markdown(f'<div class="section-title">Spending by category - {month_label(an.month_key(today))}</div>',
                        unsafe_allow_html=True)
            show_chart(charts.pie_category(cur), "dash_pie")
            cs = an.category_summary(cur)
            if not cs.empty:
                st.caption(f"Highest category: **{cs.iloc[0].Category}** ({cs.iloc[0].Percent:.0f}%)")
    c1, c2 = st.columns(2)
    with c1:
        with panel():
            html('<span class="tag stat">📐 Rule-based insights</span>')
            insight_cards(ins.generate_insights(df, budget["monthly_budget"], today)[:5])
    with c2:
        with panel():
            html('<span class="tag ai">✨ Gemini AI summary</span>')
            if df.empty:
                st.caption("Add expenses to get an AI summary.")
            elif st.button("Generate AI spending summary", key="btn_summary"):
                with st.spinner("Asking Gemini..."):
                    ok, text = ai.summarize(ai.build_context(df, budget, today), st.session_state.get("tmp_key", ""))
                st.session_state["ai_summary"] = {"ok": ok, "text": text, "time": datetime.now()}
            res = st.session_state.get("ai_summary")
            if res:
                (st.markdown if res["ok"] else st.error)(res["text"])
                st.caption(f"Generated {res['time']:%H:%M} by Gemini from your calculated totals.")


# ---------------------------------------------------------------- expenses
def page_expenses(user, df):
    header("Expenses", "Add, search, edit and delete your transactions")
    show_flash()
    tab_add, tab_all, tab_edit = st.tabs(["➕ Add expense", "📋 All expenses", "✏️ Edit / Delete"])
    with tab_add:
        nonce = st.session_state.setdefault("add_nonce", uuid.uuid4().hex)
        with st.form(f"add_form_{nonce}"):
            c1, c2 = st.columns(2)
            d = c1.date_input("Date", value=date.today(), max_value=date.today(), key=f"ad_{nonce}")
            cat = c2.selectbox("Category", ["Select a category"] + em.CATEGORIES, key=f"ac_{nonce}")
            desc = st.text_input("Description", max_chars=100, key=f"ads_{nonce}")
            c3, c4 = st.columns(2)
            amt = c3.number_input("Amount (₹)", min_value=0.0, value=0.0, step=10.0, format="%.2f", key=f"aa_{nonce}")
            pm = c4.selectbox("Payment method", em.PAYMENT_METHODS, key=f"ap_{nonce}")
            submitted = st.form_submit_button("Add expense", type="primary")
        if submitted:
            done = st.session_state.setdefault("done_nonces", set())
            if nonce in done:                      # duplicate-submit guard
                st.info("That expense was already saved.")
            else:
                ok, msg = em.add_expense(user, d, cat, desc, amt, pm)
                if ok:
                    done.add(nonce)
                    st.session_state["add_nonce"] = uuid.uuid4().hex   # fresh blank form
                    flash("success", f"{msg} ({inr(amt)} - {cat})")
                    st.rerun()
                else:
                    st.error(msg)
    with tab_all:
        view = filter_panel(df, "exp")
        c1, c2 = st.columns(2)
        c1.markdown(card("Matching records", str(len(view)), "after filters", "🧾"), unsafe_allow_html=True)
        c2.markdown(card("Total of matches", inr(view["Amount"].sum()), "after filters", "💰"), unsafe_allow_html=True)
        st.write("")
        if view.empty:
            st.info("No expenses match. Add an expense or adjust the filters.")
        else:
            show_table(display_df(view), column_config=AMOUNT_CFG)
    with tab_edit:
        if df.empty:
            st.info("There are no expenses to edit yet.")
            return
        ordered = df.sort_values("Date", ascending=False)
        labels = {r.ID: f"{r.Date:%d %b %Y} - {r.Description} - {inr(r.Amount)}" for r in ordered.itertuples()}
        eid = st.selectbox("Choose an expense", list(labels), format_func=labels.get, key="edit_pick")
        row = df[df["ID"] == eid].iloc[0]
        with st.form(f"edit_form_{eid}"):
            c1, c2 = st.columns(2)
            d = c1.date_input("Date", value=row["Date"].date(), max_value=date.today())
            cat = c2.selectbox("Category", em.CATEGORIES, index=em.CATEGORIES.index(row["Category"]))
            desc = st.text_input("Description", value=row["Description"], max_chars=100)
            c3, c4 = st.columns(2)
            amt = c3.number_input("Amount (₹)", min_value=0.0, value=float(row["Amount"]), step=10.0, format="%.2f")
            pm = c4.selectbox("Payment method", em.PAYMENT_METHODS, index=em.PAYMENT_METHODS.index(row["Payment Method"]))
            save = st.form_submit_button("Save changes", type="primary")
        if save:
            ok, msg = em.edit_expense(user, eid, d, cat, desc, amt, pm)
            if ok:
                flash("success", msg)
                st.rerun()
            st.error(msg)
        st.divider()
        confirm = st.checkbox("I want to permanently delete this expense", key=f"del_ok_{eid}")
        if st.button("🗑️ Delete expense", disabled=not confirm, key=f"del_{eid}"):
            ok, msg = em.delete_expense(user, eid)
            flash("success" if ok else "error", msg)
            st.rerun()


# --------------------------------------------------------------- analytics
def page_analytics(df, budget):
    header("Analytics", "Statistical analysis of your spending (Pandas + NumPy, no machine learning)")
    demo_banner(df)
    view = filter_panel(df, "ana")
    if df.empty:
        st.info("No data yet - add expenses to see analytics.")
    elif view.empty:
        st.warning("No records match the current filters.")
    t1, t2, t3 = st.tabs(["📊 Categories", "📅 Trends", "🧮 Statistics"])
    with t1:
        a, b = st.columns(2)
        with a, panel():
            st.markdown('<div class="section-title">Expense distribution</div>', unsafe_allow_html=True)
            show_chart(charts.pie_category(view), "an_pie")
        with b, panel():
            st.markdown('<div class="section-title">Category-wise spending</div>', unsafe_allow_html=True)
            show_chart(charts.bar_category(view), "an_bar")
        cs = an.category_summary(view)
        if not cs.empty:
            high = an.high_expense_categories(cs)
            if high:
                st.warning("High-expense categories (30%+ of spending): " + ", ".join(high))
            show_table(cs.round(2), column_config={
                "Total": st.column_config.NumberColumn(format="₹%.2f"),
                "Average": st.column_config.NumberColumn(format="₹%.2f"),
                "Percent": st.column_config.NumberColumn("Share %", format="%.1f%%")})
    with t2:
        with panel():
            st.markdown('<div class="section-title">Daily spending trend</div>', unsafe_allow_html=True)
            show_chart(charts.line_daily(view), "an_daily")
        a, b = st.columns(2)
        with a, panel():
            st.markdown('<div class="section-title">Monthly spending trend</div>', unsafe_allow_html=True)
            show_chart(charts.line_monthly(view), "an_mline")
        with b, panel():
            st.markdown('<div class="section-title">Monthly comparison</div>', unsafe_allow_html=True)
            show_chart(charts.bar_monthly(view, budget["monthly_budget"]), "an_mbar")
        ms = an.monthly_spending(view)
        if not ms.empty:
            show_table(ms.round(2), column_config={
                "Total": st.column_config.NumberColumn(format="₹%.2f"),
                "Change_%": st.column_config.NumberColumn("Change vs prev month", format="%.1f%%")})
    with t3:
        s = an.summary_stats(view)
        cols = st.columns(5)
        for col, (lab, val, ic) in zip(cols, [("Mean", inr(s["mean"]), "➗"), ("Median", inr(s["median"]), "📐"),
                                              ("Maximum", inr(s["max"]), "⬆️"), ("Minimum", inr(s["min"]), "⬇️"),
                                              ("Std. deviation", inr(s["std"]), "📏")]):
            col.markdown(card(lab, val, "per transaction", ic), unsafe_allow_html=True)
        with st.expander("🧹 Data preprocessing report (all stored records)"):
            raw, _ = em.load_expenses(st.session_state["user"])
            _, rep = an.preprocess(raw)
            st.json(rep)
        st.caption("Method: descriptive statistics (mean, median, sample standard deviation, percentage share, "
                   "month-over-month growth). No predictive model is trained.")


# ------------------------------------------------------------------ budget
def page_budget(user, df, budget):
    header("Budget", "Set a monthly budget and track it")
    show_flash()
    c1, c2 = st.columns([1, 1.2])
    with c1, panel():
        with st.form("budget_form"):
            b = st.number_input("Monthly budget (₹)", min_value=0.0, value=float(budget["monthly_budget"]), step=500.0, format="%.2f")
            i = st.number_input("Monthly income (₹, optional)", min_value=0.0, value=float(budget["monthly_income"]), step=500.0,
                                format="%.2f", help="Voluntary. Only used for AI budget recommendations.")
            if st.form_submit_button("Save budget", type="primary"):
                ok, msg = em.save_budget(user, b, i)
                flash("success" if ok else "error", msg)
                st.rerun()
    cur = an.month_df(df, date.today())
    spent = float(cur["Amount"].sum())
    bs = ins.budget_status(spent, budget["monthly_budget"])
    with c2, panel():
        st.markdown(f'<div class="section-title">{month_label(an.month_key(date.today()))}</div>', unsafe_allow_html=True)
        if budget["monthly_budget"] <= 0:
            st.info(bs["message"])
        else:
            progress_bar(bs["pct"])
            m = st.columns(3)
            m[0].metric("Spent", inr(spent))
            m[1].metric("Remaining", inr(bs["remaining"]))
            m[2].metric("Utilisation", f"{bs['pct']:.1f}%")
            {"over": st.error, "warn": st.warning, "ok": st.success}[bs["level"]](bs["message"])


# ---------------------------------------------------------------- insights
def page_insights(df, budget):
    header("Smart Insights", "Rule-based analysis generated from your actual data")
    demo_banner(df)
    html('<span class="tag stat">📐 Statistical / rule-based - not AI generated</span>')
    insight_cards(ins.generate_insights(df, budget["monthly_budget"]))
    comp = an.month_comparison(df)
    if comp["has_current"] and comp["by_category"]:
        st.markdown('<div class="section-title">Category change vs same period last month</div>', unsafe_allow_html=True)
        rows = [{"Category": c, "This month": v["current"], "Last month (same days)": v["previous"],
                 "Change %": v["change_pct"]} for c, v in comp["by_category"].items()]
        show_table(pd.DataFrame(rows), column_config={
            "This month": st.column_config.NumberColumn(format="₹%.2f"),
            "Last month (same days)": st.column_config.NumberColumn(format="₹%.2f"),
            "Change %": st.column_config.NumberColumn(format="%.1f%%")})


# ------------------------------------------------------------ AI assistant
def ai_block(state_key, label, func, ctx, note=None):
    if note:
        st.warning(note)
    if st.button(label, key=f"btn_{state_key}", type="primary"):
        with st.spinner("Gemini is working on your data..."):
            ok, text = func(ctx, st.session_state.get("tmp_key", ""))
        st.session_state[state_key] = {"ok": ok, "text": text, "time": datetime.now()}
    res = st.session_state.get(state_key)
    if res:
        with panel():
            html('<span class="tag ai">✨ Generated by Gemini AI</span>')
            (st.markdown if res["ok"] else st.error)(res["text"])
            if res["ok"]:
                st.caption(f"Generated {res['time']:%d %b %H:%M}. AI output can contain mistakes - verify important numbers.")


def page_ai(df, budget):
    header("AI Assistant", st.session_state.get("ai_motivation", AI_MOTIVATION_LINES[0]))
    demo_banner(df)
    ctx = ai.build_context(df, budget)
    t1, t2, t3, t4 = st.tabs(["🔍 Expense analysis", "📈 Monthly estimate", "💡 Budget recommendations", "💬 Chatbot"])
    with t1:
        if df.empty:
            st.info("Add expenses first.")
        else:
            ai_block("ai_analysis", "Analyse my expenses", ai.analyze, ctx)
    with t2:
        if df.empty:
            st.info("Add expenses first.")
        else:
            prog = ctx["current_month"]
            m = st.columns(3)
            m[0].metric("Spent this month", inr(prog["total_spent"]))
            m[1].metric("Days remaining", prog["days_remaining"])
            m[2].metric("Simple statistical projection", inr(ctx["statistical_projection_for_reference"]),
                        help="daily average x days in month - a plain calculation, not AI")
            st.caption("The Gemini estimate below is an AI-generated estimate, not a guaranteed prediction.")
            ai_block("ai_estimate", "Estimate this month's expenses with Gemini", ai.estimate, ctx, ai.history_note(ctx))
    with t3:
        if df.empty:
            st.info("Add expenses first.")
        else:
            if budget["monthly_budget"] <= 0:
                st.caption("Tip: set a monthly budget (and optionally income) on the Budget page for sharper advice.")
            ai_block("ai_recs", "Generate budget recommendations", ai.recommend, ctx)
    with t4:
        chat = st.session_state.setdefault("chat", [])
        quick = ["How much did I spend this month?", "Which category should I control?", "Give me suggestions to save money."]
        qc = st.columns(len(quick))
        pending = None
        for col, q in zip(qc, quick):
            if col.button(q, key=f"q_{q}"):
                pending = q
        if st.button("Clear chat", key="clear_chat"):
            st.session_state["chat"] = []
            st.rerun()
        for m in chat:
            with st.chat_message(m["role"]):
                st.markdown(m["content"])
        with st.form("chat_form", clear_on_submit=True):
            q = st.text_input("Ask about your expenses", placeholder="e.g. Compare this month with last month")
            sent = st.form_submit_button("Send", type="primary")
        prompt = (q or "").strip() if sent else None
        prompt = prompt or pending
        if prompt:
            with st.chat_message("user"):
                st.markdown(prompt)
            with st.spinner("Thinking..."):
                ok, reply = ai.chat(prompt, chat, ctx, st.session_state.get("tmp_key", ""))
            chat.append({"role": "user", "content": prompt})
            if ok:
                chat.append({"role": "assistant", "content": reply})
            with st.chat_message("assistant"):
                (st.markdown if ok else st.error)(reply)


# ----------------------------------------------------------------- reports
def page_reports(df):
    header("Reports & Export", "Download your data and view summaries")
    demo_banner(df)
    view = filter_panel(df, "rep")

    def to_csv(d):
        out = d.drop(columns=["Month"], errors="ignore").copy()
        out["Date"] = pd.to_datetime(out["Date"]).dt.strftime("%Y-%m-%d")
        return out.to_csv(index=False).encode("utf-8")

    c1, c2 = st.columns(2)
    c1.download_button(f"⬇️ Download all expenses ({len(df)})", to_csv(df), "smartspend_all_expenses.csv",
                       "text/csv", disabled=df.empty)
    c2.download_button(f"⬇️ Download filtered expenses ({len(view)})", to_csv(view), "smartspend_filtered_expenses.csv",
                       "text/csv", disabled=view.empty)
    if view.empty:
        st.info("Nothing to report for the current selection.")
        return
    t1, t2, t3, t4 = st.tabs(["Monthly summary", "Category summary", "Statistics", "Month comparison"])
    with t1:
        show_table(an.monthly_spending(view).round(2), column_config={"Total": st.column_config.NumberColumn(format="₹%.2f")})
    with t2:
        show_table(an.category_summary(view).round(2), column_config={"Total": st.column_config.NumberColumn(format="₹%.2f")})
    with t3:
        s = an.summary_stats(view)
        show_table(pd.DataFrame({"Statistic": ["Transactions", "Total", "Mean", "Median", "Maximum", "Minimum", "Std. deviation"],
                                 "Value": [s["count"], inr(s["total"]), inr(s["mean"]), inr(s["median"]), inr(s["max"]),
                                           inr(s["min"]), inr(s["std"])]}))
    with t4:
        ms = an.monthly_spending(view)
        if len(ms) < 2:
            st.info("At least two months of data are needed for a comparison.")
        else:
            show_table(ms.round(2), column_config={"Total": st.column_config.NumberColumn(format="₹%.2f"),
                                                   "Change_%": st.column_config.NumberColumn("Change vs previous", format="%.1f%%")})
            show_chart(charts.bar_monthly(view), "rep_mbar")


# ----------------------------------------------------------------- profile
def display_name(user):
    return em.get_profile(user)["full_name"] or user.title()


def do_logout():
    st.session_state.clear()
    st.rerun()


def page_profile(user, df):
    prof = em.get_profile(user)
    header("My Profile", "Edit your details, change your password or log out")
    show_flash()
    left, right = st.columns([1, 1.7])
    with left, panel():
        name = display_name(user)
        since = prof["created"][:10] if prof["created"] else "-"
        html(f'<div style="text-align:center"><div class="avatar big">{_html.escape(name[0].upper())}</div>'
             f'<div class="prof-name">{_html.escape(name)}</div><div class="brand-sub">@{_html.escape(user)}</div></div>')
        rows = [("✉️ Email", prof["email"] or "Not added"), ("📅 Member since", since),
                ("🧾 Expenses", str(len(df))), ("📝 About", prof["about"] or "Not added")]
        for label, value in rows:
            html(f'<div class="prof-row"><span>{label}</span><b>{_html.escape(value)}</b></div>')
        st.write("")
        if st.button("🚪 Log out", key="logout_profile", type="primary"):
            do_logout()
    with right, panel():
        t1, t2 = st.tabs(["✏️ Edit profile", "🔒 Change password"])
        with t1:
            with st.form("profile_form"):
                st.text_input("Username", value=user, disabled=True, help="Your username cannot be changed.")
                full = st.text_input("Full name", value=prof["full_name"], max_chars=50)
                mail = st.text_input("Email", value=prof["email"])
                about = st.text_area("About you", value=prof["about"], max_chars=200, height=100)
                if st.form_submit_button("Save profile", type="primary"):
                    ok, msg = em.update_profile(user, full, mail, about)
                    if ok:
                        flash("success", msg)
                        st.rerun()
                    st.error(msg)
        with t2:
            with st.form("password_form"):
                cur = st.text_input("Current password", type="password")
                new = st.text_input("New password", type="password", help="At least 6 characters")
                new2 = st.text_input("Confirm new password", type="password")
                if st.form_submit_button("Change password", type="primary"):
                    if new != new2:
                        st.error("New passwords do not match.")
                    else:
                        ok, msg = em.change_password(user, cur, new)
                        if ok:
                            flash("success", msg)
                            st.rerun()
                        st.error(msg)


# -------------------------------------------------------------------- main
def main():
    user = st.session_state.get("user")
    if not user:
        auth_page()
        return
    raw, warning = em.load_expenses(user)
    df, _ = an.preprocess(raw)
    budget = em.load_budget(user)
    with st.sidebar:
        html('<div class="logo-row"><div class="logo">💸</div><div><div class="brand">SmartSpend</div>'
               '<div class="brand-sub">Make every rupee count</div></div></div>')
        html('<div class="side-label">MENU</div>')
        page = st.radio("Navigation", PAGES, label_visibility="collapsed", key="nav")
        previous_page = st.session_state.get("_last_page")
        if page in (PAGES[0], PAGES[5]) and previous_page != page:
            motivation_key = "dashboard_motivation" if page == PAGES[0] else "ai_motivation"
            previous_line = st.session_state.get(motivation_key)
            choices = [line for line in AI_MOTIVATION_LINES if line != previous_line]
            st.session_state[motivation_key] = random.choice(choices or AI_MOTIVATION_LINES)
        st.session_state["_last_page"] = page
        html('<div class="side-label">ACCOUNT</div>')
        html(f'<div class="user-chip"><div class="avatar">{_html.escape(user[0].upper())}</div><div>'
             f'<div class="user-name">{_html.escape(display_name(user))}</div><div class="brand-sub">Signed in</div></div></div>')
        st.write("")
        if st.button("Log out"):
            do_logout()
    if warning:
        st.warning(warning)
    if page == PAGES[0]:
        page_dashboard(df, budget)
    elif page == PAGES[1]:
        page_expenses(user, df)
    elif page == PAGES[2]:
        page_analytics(df, budget)
    elif page == PAGES[3]:
        page_budget(user, df, budget)
    elif page == PAGES[4]:
        page_insights(df, budget)
    elif page == PAGES[5]:
        page_ai(df, budget)
    elif page == PAGES[6]:
        page_reports(df)
    else:
        page_profile(user, df)


main()
