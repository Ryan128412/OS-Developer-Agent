"""Canonical model: everything the generators need, independent of the client's Excel layout.

Ingest fills a Project from Excel; generators and validation read only the Project.
"""
from __future__ import annotations

from dataclasses import dataclass, field

ERROR = "ERROR"
WARNING = "WARNING"
INFO = "INFO"

# Account types OneStream accepts on the Account dimension.
ACCOUNT_TYPES = {
    "Group", "Revenue", "Expense", "Asset", "Liability", "Equity", "Flow",
    "Balance", "BalanceRecurring", "NonFinancial", "DynamicCalc",
}


@dataclass
class Issue:
    level: str          # ERROR / WARNING / INFO
    area: str           # e.g. "Trial balance", "Account mapping"
    message: str
    detail: str = ""


@dataclass
class Member:
    name: str
    description: str = ""
    parent: str = ""            # "" = top of the hierarchy
    weight: float = 1.0         # aggregation weight into the parent
    properties: dict = field(default_factory=dict)


@dataclass
class Dimension:
    name: str
    dim_type: str               # "Account", "Entity", ...
    inherited: str              # e.g. RootAccountDim
    members: dict = field(default_factory=dict)   # name -> Member, insertion ordered

    def children(self) -> dict:
        kids: dict = {}
        for m in self.members.values():
            if m.parent:
                kids.setdefault(m.parent, []).append(m.name)
        return kids

    def top_nodes(self) -> list:
        return [m.name for m in self.members.values() if not m.parent]

    def base_members(self) -> list:
        kids = self.children()
        return [n for n in self.members if n not in kids]

    def ancestors(self, name: str) -> list:
        """[(ancestor, cumulative weight)] from the direct parent up. Stops on a cycle."""
        out, seen, weight = [], {name}, 1.0
        cur = self.members.get(name)
        while cur is not None and cur.parent:
            weight *= cur.weight
            if cur.parent in seen:
                break
            out.append((cur.parent, weight))
            seen.add(cur.parent)
            cur = self.members.get(cur.parent)
        return out

    def find_cycles(self) -> list:
        cyc = []
        for name in self.members:
            seen, cur = set(), name
            while cur and cur in self.members:
                if cur in seen:
                    cyc.append(name)
                    break
                seen.add(cur)
                cur = self.members[cur].parent
        return sorted(set(cyc))

    def ordered(self) -> list:
        """Members with every parent before its children (cycle members last)."""
        kids = self.children()
        out, done = [], set()
        stack = list(reversed(self.top_nodes()))
        while stack:
            n = stack.pop()
            if n in done or n not in self.members:
                continue
            done.add(n)
            out.append(self.members[n])
            stack.extend(reversed(kids.get(n, [])))
        out.extend(m for n, m in self.members.items() if n not in done)
        return out


@dataclass
class TBLine:
    entity: str
    account: str
    description: str
    period: str
    amount: float
    row: int                    # Excel row number, for error messages


@dataclass
class SecurityGroup:
    name: str
    description: str = ""
    users: list = field(default_factory=list)
    read_entities: list = field(default_factory=list)
    write_entities: list = field(default_factory=list)


@dataclass
class Project:
    config: dict
    tb: list = field(default_factory=list)
    account_map: dict = field(default_factory=dict)     # source account -> OneStream account
    entity_map: dict = field(default_factory=dict)      # source entity -> OneStream entity
    accounts: Dimension | None = None
    entities: Dimension | None = None
    groups: list = field(default_factory=list)
    issues: list = field(default_factory=list)

    def add(self, level: str, area: str, message: str, detail: str = "") -> None:
        self.issues.append(Issue(level, area, message, detail))

    @property
    def error_count(self) -> int:
        return sum(1 for i in self.issues if i.level == ERROR)
