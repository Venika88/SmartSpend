"""analyzer.py - data preprocessing and statistical analysis (Pandas + NumPy).
No machine learning is used anywhere: only descriptive statistics.
"""
import calendar
import re
from datetime import date, timedelta

import numpy as np
import pandas as pd

from expense_manager import CATEGORIES, COLUMNS, PAYMENT_METHODS, new_id

CLEAN_COLUMNS = COLUMNS + ["Month"]


def format_inr(x):
    """Format a number as Indian Rupees with lakh/crore grouping, e.g. ₹1,25,000.50."""
    x = float(x)
    whole, dec = f"{abs(x):.2f}".split(".")
    if len(whole) > 3:
        head = re.sub(r"(\d)(?=(\d\d)+$)", r"\1,", whole[:-3])
        whole = head + "," + whole[-3:]
    return f"{'-' if x < 0 else ''}₹{whole}.{dec}"


def empty_clean():
    df = pd.DataFrame({c: pd.Series(dtype="object") for c in CLEAN_COLUMNS})
    df["Date"] = pd.to_datetime(df["Date"])
    df["Amount"] = df["Amount"].astype(float)
    return df


# ------------------------------------------------------- A. preprocessing
def preprocess(raw):
    """Clean raw stored records. Returns (clean_df, report_dict)."""
    report = {"rows_in": int(len(raw)), "missing_filled": 0, "invalid_date_removed": 0,
              "invalid_amount_removed": 0, "duplicate_ids_removed": 0,
              "category_normalised": 0, "rows_out": 0}
    if raw is None or raw.empty:
        return empty_clean(), report
    df = raw.copy()
    for col in COLUMNS:
        if col not in df.columns:
            df[col] = "user" if col == "Source" else ""
        df[col] = df[col].fillna("").astype(str).str.strip()

    # 1. missing values -> sensible defaults (Date/Amount are handled below)
    for col, default in [("Description", "(no description)"), ("Payment Method", "Other"),
                         ("Source", "user")]:
        blank = df[col] == ""
        report["missing_filled"] += int(blank.sum())
        df.loc[blank, col] = default
    blank_id = df["ID"] == ""
    report["missing_filled"] += int(blank_id.sum())
    df.loc[blank_id, "ID"] = [new_id() for _ in range(int(blank_id.sum()))]

    # 2. unknown / blank category -> "Other" (case-insensitive match first)
    lookup = {c.lower(): c for c in CATEGORIES}
    fixed = df["Category"].str.lower().map(lookup).fillna("Other")
    report["category_normalised"] = int((fixed != df["Category"]).sum())
    df["Category"] = fixed
    pm_lookup = {p.lower(): p for p in PAYMENT_METHODS}
    df["Payment Method"] = df["Payment Method"].str.lower().map(pm_lookup).fillna("Other")

    # 3. dates -> datetime, drop invalid
    df["Date"] = pd.to_datetime(df["Date"], errors="coerce", format="mixed")
    bad = df["Date"].isna()
    report["invalid_date_removed"] = int(bad.sum())
    df = df[~bad]

    # 4. amounts -> numeric, drop invalid (NaN, inf, zero, negative)
    df["Amount"] = pd.to_numeric(df["Amount"], errors="coerce")
    bad = ~np.isfinite(df["Amount"]) | (df["Amount"] <= 0)
    report["invalid_amount_removed"] = int(bad.sum())
    df = df[~bad]

    # 5. duplicates: only repeated IDs are removed; identical-looking rows with
    #    different IDs are kept because two real purchases can look the same.
    dup = df["ID"].duplicated(keep="first")
    report["duplicate_ids_removed"] = int(dup.sum())
    df = df[~dup]

    df["Date"] = df["Date"].dt.normalize()
    df["Month"] = df["Date"].dt.strftime("%Y-%m")
    df = df.sort_values("Date", kind="stable").reset_index(drop=True)
    report["rows_out"] = int(len(df))
    return df[CLEAN_COLUMNS], report


# ----------------------------------------------------- C. statistics
def summary_stats(df):
    if df.empty:
        return dict(total=0.0, count=0, mean=0.0, median=0.0, max=0.0, min=0.0, std=0.0)
    a = df["Amount"]
    std = a.std(ddof=1) if len(a) > 1 else 0.0          # sample standard deviation
    return dict(total=float(a.sum()), count=int(len(a)), mean=float(a.mean()),
                median=float(a.median()), max=float(a.max()), min=float(a.min()),
                std=float(0.0 if pd.isna(std) else std))


def category_summary(df):
    cols = ["Category", "Total", "Count", "Average", "Percent"]
    if df.empty:
        return pd.DataFrame(columns=cols)
    g = df.groupby("Category")["Amount"].agg(Total="sum", Count="count", Average="mean").reset_index()
    g["Percent"] = g["Total"] / g["Total"].sum() * 100
    return g.sort_values("Total", ascending=False).reset_index(drop=True)[cols]


def daily_spending(df):
    """Total per day, with zero-spend days filled in so trends are continuous."""
    if df.empty:
        return pd.DataFrame(columns=["Date", "Amount"])
    s = df.groupby("Date")["Amount"].sum()
    s = s.reindex(pd.date_range(s.index.min(), s.index.max()), fill_value=0.0)
    return s.rename_axis("Date").reset_index()


def monthly_spending(df):
    """Monthly totals with month-over-month growth percentage."""
    if df.empty:
        return pd.DataFrame(columns=["Month", "Total", "Count", "Change_%"])
    g = df.groupby("Month")["Amount"].agg(Total="sum", Count="count")
    idx = pd.period_range(g.index.min(), g.index.max(), freq="M").astype(str)
    g = g.reindex(idx).fillna(0.0)
    g["Count"] = g["Count"].astype(int)
    g["Change_%"] = g["Total"].pct_change(fill_method=None).replace([np.inf, -np.inf], np.nan) * 100
    return g.rename_axis("Month").reset_index()


def high_expense_categories(cat_df, threshold=30.0):
    if cat_df.empty:
        return []
    return cat_df[cat_df["Percent"] >= threshold]["Category"].tolist()


# --------------------------------------------------- month helpers
def month_key(d):
    return d.strftime("%Y-%m")


def month_df(df, today=None, key=None):
    key = key or month_key(today or date.today())
    return df[df["Month"] == key]


def month_progress(today=None):
    today = today or date.today()
    dim = calendar.monthrange(today.year, today.month)[1]
    return {"days_in_month": dim, "days_elapsed": today.day, "days_remaining": dim - today.day}


def daily_average(df, today=None):
    """Average spend per day of the current month so far."""
    today = today or date.today()
    cur = month_df(df, today)
    return float(cur["Amount"].sum() / today.day) if not cur.empty else 0.0


def month_comparison(df, today=None):
    """Current month-to-date vs the SAME period of the previous month (like-for-like)."""
    today = today or date.today()
    prev_last = today.replace(day=1) - timedelta(days=1)
    cur_key, prev_key = month_key(today), month_key(prev_last)
    cur = df[df["Month"] == cur_key]
    prev = df[df["Month"] == prev_key]
    prev_same = prev[prev["Date"].dt.day <= today.day]
    cur_total, prev_same_total = float(cur["Amount"].sum()), float(prev_same["Amount"].sum())
    by_cat = {}
    for c in sorted(set(cur["Category"]) | set(prev_same["Category"])):
        cv = float(cur.loc[cur["Category"] == c, "Amount"].sum())
        pv = float(prev_same.loc[prev_same["Category"] == c, "Amount"].sum())
        by_cat[c] = {"current": cv, "previous": pv,
                     "change_pct": (cv - pv) / pv * 100 if pv > 0 else None}
    return {"current_month": cur_key, "previous_month": prev_key,
            "current_total": cur_total, "previous_full_total": float(prev["Amount"].sum()),
            "previous_same_period_total": prev_same_total,
            "has_current": not cur.empty, "has_previous": not prev.empty,
            "change_pct": (cur_total - prev_same_total) / prev_same_total * 100
            if prev_same_total > 0 else None,
            "by_category": by_cat}
