from collections import defaultdict, Counter
import re
from datetime import date
import pandas as pd
from sqlalchemy import func, case
from models import Transaction


CATEGORY_KEYWORDS = {
    "Food": ["starbucks", "mcdonald", "kfc", "pizza", "restaurant", "uber eats", "swiggy", "zomato"],
    "Groceries": ["walmart", "target", "costco", "kroger", "aldi", "big bazaar"],
    "Travel": ["uber", "lyft", "ola", "airbnb", "airlines", "hotel", "booking.com"],
    "Shopping": ["amazon", "flipkart", "myntra", "best buy", "electronics", "store"],
    "Utilities": ["electric", "water", "gas", "internet", "broadband", "postpaid", "prepaid", "recharge"],
    "Entertainment": ["netflix", "spotify", "prime video", "hotstar", "movie"],
    "Rent": ["rent", "landlord"],
    "Salary": ["salary", "payroll", "credit salary"],
    "Fees": ["fee", "charge", "maintenance"],
}


def _infer_category(description: str, txn_type: str) -> str:
    text = (description or "").lower()
    # credit often salary/refund
    if txn_type == "credit":
        for cat in ["Salary"]:
            for kw in CATEGORY_KEYWORDS.get(cat, []):
                if kw in text:
                    return cat
        return "Income"
    for category, keywords in CATEGORY_KEYWORDS.items():
        for kw in keywords:
            if kw in text:
                return category
    return "Uncategorized"


def categorize_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    if "category" not in df.columns:
        df["category"] = df.apply(lambda r: _infer_category(r.get("description", ""), r.get("type", "debit")), axis=1)
    return df


def compute_summary(session, user_id=None):
    q = session.query(
        func.sum(case((Transaction.txn_type == 'debit', Transaction.amount), else_=0.0)).label('expenses'),
        func.sum(case((Transaction.txn_type == 'credit', Transaction.amount), else_=0.0)).label('income'),
    )
    count_q = session.query(func.count(Transaction.id))
    if user_id is not None:
        q = q.filter(Transaction.user_id == user_id)
        count_q = count_q.filter(Transaction.user_id == user_id)
    totals = q.one()
    expenses = float(totals.expenses or 0.0)
    income = float(totals.income or 0.0)
    count = count_q.scalar() or 0
    return {
        "income": income,
        "expenses": expenses,
        "net": income - expenses,
        "count": count,
    }


def compute_category_totals(session, user_id=None):
    q = session.query(Transaction.category, func.sum(Transaction.amount), Transaction.txn_type)
    if user_id is not None:
        q = q.filter(Transaction.user_id == user_id)
    rows = q.group_by(Transaction.category, Transaction.txn_type).all()
    out = defaultdict(lambda: {"debit": 0.0, "credit": 0.0})
    for category, total, txn_type in rows:
        out[category][txn_type] = float(total or 0.0)
    # Convert to list for plotting
    return [
        {"category": k, "debit": v["debit"], "credit": v["credit"]}
        for k, v in sorted(out.items(), key=lambda x: x[0])
    ]


def compute_monthly_trends(session, user_id=None):
    q = session.query(
        func.strftime('%Y-%m', Transaction.date),
        func.sum(case((Transaction.txn_type == 'debit', Transaction.amount), else_=0.0)),
        func.sum(case((Transaction.txn_type == 'credit', Transaction.amount), else_=0.0)),
    )
    if user_id is not None:
        q = q.filter(Transaction.user_id == user_id)
    rows = q.group_by(func.strftime('%Y-%m', Transaction.date)).order_by(func.strftime('%Y-%m', Transaction.date)).all()
    return [
        {"month": m, "expenses": float(e or 0.0), "income": float(i or 0.0)}
        for m, e, i in rows
    ]


def compute_recurring_payments(session, user_id=None, min_occurrences: int = 3):
    # Pull raw rows; normalize description to collapse variable IDs/UPI refs
    q = session.query(Transaction.description, Transaction.amount)
    if user_id is not None:
        q = q.filter(Transaction.user_id == user_id)
    rows = q.all()

    def normalize_description(text: str) -> str:
        t = (text or "").lower()
        # Remove long numeric/alpha ids (refs, upi ids, account fragments)
        t = re.sub(r"[a-z0-9]{6,}", " ", t)
        # Remove numbers groups and slashes like upi/xxxx/####
        t = re.sub(r"[\d#*/\\_-]+", " ", t)
        # Drop common noise tokens
        noise = ["upi", "imps", "neft", "rtgs", "ref", "txn", "transaction", "utr", "dr", "cr"]
        tokens = [w for w in re.split(r"\W+", t) if len(w) >= 3 and w not in noise]
        if not tokens:
            return (text or "").strip().lower()
        return " ".join(tokens[:6])  # keep first few tokens as the merchant key

    buckets = defaultdict(list)
    originals = defaultdict(Counter)
    for desc, amount in rows:
        key = normalize_description(desc)
        if not key:
            continue
        buckets[key].append(float(amount or 0.0))
        originals[key][(desc or "").strip()] += 1

    recurring = []
    for key, amounts in buckets.items():
        cnt = len(amounts)
        if cnt >= min_occurrences:
            total = float(sum(amounts))
            avg = float(total / cnt)
            # Use the most common original description as display text
            display = originals[key].most_common(1)[0][0] if originals[key] else key
            recurring.append({
                "description": display,
                "occurrences": cnt,
                "total": total,
                "avg": avg,
            })

    recurring.sort(key=lambda x: (x["occurrences"], x["total"]), reverse=True)
    return recurring[:50]


