# Paycheck analysis — 2026 26-week review

Monthly figures are grouped by **pay date**. Bonus and overtime figures are
known subtotals: unresolved rows are shown separately and are not represented
as zero. Gross and net totals come from the reviewed period-level CSV.
Coverage is 26 weekly checks, paid June 26 through December 18, 2026.

The former `payroll_review_draft.csv` was quarantined at
`data/paychecks/archive/payroll_review_draft.csv` and is not an import source.
It mixed 2024 and 2026 periods and contained unverified/partially structured
bonus values, so it was rejected in favor of the reviewed period and line-item
CSVs. The archive path remains excluded by local `.gitignore` rules.

| Pay month | Commission | Bonus (generic; known subtotal) | Regular | Overtime (known subtotal) | Gross pay | Net pay |
|---|---:|---:|---:|---:|---:|---:|
| 2026-06 | $310.00 | $0.00 | $600.00 | $396.45 | $1,306.45 | $1,022.56 |
| 2026-07 | $2,019.63 | $0.00 | $2,725.05 | $823.51 | $5,568.19 | $4,371.30 |
| 2026-08 | $900.00 | $100.00 (+1 unresolved) | $2,400.00 | $654.98 | $4,054.98 | $3,219.96 |
| 2026-09 | $5,205.93 | $100.00 | $2,310.30 | $367.88 | $8,104.11 | $5,824.91 |
| 2026-10 | $2,363.03 | $700.00 (+2 unresolved) | $2,782.95 | $659.27 (+1 unresolved) | $6,775.25 | $5,213.40 |
| 2026-11 | $3,827.76 | $100.00 (+2 unresolved) | $2,245.95 | $294.30 (+1 unresolved) | $6,588.01 | $4,930.44 |
| 2026-12 | $1,535.88 | $150.00 (+1 unresolved) | $1,800.00 | $283.28 | $3,889.16 | $2,938.52 |
| **26-week total** | **$16,162.23** | **$1,150.00 known subtotal (+6 unresolved)** | **$14,864.25** | **$3,479.67 known subtotal (+2 unresolved)** | **$36,286.15** | **$27,521.09** |

## Weekly highs, lows, and trend

- Highest gross check: **$4,634.43**, paid Sep 11 (period Sep 2–8). Commission
  for that check was **$3,878.73**.
- Lowest gross check: **$709.05**, paid Jul 31 (period Jul 22–28); net pay was
  $575.63.
- Commission varied substantially week to week: the Sep 11 spike was followed
  by lower checks, while the Dec 18 check included **$1,335.88** commission.
  The 26-week commission total includes two $0.00 values mathematically
  inferred from verified non-commission earnings equaling gross.

## Cleanup and remaining unknowns

- The two unverified commission lines (periods Oct 14–20 and Nov 25–Dec 1)
  were set to **$0.00** with confidence
  `inferred_from_gross_minus_verified_lines`.
- YTD deltas recovered **9 Bonus rows** and **7 Other rows**. The Other rows
  remain categorized as `other_redacted`; their redacted labels were not
  identified or stored.
- Rows still NULL after the allowed derivations:

| Pay date | Still-unverified line items |
|---|---|
| Aug 21 | Bonus (1); Other earning (label redacted) (1) |
| Oct 9 | Bonus (1); Other earning (label redacted) (2) |
| Oct 16 | Bonus (1); Overtime (1); Other earning (label redacted) (1) |
| Nov 6 | Bonus (1); Training (1); Other earning (label redacted) (2) |
| Nov 20 | Bonus (1); Overtime (1); Training (1); Other earning (label redacted) (1) |
| Dec 11 | Bonus (1); Holiday (1); Sick (1); Training (1); Other earning (label redacted) (2) |
| Dec 18 | Holiday (1); Sick (1); Training (1); Other earning (label redacted) (1) |

YTD-derived amounts were retained only where consecutive-week YTD values were
present, non-negative, and the complete paycheck line equation matched gross.
No remaining unknown amount was substituted with zero.

## Paycheck-level coaching observations

1. **Recurring pay baseline:** Regular earnings were $600.00 on 21 of 26
   checks. Known overtime adds $3,479.67, with two overtime rows unresolved.
   Use net pay and a personal budget to assess expense coverage; these stubs
   alone do not establish household expenses.
2. **Commission volatility:** Commission is a meaningful but variable part of
   pay, including the Sep 11 spike and Dec 18 amount noted above. Avoid using
   an exceptional commission week as the basis for recurring commitments.
3. **Generic bonus frequency:** Five checks have a known positive generic
   Bonus amount, totaling $1,150.00; six Bonus rows remain unresolved. Treat
   this as a documented minimum, not a complete bonus-frequency or payout
   estimate.

## Limits and deal-level coaching

ADP stubs do not show deal-level front gross, sale units, vehicle delivery
dates, or individual Hat Trick/Volume/CSI/Spiff breakdowns. Accordingly, the
observations above are **paycheck-level coaching only**. Deal-level coaching
requires the sales log and related deal data; no deal performance conclusions
can be drawn from these payroll stubs.
