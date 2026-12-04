# Analytics Findings

> **CORRECTION (Phase 7):** These findings were first computed on a version of the simulation whose reorder policy was inverted. Essential commodities reordered *later* than Routine ones, and reorder points ignored supplier lead time. The simulation was corrected in the commit "fix: correct inverted reorder policy". All findings below have been regenerated on the corrected data. The original results are kept in the appendix as a record. The overall daily stockout rate fell from 10.68% to **1.41%**. Original Finding 4 was wrong: it blamed low volume and seasonality, when the dominant cause was the inverted policy.

Findings from exploratory analysis of the synthetic inventory simulation. Queries live in `sql/analytics/`. Everything here describes **synthetic data**, not real Kenyan facilities.

---

## Finding 1: Overall stockout rate is 1.41% of days

Across 12,639,950 simulated facility-commodity-days (2021-2025), 178,465 days (1.41%) show zero closing stock.

Stockouts come in multi-day episodes, so the daily rate understates how often a pair is hit. On a 100-facility sample, **11.78%** of weekly snapshots saw a stockout within the following 30 days. That is the base rate for the Phase 7 prediction target. It comes from the first 100 facility IDs, which follow DHS file order and are not a random draw, so treat it as an estimate.

## Finding 2: Larger facilities have lower stockout rates, once commodity mix is controlled

| Facility tier | Overall rate | Same commodities only (General + Family Planning) |
|---|---|---|
| Health Center | 1.77% | 0.54% |
| Dispensary | 1.26% | 1.26% |
| Sub-County Hospital | 1.26% | 0.28% |
| County/Referral Hospital | 0.91% | 0.20% |

The overall column is confounded by commodity mix. Higher tiers carry more service areas, including malaria items that stock out more often. Dispensaries carry only General and Family Planning items, so their two figures are identical. The same-commodity column removes the mix effect. The rate falls steadily with tier and the gaps shrink (0.72, 0.26, 0.08 points).

**Interpretation (consistent with the mechanism, not separately tested):** consumption and stock buffers both scale with facility size, but Poisson demand noise grows only with the square root of volume. Larger facilities therefore hold a relatively larger margin. County/Referral Hospitals rest on only 9 facilities.

## Finding 3: Regional variation is narrow and is not a direct simulation driver

Regional rates range from 1.33% (Northeastern) to 1.57% (Nairobi); the other six sit between 1.39% and 1.41%. Region is not an input to the simulation, so any variation comes from the tier and commodity mix of each region. Nairobi's rate is about 0.15 points above the rest. I have not tested whether mix explains it. To make geography a real risk driver (for example, remoteness lengthening lead times), region would have to become a direct input.

## Finding 4: Stockout risk concentrates in low-demand and seasonal commodities

| Commodity | Criticality | Stockout rate |
|---|---|---|
| LLIN | Routine | 6.62% |
| Injectable Artesunate | Essential | 2.49% |
| Artemether/Lumefantrine | Essential | 1.99% |
| Malaria RDT | Essential | 1.97% |
| Sulphadoxine/Pyrimethamine | Essential | 1.95% |
| Levonorgestrel Implant | Essential | 1.68% |
| Etonogestrel Implant | Essential | 1.60% |
| Paracetamol | Routine | 0.75% |
| Remaining 8 commodities | mostly Essential | 0.02% to 0.31% |

**Policy (corrected):** a pair reorders when stock falls below its average daily consumption multiplied by (the supplier's expected lead time + safety days). Essential commodities carry 7 safety days and Routine ones carry 3. Both are synthetic assumptions.

**What the data shows:** risk concentrates in the pairs with the lowest expected daily demand (implants at Dispensaries, about 0.3 units per day; LLIN) and in malaria items, which have a seasonal demand surge that a reactive reorder rule does not anticipate. LLIN is the worst commodity. It is Routine, so it gets only 3 safety days, and it also has low demand and the malaria surge.

**What I have not shown:** how much each factor (volume, seasonality, safety days) contributes. Measuring that would need controlled simulation runs that change one parameter at a time, which is a candidate future sensitivity analysis.

**Business implication (synthetic data only):** prioritising by criticality alone would under-protect low-volume and seasonal commodities. A better system would also weight demand level and seasonality, and use forecast-aware reorder rules for seasonal items.

## Finding 5: Malaria seasonality is clear and repeats every year

Stockout rates for Malaria commodities by calendar month, pooled over 2021-2025:

- **Long rains (Mar-May):** 6.19%, 8.58%, 8.53%
- **Short rains (Oct-Dec):** 2.20%, 2.89%, 2.92%
- **Dry months (Feb, Jul-Sep):** 0.45% to 0.49%
- **Shoulder months:** January 0.77% and June 1.89% stay elevated after a rainy season ends, probably because stock is still depleted until the next resupply cycle lands (interpretation, not tested).

This matches the `seasonal_multiplier()` design. A model that ignores seasonality would underestimate malaria stockout risk in rainy seasons.

## Finding 6: A rule-based risk score gives a usable priority list, with a weighting caveat

`risk_score = stockout_rate_pct x criticality_weight` (Essential = 2, Routine = 1), computed per facility-commodity pair over the full history. The top 20 pairs score between 13.04 and 21.04. They are 13 implants (all at Dispensaries), 6 injectable artesunate (5 at Health Centers, 1 at a Sub-County Hospital) and 1 LLIN.

The weighting is a judgement call. LLIN has the highest commodity-level rate, but because it is Routine its worst pair scores 13.42 and ranks 15th, below Essential pairs with much lower stockout rates. Because the score uses the full 5-year history, it is a descriptive baseline only and cannot be a feature in a predictive model, since it would leak the future. Phase 9 replaces it with a score that uses only information available at decision time.

## Finding 7: Supplier reliability_score drives delay and on-time rate as designed

| Supplier | Reliability | Avg delay (days) | On-time rate | Partial fulfilment |
|---|---|---|---|---|
| Regional Private Distributor A | 0.900 | 0.50 | 49.96% | 5.00% |
| Central Medical Stores Authority | 0.850 | 0.75 | 41.75% | 4.95% |
| Faith-Based Health Supplies Network | 0.780 | 1.10 | 36.50% | 4.92% |
| Regional Private Distributor B | 0.700 | 1.49 | 34.13% | 5.02% |
| National NGO Health Logistics | 0.650 | 1.74 | 32.88% | 5.04% |

Delay and on-time rate move in step with reliability, and partial fulfilment stays flat at about 5%, as designed. "On-time" means arriving on or before the expected date. Even the best supplier is on time only about half the time, because average delay is positive by construction. This validates the synthetic mechanism. It is not evidence about real suppliers.

**Known limitation:** the shipment generator is not linked to the inventory simulation. Deliveries in `inventory_daily` follow their own lead-time draw and always arrive in full. Shipment dates and partial quantities are generated separately afterwards, so a late or partial shipment never causes a stockout in this dataset. Shipment-delay prediction can be modelled from `shipments` on its own. Shipment fields must not be treated as drivers of stockouts.

---

## Appendix: results from the original (pre-fix) simulation, kept as a record

| Measure | Original value |
|---|---|
| Overall daily stockout rate | 10.68% |
| Share of weekly snapshots with a stockout in the next 30 days (100-facility sample) | 55.35% |
| Tier rates (Health Center, Dispensary, Sub-County, County/Referral) | 11.09%, 10.93%, 10.39%, 8.35% |
| Region range | 10.07% to 11.50% |
| Essential commodities | 8% to 16% |
| Routine commodities (LLIN, Paracetamol) | 3.11%, 0.49% |
| Malaria seasonality (long rains, short rains, dry) | about 19-21%, 13-15%, 7-9% |
| Top risk score | 76.82 (Facility 15888, Etonogestrel Implant) |
| Supplier performance | unchanged by the fix |

---

*Last updated: Phase 7, after the simulation correction*