"""Who may do what with utilisation, cost and workload balance (UTL-01, UTL-02, WLB-01)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from wfm.accounts.models import Role
from wfm.overtime.policy import COST_ROLES as PAY_VISIBLE_ROLES

# Utilisation of a team, customer or contract is an aggregate; a lead sees only their own team.
GROUP_ROLES = frozenset({Role.ADMIN, Role.PLANNER, Role.EXECUTIVE, Role.CUSTOMER_OPS, Role.LEAD})
# A row for each named person, in employee-number order and never ranked: the people who plan or
# lead them. Peers (agents) see none; executives and customer operations see groups only.
PERSON_ROLES = frozenset({Role.ADMIN, Role.PLANNER, Role.LEAD})
# Cost is a pay figure: only those who approve overtime see it (never agents or executives).
COST_ROLES = PAY_VISIBLE_ROLES
# The utilisation target and the contract revenue are the customer's commercial terms.
TERMS_WRITE_ROLES = frozenset({Role.ADMIN})
# Balance suggestions name people on a roster: planners and admins, and leads for their own team.
BALANCE_ROLES = frozenset({Role.ADMIN, Role.PLANNER, Role.LEAD})

# Cost and savings (COST-01, ADR 0006): rand TOTALS. Executives get them only when the setting
# WFM_EXECUTIVE_COST_TOTALS is on, never per person, and only figures that pass the disclosure
# control below; planners and admins already see per-person cost and get every figure exactly.
SAVINGS_ROLES = frozenset({Role.ADMIN, Role.PLANNER, Role.EXECUTIVE})
EXACT_ROLES = COST_ROLES  # who sees the figures unrounded and unsuppressed
MIN_CONTRIBUTORS = 5  # people behind a figure (salary on file and something put in)
MAX_SHARE_PCT = Decimal(50)  # nobody may make up more than this share of a figure
ROSTER_COST_STEP = Decimal(10_000)  # executives see roster cost to the nearest R10,000
OTHER_STEP = Decimal(1_000)  # and every other rand figure to the nearest R1,000
BORROWING_TRACKED_FROM = date(2026, 12, 4)  # lent shifts were not recorded before this day

DEFAULT_TARGET_PCT = 75  # an assumption until an admin sets the contract's own (DAT-10)
