# ADR 0006: Executives see cost and savings totals, never a person's pay

Status: Accepted by the product owner on 4 December 2026, **conditional on sign-off by Gijima's information officer**. Executive access is off (`WFM_EXECUTIVE_COST_TOTALS` unset) until that sign-off is given. Planners and admins, who already see per-person cost, can use the screen now. The decision was reviewed by an architecture review and a privacy review on the same day; their findings are folded in below.

## Context
Until now every rand figure was limited to the roles that approve overtime (planner and admin): tech spec 4.10 and 4.23 said "pay stays hidden" from executives, and the scorecard leaves out every rand item. The business owners the app is sold to are executives. They ask what the roster costs and what the app saves, and today they can see neither.

A total is not a salary, but a total can still reveal one: through a small group (a queue staffed by one person), through subtraction (the organisation total less every queue shown gives a hidden queue back), through dominance (one high earner making up most of a total), through a price per hour that is one person's rate, and through changes between months when one person joins or leaves.

## Decision
1. **Executives see rand totals** on Insight > Cost & savings (COST-01): the month's roster cost, overtime and standby spent against the budget, paid idle time and shortfall covered by borrowing, for the whole organisation, per queue (roster cost and the modelled figures only) and split into "to date" and "rest of month (planned)".
2. **Never per person.** No endpoint gives an executive a salary, an hourly rate, a person's cost, a row naming a person, or a count of the people behind a figure. The per-engineer cost report (`/utilisation/costs`) stays planner and admin only.
3. **Disclosure control (executive only, enforced in `wfm/utilisation/savings_selectors.py`, values in `policy.py`):**
   a. Each rand figure counts its own contributors: the distinct people with a salary on file whose pay is in it. For roster cost that is the people rostered. For overtime spent it is the people with paid overtime, standby or call-outs in the month. A figure is withheld (`null`, `withheld: true`) when it has fewer than `MIN_CONTRIBUTORS` (5) contributors, or when one contributor makes up more than `MAX_SHARE_PCT` (50%) of it.
   b. **Complement.** If one queue row is withheld, or the withheld rows together still fail (a), the next smallest row is withheld too, until neither holds. The same applies to the two parts of the month. When the organisation total fails, every part of it is withheld.
   c. **Derived figures.** Budget left (or over) is withheld whenever overtime spent is withheld. Overtime has no queue, so it is shown for the organisation only.
   d. **One blended rate.** Paid idle time and borrowed cover are priced at one organisation-wide blended rate, worked out from at least 5 people with nobody over 50% of the pool. They are never priced from the people in a half-hour or a queue. Without such a pool they are not priced.
   e. **Rounding.** Roster cost is rounded to the nearest R10,000 and every other rand figure to the nearest R1,000. Periods are whole calendar months only; there are no free date ranges and no user-chosen groupings.
   f. Contributor counts, and which figures were withheld and why, are never returned, logged or audited.
4. **The server reads pay only to work totals out.** `EmployeePay.objects.for_totals(user, roles)`, `OvertimeRequest.objects.totals_for` and `StandbyShift.objects.totals_for` let the cost module price time for a role that may see totals. What leaves the module is only the totals that pass rule 3.
5. **Audit.** Each executive read writes `cost.viewed` with the actor, the role and the month. It never holds a figure, a count or which figures were withheld. It is kept as a read of sensitive data (AUD-07, AUD-13). Planners' and admins' reads are not audited here; they already see per-person cost on screens that are not audited either.
6. **Channels.** These figures appear on the screen only. They are not in report schedules, the board pack, exports or the Copilot, and never in telemetry.
7. **Gate.** Before executive access is switched on, the information officer confirms three things: that the purpose is compatible (salaries were collected for payroll and overtime pricing, so this is further processing under POPIA s15), the threshold values, and the wording of the staff notice. The staff notice should say that pay is used for cost totals by queue that business owners see, and that these figures are not used to judge teams or people (in line with OBS-06). It must also be confirmed that the executive role never maps to the customer's own (client) staff.
8. Customer operations, team leads and agents get no rand figure from this screen (403).

## Consequences
- The rule "pay stays hidden from executives" in tech spec 4.10 and 4.23 now reads "a person's pay stays hidden from executives". The UTL-02 wording in the requirements is updated to match.
- The thresholds are policy values, not law. They live in `wfm/utilisation/policy.py`, and tests cover the subtraction attack, a person who made up most of a total, overtime by one person, a search of the response for any rate or salary, and an audit row that holds no figure.
- Rounding blunts differencing between months; it does not make it impossible. Repeated reads show up in the audit trail.
- Rolling back is unsetting `WFM_EXECUTIVE_COST_TOTALS`, or removing `Role.EXECUTIVE` from `SAVINGS_ROLES`.
