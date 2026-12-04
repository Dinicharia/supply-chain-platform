-- ~/supply-chain-platform/sql/ml/01_target_class_balance.sql
--
-- Class-balance check for the Model 1 target: "does this facility-
-- commodity pair hit zero stock at any point in the NEXT 30 days?"
-- Run on a 100-facility sample first (full table is 12.6M rows).
--
-- Filters applied (see Phase 7 design decisions):
--   * weekly snapshots only (every 7th day from the simulation start)
--   * exclude pairs already at zero stock on the prediction date
--   * exclude dates without a full 30-day future window

WITH windowed AS (
    SELECT
        facility_id,
        commodity_id,
        inventory_date,
        closing_stock,
        -- Lowest stock level across the 30 days AFTER this row.
        -- If it is 0, a stockout occurred in that window (the label).
        MIN(closing_stock) OVER w AS min_stock_next_30d,
        -- How many future days actually exist (30 = full window).
        COUNT(*) OVER w AS days_in_window
    FROM inventory_daily
    WHERE facility_id IN (
        SELECT facility_id FROM facilities ORDER BY facility_id LIMIT 100
    )
    -- The window is defined per facility-commodity pair, in date order,
    -- covering the 30 rows after the current one.
    WINDOW w AS (
        PARTITION BY facility_id, commodity_id
        ORDER BY inventory_date
        ROWS BETWEEN 1 FOLLOWING AND 30 FOLLOWING
    )
)
SELECT
    COUNT(*) AS snapshots,
    SUM(CASE WHEN min_stock_next_30d = 0 THEN 1 ELSE 0 END) AS positives,
    ROUND(
        100.0 * SUM(CASE WHEN min_stock_next_30d = 0 THEN 1 ELSE 0 END) / COUNT(*),
        2
    ) AS stockout_within_30d_pct
FROM windowed
WHERE days_in_window = 30                              -- full future window only
  AND closing_stock > 0                                -- not already stocked out
  AND (inventory_date - DATE '2021-01-01') % 7 = 0;    -- weekly snapshots