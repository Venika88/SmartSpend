"""expense_manager.py - user accounts, per-user CSV/JSON storage and expense CRUD.

Each user gets their own folder: data/<username>/expenses.csv and budget.json.
The root-level expenses.csv / budget.json are templates copied for new users.
Expenses are stored as raw text; analyzer.preprocess() cleans them for analysis.
"""
import hashlib
import hmac
import json
import math
import re
import secrets
import shutil
import uuid
from datetime import date, datetime
from pathlib import Path

import pandas as pd

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
USERS_FILE = BASE_DIR / "users.json"
SAMPLE_FILE = BASE_DIR / "sample_data" / "sample_expenses.csv"
TEMPLATE_EXPENSES = BASE_DIR / "expenses.csv"
TEMPLATE_BUDGET = BASE_DIR / "budget.json"

CATEGORIES = ["Food", "Transportation", "Education", "Shopping",
              "Entertainment", "Healthcare", "Bills", "Other"]
PAYMENT_METHODS = ["Cash", "UPI", "Debit Card", "Credit Card", "Other"]
COLUMNS = ["ID", "Date", "Category", "Description", "Amount", "Payment Method", "Source"]
DEFAULT_BUDGET = {"monthly_budget": 0.0, "monthly_income": 0.0}
USERNAME_RE = re.compile(r"^[a-z0-9_]{3,20}$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


# ----------------------------------------------------------------- helpers
def _read_json(path, default):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return default


def _write_json(path, data):
    Path(path).write_text(json.dumps(data, indent=2), encoding="utf-8")


def empty_frame():
    return pd.DataFrame({c: pd.Series(dtype="object") for c in COLUMNS})


def new_id(prefix="E"):
    return prefix + uuid.uuid4().hex[:7].upper()


# ------------------------------------------------------------ user accounts
def _hash_password(password, salt_hex):
    # PBKDF2-HMAC-SHA256 with a per-user random salt (never store plain text)
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"),
                               bytes.fromhex(salt_hex), 200_000).hex()


def _load_users():
    users = _read_json(USERS_FILE, {})
    return users if isinstance(users, dict) else {}


def register_user(username, password):
    username = (username or "").strip().lower()
    if not USERNAME_RE.match(username):
        return False, "Username must be 3-20 characters: letters, numbers or underscore."
    if len(password or "") < 6:
        return False, "Password must be at least 6 characters."
    users = _load_users()
    if username in users:
        return False, "That username is already taken."
    salt = secrets.token_hex(16)
    users[username] = {"salt": salt, "hash": _hash_password(password, salt),
                       "created": datetime.now().isoformat(timespec="seconds")}
    _write_json(USERS_FILE, users)
    ensure_user_files(username)
    return True, "Account created. You can log in now."


def authenticate(username, password):
    username = (username or "").strip().lower()
    record = _load_users().get(username)
    if not record or not password:
        return False
    try:
        candidate = _hash_password(password, record["salt"])
    except (KeyError, ValueError):
        return False
    return hmac.compare_digest(candidate, record.get("hash", ""))


def get_profile(username):
    rec = _load_users().get(username, {})
    p = rec.get("profile") if isinstance(rec.get("profile"), dict) else {}
    return {"full_name": p.get("full_name", ""), "email": p.get("email", ""),
            "about": p.get("about", ""), "created": rec.get("created", "")}


def update_profile(username, full_name, email, about):
    full_name, email, about = (full_name or "").strip(), (email or "").strip(), (about or "").strip()
    if len(full_name) > 50:
        return False, "Name must be 50 characters or fewer."
    if email and not EMAIL_RE.match(email):
        return False, "Please enter a valid email address."
    if len(about) > 200:
        return False, "About must be 200 characters or fewer."
    users = _load_users()
    if username not in users:
        return False, "Account not found."
    users[username]["profile"] = {"full_name": full_name, "email": email, "about": about}
    _write_json(USERS_FILE, users)
    return True, "Profile updated."


def change_password(username, current, new):
    if not authenticate(username, current):
        return False, "Current password is incorrect."
    if len(new or "") < 6:
        return False, "New password must be at least 6 characters."
    if new == current:
        return False, "New password must be different from the current one."
    users = _load_users()
    salt = secrets.token_hex(16)
    users[username]["salt"], users[username]["hash"] = salt, _hash_password(new, salt)
    _write_json(USERS_FILE, users)
    return True, "Password changed."


# ------------------------------------------------------------ user storage
def user_dir(username):
    if not USERNAME_RE.match(username or ""):
        raise ValueError("Invalid username")
    folder = DATA_DIR / username
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def ensure_user_files(username):
    folder = user_dir(username)
    exp, bud = folder / "expenses.csv", folder / "budget.json"
    if not exp.exists():
        if TEMPLATE_EXPENSES.exists():
            shutil.copy(TEMPLATE_EXPENSES, exp)
        else:
            empty_frame().to_csv(exp, index=False)
    if not bud.exists():
        if TEMPLATE_BUDGET.exists():
            shutil.copy(TEMPLATE_BUDGET, bud)
        else:
            _write_json(bud, DEFAULT_BUDGET)


def load_expenses(username):
    """Return (raw_dataframe, warning_or_None). Corrupted files are backed up and reset."""
    ensure_user_files(username)
    path = user_dir(username) / "expenses.csv"
    try:
        df = pd.read_csv(path, dtype=str, keep_default_na=False)
        if "Source" not in df.columns:
            df["Source"] = "user"
        missing = [c for c in COLUMNS if c not in df.columns]
        if missing:
            raise ValueError(f"missing columns {missing}")
        return df[COLUMNS].copy(), None
    except Exception:
        try:
            shutil.copy(path, path.with_suffix(".corrupt.csv"))
        except OSError:
            pass
        empty_frame().to_csv(path, index=False)
        return empty_frame(), ("Your expense file could not be read, so a fresh one was created "
                               "(the old file was kept as expenses.corrupt.csv).")


def save_expenses(username, df):
    out = df.copy()
    for col in COLUMNS:
        if col not in out.columns:
            out[col] = ""
    out = out[COLUMNS]
    out["Date"] = pd.to_datetime(out["Date"], errors="coerce").dt.strftime("%Y-%m-%d").fillna("")
    out.to_csv(user_dir(username) / "expenses.csv", index=False)


# -------------------------------------------------------------- validation
def validate_expense(expense_date, category, description, amount, method):
    """Return an error message, or None when the input is valid."""
    try:
        amount = float(amount)
    except (TypeError, ValueError):
        return "Amount must be a number."
    if not math.isfinite(amount) or amount <= 0:
        return "Amount must be greater than zero."
    ts = pd.to_datetime(expense_date, errors="coerce")
    if pd.isna(ts):
        return "Please enter a valid date."
    if ts.date() > date.today():
        return "Date cannot be in the future."
    if category not in CATEGORIES:
        return "Please select a category."
    if not (description or "").strip():
        return "Description cannot be empty."
    if len(description.strip()) > 100:
        return "Description must be 100 characters or fewer."
    if method not in PAYMENT_METHODS:
        return "Please select a payment method."
    return None


# -------------------------------------------------------------------- CRUD
def add_expense(username, expense_date, category, description, amount, method, source="user"):
    err = validate_expense(expense_date, category, description, amount, method)
    if err:
        return False, err
    df, _ = load_expenses(username)
    row = {"ID": new_id(), "Date": pd.to_datetime(expense_date).strftime("%Y-%m-%d"),
           "Category": category, "Description": description.strip(),
           "Amount": f"{float(amount):.2f}", "Payment Method": method, "Source": source}
    save_expenses(username, pd.concat([df, pd.DataFrame([row])], ignore_index=True))
    return True, "Expense added successfully."


def edit_expense(username, expense_id, expense_date, category, description, amount, method):
    err = validate_expense(expense_date, category, description, amount, method)
    if err:
        return False, err
    df, _ = load_expenses(username)
    mask = df["ID"] == expense_id
    if not mask.any():
        return False, "Expense not found."
    df.loc[mask, ["Date", "Category", "Description", "Amount", "Payment Method"]] = [
        pd.to_datetime(expense_date).strftime("%Y-%m-%d"), category,
        description.strip(), f"{float(amount):.2f}", method]
    save_expenses(username, df)
    return True, "Expense updated."


def delete_expense(username, expense_id):
    df, _ = load_expenses(username)
    keep = df[df["ID"] != expense_id]
    if len(keep) == len(df):
        return False, "Expense not found."
    save_expenses(username, keep)
    return True, "Expense deleted."


def filter_expenses(df, search="", categories=None, start=None, end=None,
                    sort_by="Date", ascending=False):
    """Filter/sort a CLEANED dataframe (Date is datetime, Amount is float)."""
    out = df.copy()
    if out.empty:
        return out
    if (search or "").strip():
        q = search.strip().lower()
        hay = (out["Description"] + " " + out["Category"] + " "
               + out["Payment Method"] + " " + out["ID"]).str.lower()
        out = out[hay.str.contains(q, regex=False)]
    if categories:
        out = out[out["Category"].isin(categories)]
    if start is not None:
        out = out[out["Date"] >= pd.Timestamp(start)]
    if end is not None:
        out = out[out["Date"] <= pd.Timestamp(end)]
    other = "Amount" if sort_by == "Date" else "Date"
    return out.sort_values([sort_by, other], ascending=ascending, kind="stable").reset_index(drop=True)


# ------------------------------------------------------------- sample data
def load_sample(username):
    """Add demo rows (tagged Source='sample'). Dates are shifted so the newest is today."""
    sample = pd.read_csv(SAMPLE_FILE, dtype=str, keep_default_na=False)
    dates = pd.to_datetime(sample["Date"])
    sample["Date"] = (dates + (pd.Timestamp(date.today()) - dates.max())).dt.strftime("%Y-%m-%d")
    sample["ID"] = [new_id("S") for _ in range(len(sample))]
    sample["Source"] = "sample"
    df, _ = load_expenses(username)
    df = df[df["Source"] != "sample"]          # never load the demo twice
    save_expenses(username, pd.concat([df, sample[COLUMNS]], ignore_index=True))
    return len(sample)


def reset_sample(username):
    """Remove only demonstration rows; user-entered records are untouched."""
    df, _ = load_expenses(username)
    keep = df[df["Source"] != "sample"]
    save_expenses(username, keep)
    return len(df) - len(keep)


def clear_all(username):
    df, _ = load_expenses(username)
    save_expenses(username, empty_frame())
    return len(df)


# ------------------------------------------------------------------ budget
def load_budget(username):
    ensure_user_files(username)
    data = _read_json(user_dir(username) / "budget.json", {})
    out = dict(DEFAULT_BUDGET)
    if isinstance(data, dict):
        for key in out:
            try:
                value = float(data.get(key, 0))
                out[key] = value if math.isfinite(value) and value >= 0 else 0.0
            except (TypeError, ValueError):
                pass
    return out


def save_budget(username, monthly_budget, monthly_income=0.0):
    try:
        b, i = float(monthly_budget), float(monthly_income or 0)
    except (TypeError, ValueError):
        return False, "Budget and income must be numbers."
    if not (math.isfinite(b) and math.isfinite(i)) or b < 0 or i < 0:
        return False, "Budget and income cannot be negative."
    _write_json(user_dir(username) / "budget.json", {"monthly_budget": b, "monthly_income": i})
    return True, "Budget saved."
