"""insights.py - rule-based financial insights (no AI, no ML): plain if/else rules over statistics."""
from datetime import date

import analyzer as an
from analyzer import format_inr as inr


def budget_status(spent, budget):
    """Classify budget usage: none / ok / warn (>80%) / over (>100%)."""
    if budget <= 0:
        return {"level": "none", "pct": 0.0, "remaining": 0.0,
                "message": "No monthly budget set yet. Set one on the Budget page."}
    pct, remaining = spent / budget * 100, budget - spent
    if pct > 100:
        level, msg = "over", f"Budget exceeded! You are {inr(-remaining)} over your {inr(budget)} budget."
    elif pct > 80:
        level, msg = "warn", f"Your current spending is approaching your monthly budget limit ({pct:.0f}% used)."
    else:
        level, msg = "ok", f"You are on track: {pct:.0f}% of your budget used, {inr(remaining)} left."
    return {"level": level, "pct": pct, "remaining": remaining, "message": msg}


def _item(icon, title, text, level="info"):
    return {"icon": icon, "title": title, "text": text, "level": level}


def generate_insights(df, budget_amount, today=None):
    today = today or date.today()
    if df.empty:
        return [_item("📭", "No data yet", "Add expenses or load demo data to see insights.")]
    out = []
    cur = an.month_df(df, today)
    scope_df, scope = (cur, "this month") if not cur.empty else (df, "overall")
    cats = an.category_summary(scope_df)
    top = cats.iloc[0]
    out.append(_item("🏆", "Highest spending category",
                     f"{top.Category} is your highest category {scope}: {inr(top.Total)} "
                     f"({top.Percent:.0f}% of spending).", "info"))
    if top.Percent >= 40:
        out.append(_item("🍽️", "Concentrated spending",
                         f"You spent {top.Percent:.0f}% of your {scope} expenses on {top.Category.lower()}. "
                         f"Consider setting a separate {top.Category.lower()} budget.", "warn"))
    if len(cats) > 1:
        low = cats.iloc[-1]
        out.append(_item("🌱", "Lowest spending category",
                         f"{low.Category} is your lowest category {scope}: {inr(low.Total)} "
                         f"({low.Percent:.0f}%).", "good"))
        share = cats.head(3)["Percent"].sum()
        names = ", ".join(cats.head(3)["Category"])
        out.append(_item("📊", "Biggest contributors",
                         f"{names} together make up {share:.0f}% of your {scope} expenses.", "info"))
    big = scope_df.loc[scope_df["Amount"].idxmax()]
    out.append(_item("💸", "Most expensive transaction",
                     f"{big.Description} ({big.Category}) on {big.Date:%d %b %Y}: {inr(big.Amount)}.", "info"))
    if not cur.empty:
        out.append(_item("📅", "Average daily spending",
                         f"You are spending about {inr(an.daily_average(df, today))} per day this month.", "info"))
    else:
        span = (df["Date"].max() - df["Date"].min()).days + 1
        out.append(_item("📅", "Average daily spending",
                         f"Across your records you spent about {inr(df['Amount'].sum() / span)} per day.", "info"))

    comp = an.month_comparison(df, today)
    if not comp["has_current"]:
        out.append(_item("🔎", "Month comparison", "No spending recorded this month yet, so no comparison is possible."))
    elif comp["change_pct"] is None:
        out.append(_item("🔎", "Month comparison",
                         "Not enough history to compare with the previous month "
                         "(no spending recorded in the same period last month)."))
    else:
        c = comp["change_pct"]
        word = "higher" if c > 0 else "lower"
        out.append(_item("📈" if c > 0 else "📉", "Compared with last month",
                         f"Your spending so far is {abs(c):.0f}% {word} than the same period last month "
                         f"({inr(comp['current_total'])} vs {inr(comp['previous_same_period_total'])}).",
                         "warn" if c > 20 else "good" if c < 0 else "info"))
        for cat, v in comp["by_category"].items():
            if v["change_pct"] is not None and v["change_pct"] >= 20 and v["current"] > v["previous"]:
                out.append(_item("⚠️", f"{cat} is rising",
                                 f"Your {cat.lower()} expenses increased by {v['change_pct']:.0f}% compared "
                                 f"with the same period last month.", "warn"))
    bs = budget_status(float(cur["Amount"].sum()), budget_amount)
    lvl = {"over": "bad", "warn": "warn", "ok": "good", "none": "info"}[bs["level"]]
    out.append(_item("🎯", "Budget check", bs["message"], lvl))
    return out
