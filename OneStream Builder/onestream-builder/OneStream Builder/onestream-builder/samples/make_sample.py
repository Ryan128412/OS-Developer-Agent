"""Create samples/sample_client_tb.xlsx: a small, balanced, fully mapped example client file.

    python samples/make_sample.py
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

OUT = Path(__file__).resolve().parent / "sample_client_tb.xlsx"

# Debit-positive balances; each entity nets to zero.
BALANCES = {
    "10100": ("Cash - Operating", 500, 250),
    "11000": ("Accounts Receivable", 300, 150),
    "20100": ("Accounts Payable", -200, -100),
    "30100": ("Common Stock", -400, -200),
    "40100": ("Product Sales", -1000, -500),
    "50100": ("Cost of Goods Sold", 600, 300),
    "60100": ("Salaries", 120, 60),
    "60200": ("Rent", 80, 40),
}


def sheets() -> dict:
    tb = []
    for acct, (desc, e100, e200) in BALANCES.items():
        tb.append({"Entity": "100", "Account": acct, "Account Description": desc, "Period": "2026M12", "Amount": e100})
        tb.append({"Entity": "200", "Account": acct, "Account Description": desc, "Period": "2026M12", "Amount": e200})

    mapping = pd.DataFrame([
        ("10100", "Cash", "Cash", "TotalAssets", "Asset"),
        ("11000", "AR", "Accounts Receivable", "TotalAssets", "Asset"),
        ("20100", "AP", "Accounts Payable", "TotalLiabilities", "Liability"),
        ("30100", "CommonStock", "Common Stock", "TotalEquity", "Equity"),
        ("40100", "Sales", "Sales", "TotalRevenue", "Revenue"),
        ("50100", "COGS", "Cost of Goods Sold", "TotalExpenses", "Expense"),
        ("60100", "OpEx", "Operating Expenses", "TotalExpenses", "Expense"),
        ("60200", "OpEx", "Operating Expenses", "TotalExpenses", "Expense"),
    ], columns=["Source Account", "OneStream Account", "OneStream Description", "Parent", "Account Type"])

    hierarchy = pd.DataFrame([
        ("TotalAssets", "Total Assets", "", "Group", 1),
        ("TotalLiabilitiesEquity", "Total Liabilities and Equity", "", "Group", 1),
        ("TotalLiabilities", "Total Liabilities", "TotalLiabilitiesEquity", "Group", 1),
        ("TotalEquity", "Total Equity", "TotalLiabilitiesEquity", "Group", 1),
        ("NetIncome", "Net Income", "", "Group", 1),
        ("TotalRevenue", "Total Revenue", "NetIncome", "Group", 1),
        ("TotalExpenses", "Total Expenses", "NetIncome", "Group", -1),
    ], columns=["Member", "Description", "Parent", "Account Type", "Weight"])

    entities = pd.DataFrame([
        ("100", "US_Ops", "US Operations", "Total_Entities", "USD"),
        ("200", "CA_Ops", "Canada Operations", "Total_Entities", "CAD"),
    ], columns=["Source Entity", "OneStream Entity", "Description", "Parent", "Currency"])

    security = pd.DataFrame([
        ("US_Finance", "US finance team", "jsmith; adoe", "US_Ops", "US_Ops"),
        ("CA_Finance", "Canada finance team", "bking", "CA_Ops", "CA_Ops"),
    ], columns=["Group", "Description", "Users", "Read Entities", "Write Entities"])

    return {"TrialBalance": pd.DataFrame(tb), "AccountMapping": mapping, "AccountHierarchy": hierarchy,
            "EntityMapping": entities, "Security": security}


def write(path: Path = OUT) -> Path:
    with pd.ExcelWriter(path, engine="openpyxl") as xw:
        for name, df in sheets().items():
            df.to_excel(xw, sheet_name=name, index=False)
    return path


if __name__ == "__main__":
    print("Wrote", write())
