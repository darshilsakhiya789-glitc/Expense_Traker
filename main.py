import json
import sqlite3
from pathlib import Path
from datetime import date as calendar_date
from decimal import Decimal

from mcp.server.fastmcp import FastMCP

mcp = FastMCP(
    "Expense Tracker",
    instructions="""
    Present expense and budget results in simple, natural language.
    Confirm successful actions briefly and only after the tool reports success.
    For expense lists and search results, use a readable table with dates,
    categories, amounts in INR, and notes when available.
    For summaries, show total spending and a category breakdown.
    For budgets, show the budget, amount spent, remaining amount (or amount
    over budget), and spending percentage when available.
    If no expenses match, say so. If a budget is not set, offer to set one.
    Keep raw JSON, function names, SQL, database paths and technical status
    codes out of the normal reply unless the user explicitly asks for them.
    Use expense IDs when useful for identifying or confirming an edit/deletion,
    but do not expose them unnecessarily. Explain validation errors in simple
    words. Always obtain explicit confirmation before deleting an expense.
    Tool visibility and approval prompts are controlled by the MCP client.
    Only report saved data and tool results; do not invent financial records.
    """,
)

# Use the script's folder, even when Claude launches it from another folder.
BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "expenses.db"
CATEGORIES_PATH = BASE_DIR / "categories.json"


# -------------------- Database --------------------

def connect():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with connect() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS expenses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                date TEXT NOT NULL,
                amount_paise INTEGER NOT NULL CHECK (amount_paise > 0),
                category TEXT NOT NULL,
                subcategory TEXT NOT NULL DEFAULT '',
                note TEXT NOT NULL DEFAULT ''
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS budgets (
                month TEXT PRIMARY KEY,
                amount_paise INTEGER NOT NULL CHECK (amount_paise > 0)
            )
        """)


# -------------------- Small helper functions --------------------

def get_categories():
    return json.loads(CATEGORIES_PATH.read_text(encoding="utf-8"))


def validate_category(category):
    for item in get_categories():
        if item.lower() == category.strip().lower():
            return item
    raise ValueError("Invalid category. Choose from: " + ", ".join(get_categories()))


def validate_date(value):
    try:
        parsed = calendar_date.fromisoformat(value)
        if parsed.isoformat() != value:
            raise ValueError
    except ValueError:
        raise ValueError("Use a valid date in YYYY-MM-DD format.") from None
    return value


def date_range(start_date, end_date):
    start = validate_date(start_date) if start_date is not None else "0001-01-01"
    end = validate_date(end_date) if end_date is not None else "9999-12-31"
    if start > end:
        raise ValueError("Start date must not be after end date.")
    return start, end


def validate_month(month):
    validate_date(month + "-01")
    return month


def to_paise(amount):
    # Store money as whole paise, not SQLite floating-point numbers.
    value = Decimal(str(amount))
    if not value.is_finite() or value <= 0:
        raise ValueError("Amount must be a positive number.")
    paise = value * 100
    if paise != paise.to_integral_value():
        raise ValueError("Use at most two decimal places.")
    if paise > 100_000_000_000:
        raise ValueError("Amount must not exceed 1 billion rupees.")
    return int(paise)


def expense_to_dict(row):
    result = dict(row)
    result["amount"] = result.pop("amount_paise") / 100
    return result


# -------------------- MCP Resource --------------------

@mcp.resource("expenses://categories", mime_type="application/json")
def categories() -> str:
    """Read the allowed expense categories."""
    return json.dumps(get_categories(), indent=2)


# -------------------- MCP Tools --------------------

@mcp.tool()
def add_expense(date: str, amount: float, category: str,
                subcategory: str = "", note: str = "") -> dict:
    """Add an expense in INR. Date must be YYYY-MM-DD.
    Category must be one of the allowed categories. Note and subcategory are optional.
    After success, tell the user the expense was saved in ordinary language.
    """
    date = validate_date(date)
    paise = to_paise(amount)
    category = validate_category(category)

    with connect() as conn:
        cursor = conn.execute("""
            INSERT INTO expenses (date, amount_paise, category, subcategory, note)
            VALUES (?, ?, ?, ?, ?)
        """, (date, paise, category, subcategory, note))
        return {"status": "success", "id": cursor.lastrowid, "amount": paise / 100,
                "message": "Expense added successfully."}


@mcp.tool()
def list_expenses(start_date: str | None = None,
                  end_date: str | None = None) -> list[dict]:
    """List expenses, optionally filtered by inclusive YYYY-MM-DD start and end dates.
    With no dates, return all expenses. Present the results as a readable table,
    or explain that no expenses were found.
    """
    start, end = date_range(start_date, end_date)
    with connect() as conn:
        rows = conn.execute("""
            SELECT * FROM expenses
            WHERE date BETWEEN ? AND ?
            ORDER BY date DESC, id DESC
        """, (start, end)).fetchall()
    return [expense_to_dict(row) for row in rows]


@mcp.tool()
def summarize(start_date: str | None = None,
              end_date: str | None = None) -> dict:
    """Calculate total spending, expense count and category-wise totals in INR.
    Optionally filter by inclusive YYYY-MM-DD dates. Show the total and a clear
    category breakdown, rather than the raw response object.
    """
    start, end = date_range(start_date, end_date)
    with connect() as conn:
        rows = conn.execute("""
            SELECT category, SUM(amount_paise) AS total, COUNT(*) AS count
            FROM expenses WHERE date BETWEEN ? AND ?
            GROUP BY category ORDER BY total DESC
        """, (start, end)).fetchall()

    return {
        "currency": "INR",
        "total": sum(row["total"] for row in rows) / 100,
        "expense_count": sum(row["count"] for row in rows),
        "by_category": [
            {"category": row["category"], "total": row["total"] / 100,
             "count": row["count"]}
            for row in rows
        ]
    }


@mcp.tool()
def update_expense(expense_id: int, date: str | None = None,
                   amount: float | None = None, category: str | None = None,
                   subcategory: str | None = None, note: str | None = None) -> dict:
    """Update an expense by ID. Supply only fields that should change.
    Use list_expenses or search_expenses to find the ID if it is unknown.
    Confirm the requested changes to the user only after success.
    """
    with connect() as conn:
        row = conn.execute("SELECT * FROM expenses WHERE id = ?", (expense_id,)).fetchone()
        if row is None:
            raise ValueError("Expense ID not found.")

        # Keep old values when the user does not provide a new value.
        new_date = row["date"] if date is None else validate_date(date)
        new_paise = row["amount_paise"] if amount is None else to_paise(amount)
        new_category = row["category"] if category is None else validate_category(category)
        new_subcategory = row["subcategory"] if subcategory is None else subcategory
        new_note = row["note"] if note is None else note

        conn.execute("""
            UPDATE expenses
            SET date = ?, amount_paise = ?, category = ?, subcategory = ?, note = ?
            WHERE id = ?
        """, (new_date, new_paise, new_category, new_subcategory, new_note, expense_id))
    return {"status": "success", "id": expense_id,
            "message": "Expense updated successfully."}


@mcp.tool()
def delete_expense(expense_id: int, confirm: bool = False) -> dict:
    """Delete an expense by ID only after the user explicitly confirms deletion.
    First call with confirm=false to show the expense; call with confirm=true only
    after the user agrees. Deletion is permanent. Show the expense details in
    plain language and ask for confirmation before calling with confirm=true.
    """
    with connect() as conn:
        row = conn.execute("SELECT * FROM expenses WHERE id = ?", (expense_id,)).fetchone()
        if row is None:
            raise ValueError("Expense ID not found.")
        if not confirm:
            return {"status": "confirmation_required", "expense": expense_to_dict(row),
                    "message": "Please confirm before deleting this expense."}

        conn.execute("DELETE FROM expenses WHERE id = ?", (expense_id,))
    return {"status": "success", "deleted_id": expense_id,
            "message": "Expense deleted successfully."}


@mcp.tool()
def search_expenses(query: str) -> list[dict]:
    """Find expenses by a keyword in the category, subcategory or note.
    Searching is case-insensitive for ordinary English text. Display matching
    expenses in a readable table, or say that no matches were found.
    """
    if not query.strip():
        raise ValueError("Search keyword cannot be empty.")
    with connect() as conn:
        # instr() searches for a literal substring, including characters such as %.
        rows = conn.execute("""
            SELECT * FROM expenses
            WHERE instr(lower(category || ' ' || subcategory || ' ' || note), lower(?)) > 0
            ORDER BY date DESC, id DESC
        """, (query.strip(),)).fetchall()
    return [expense_to_dict(row) for row in rows]


@mcp.tool()
def set_budget(month: str, amount: float) -> dict:
    """Create or replace the overall monthly spending budget in INR.
    Month must be YYYY-MM, for example 2026-12. Confirm the saved monthly
    budget and amount in rupees.
    """
    month = validate_month(month)
    paise = to_paise(amount)
    with connect() as conn:
        conn.execute("""
            INSERT INTO budgets (month, amount_paise) VALUES (?, ?)
            ON CONFLICT(month) DO UPDATE SET amount_paise = excluded.amount_paise
        """, (month, paise))
    return {"status": "success", "month": month, "budget": paise / 100,
            "message": "Monthly budget saved successfully."}


@mcp.tool()
def check_budget(month: str) -> dict:
    """Check the budget, actual spending and remaining money for a YYYY-MM month.
    Present a clear budget summary. If spending exceeds the budget, show the
    amount over budget rather than calling it negative remaining money.
    """
    month = validate_month(month)
    with connect() as conn:
        budget = conn.execute("SELECT amount_paise FROM budgets WHERE month = ?",
                              (month,)).fetchone()
        spent = conn.execute("""
            SELECT COALESCE(SUM(amount_paise), 0) FROM expenses
            WHERE date LIKE ?
        """, (month + "-%",)).fetchone()[0]

    if budget is None:
        return {"month": month, "status": "not_set", "spent": spent / 100,
                "message": "No budget has been set for this month. You can set one whenever you are ready."}

    limit = budget["amount_paise"]
    remaining = limit - spent
    return {
        "month": month,
        "currency": "INR",
        "budget": limit / 100,
        "spent": spent / 100,
        "remaining": remaining / 100,
        "used_percent": round(spent / limit * 100, 2),
        "status": "over_budget" if remaining < 0 else (
            "budget_reached" if remaining == 0 else "within_budget")
    }


# -------------------- Start the MCP server --------------------

if __name__ == "__main__":
    init_db()
    # Claude Desktop starts and communicates with this local server over stdio.
    mcp.run(transport="stdio")
