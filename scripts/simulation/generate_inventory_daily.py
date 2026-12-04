# ~/supply-chain-platform/scripts/simulation/generate_inventory_daily.py
#
# Generates SYNTHETIC daily inventory data for all facility-commodity
# pairs (from facility_commodity_stock_assignment) over 5 years
# (2021-2025), plus corresponding orders whenever a reorder triggers.
#
# CORRECTION (Phase 7): the original REORDER_POLICY was inverted. It gave
# Essential commodities a SMALLER reorder point (10 days) than Routine
# ones (20 days), which means Essential commodities reordered LATER and
# had less protection, the opposite of the intended design. It also used
# a fixed reorder point that ignored the supplier's lead time, so stock
# often ran out before a delivery could arrive. Replaced with the
# standard reorder-point rule:
#     reorder_point = avg daily consumption x (expected lead time + safety days)
# where Essential commodities carry MORE safety days than Routine ones.
#
# Other mechanisms are unchanged: tier-based consumption multipliers,
# per-commodity base rates, malaria seasonality, supplier reliability
# effects on lead time, and emergent (never directly assigned) stockouts.

import numpy as np
import psycopg2
from psycopg2.extras import execute_values
from datetime import date, timedelta

DB_CONFIG = {
    "host": "localhost",
    "port": 5433,
    "dbname": "supply_chain",
    "user": "scip_user",
    "password": "scip_dev_password",
}

START_DATE = date(2021, 1, 1)
NUM_DAYS = 365 * 5

TIER_MULTIPLIER = {
    "Dispensary": 1.0,
    "Health Center": 2.0,
    "Sub-County Hospital": 4.0,
    "County/Referral Hospital": 8.0,
}

# Illustrative base daily consumption per commodity (synthetic assumption,
# not sourced from real consumption data).
BASE_CONSUMPTION = {
    "Amoxicillin 500mg": 6.0,
    "Paracetamol 500mg": 8.0,
    "ORS Sachets": 4.0,
    "Artemether/Lumefantrine 20/120mg": 5.0,
    "Sulphadoxine/Pyrimethamine 500/25mg": 3.0,
    "Injectable Artesunate 60mg": 1.0,
    "Malaria RDT (HRP2)": 4.0,
    "Long Lasting Insecticide Treated Net (LLIN)": 0.5,
    "DMPA-IM Injectable Contraceptive": 2.5,
    "Etonogestrel Implant (1 Rod)": 0.3,
    "Levonorgestrel Implant (2 Rod)": 0.3,
    "Isoniazid/Rifapentine 300/300mg": 0.5,
    "TB GeneXpert Cartridge": 0.4,
    "Dolutegravir/Lamivudine/Tenofovir DF 50/300/300mg": 1.5,
    "Emtricitabine/Tenofovir DF 200/300mg": 1.0,
    "HIV Rapid Test Kit": 2.0,
}

# Safety stock, in days of average consumption, held ON TOP of the demand
# expected while waiting for a delivery. Essential commodities get MORE
# safety stock than Routine ones (synthetic assumptions, documented in the
# README).
SAFETY_DAYS = {"Essential": 7, "Routine": 3}

# Each order requests this many days of average consumption.
ORDER_QUANTITY_DAYS = 30


def seasonal_multiplier(current_date, service_area):
    # Only Malaria commodities get a seasonal bump, tied to Kenya's
    # long rains (Mar-May) and short rains (Oct-Dec).
    if service_area != "Malaria":
        return 1.0
    month = current_date.month
    if month in (3, 4, 5):
        return 1.6
    elif month in (10, 11, 12):
        return 1.3
    return 1.0


def pick_supplier(managing_authority, supplier_ids_by_type, rng):
    # Government facilities lean toward the government supplier,
    # private facilities toward private distributors, others a mix.
    if managing_authority == "government/ local municipality":
        weights = {"Government": 0.7, "NGO": 0.1, "Private Distributor": 0.2}
    elif managing_authority == "private for profit":
        weights = {"Government": 0.1, "NGO": 0.1, "Private Distributor": 0.8}
    else:
        weights = {"Government": 0.3, "NGO": 0.5, "Private Distributor": 0.2}

    types = list(weights.keys())
    probs = list(weights.values())
    chosen_type = rng.choice(types, p=probs)
    return int(rng.choice(supplier_ids_by_type[chosen_type]))


def run_inventory_simulation():
    """
    Simulates 5 years of daily inventory movement for every eligible
    facility-commodity pair, generating inventory_daily and orders
    records. Clears existing synthetic data first via TRUNCATE CASCADE
    (fast, unlike DELETE at this scale; CASCADE also empties shipments).
    """
    rng = np.random.default_rng(seed=42)  # fixed seed - reproducible

    conn = psycopg2.connect(**DB_CONFIG)
    cur = conn.cursor()

    cur.execute("""
        SELECT fca.facility_id, fca.commodity_id,
               f.facility_tier, f.managing_authority,
               c.commodity_name, c.service_area, c.criticality_level
        FROM facility_commodity_stock_assignment fca
        JOIN facilities f ON fca.facility_id = f.facility_id
        JOIN commodities c ON fca.commodity_id = c.commodity_id;
    """)
    pairs = cur.fetchall()
    print(f"Simulating {len(pairs)} facility-commodity pairs over {NUM_DAYS} days each")

    cur.execute("SELECT supplier_id, supplier_type FROM suppliers;")
    supplier_ids_by_type = {}
    for sid, stype in cur.fetchall():
        supplier_ids_by_type.setdefault(stype, []).append(sid)

    cur.execute("SELECT supplier_id, average_lead_time_days, reliability_score FROM suppliers;")
    supplier_info = {sid: (lead, rel) for sid, lead, rel in cur.fetchall()}

    inventory_batch = []
    orders_batch = []
    BATCH_SIZE = 50000

    def flush_inventory_batch():
        if not inventory_batch:
            return
        execute_values(
            cur,
            """
            INSERT INTO inventory_daily
                (facility_id, commodity_id, inventory_date, opening_stock,
                 quantity_received, quantity_consumed, quantity_adjusted, closing_stock)
            VALUES %s
            """,
            inventory_batch
        )
        conn.commit()
        inventory_batch.clear()

    def flush_orders_batch():
        if not orders_batch:
            return
        execute_values(
            cur,
            """
            INSERT INTO orders (facility_id, commodity_id, supplier_id, order_date, quantity_ordered)
            VALUES %s
            """,
            orders_batch
        )
        conn.commit()
        orders_batch.clear()

    # TRUNCATE CASCADE: DELETE on 12.6M rows took ~25 minutes in testing.
    cur.execute("TRUNCATE TABLE inventory_daily, orders CASCADE;")
    conn.commit()
    print("Cleared existing synthetic inventory_daily/orders/shipments data.")

    pair_count = 0
    for facility_id, commodity_id, facility_tier, managing_authority, commodity_name, service_area, criticality in pairs:
        pair_count += 1
        if pair_count % 500 == 0:
            print(f"  ...simulated {pair_count}/{len(pairs)} pairs")

        tier_mult = TIER_MULTIPLIER.get(facility_tier, 1.0)
        base_rate = BASE_CONSUMPTION.get(commodity_name, 2.0)
        avg_daily_consumption = base_rate * tier_mult

        # The supplier must be chosen BEFORE the reorder point, because
        # the reorder point now depends on that supplier's lead time.
        supplier_id = pick_supplier(managing_authority, supplier_ids_by_type, rng)
        lead_time_mean, reliability = supplier_info[supplier_id]
        lead_time_mean = float(lead_time_mean)
        reliability = float(reliability)  # DB returns Decimal; use float

        # Less reliable suppliers add extra expected delay.
        reliability_penalty = (1 - reliability) * 10
        expected_lead_time = lead_time_mean + reliability_penalty

        # Reorder-point rule: cover the demand expected while waiting for
        # the delivery, plus safety stock (more for Essential commodities).
        safety_days = SAFETY_DAYS.get(criticality, SAFETY_DAYS["Routine"])
        reorder_point = avg_daily_consumption * (expected_lead_time + safety_days)

        # Whole units only, so stock stays integer and reconciles exactly.
        order_quantity = max(1, int(round(avg_daily_consumption * ORDER_QUANTITY_DAYS)))

        # Start each pair comfortably above its reorder point.
        closing_stock = int(round(reorder_point)) + order_quantity
        pending_deliveries = {}
        current_date = START_DATE

        for _ in range(NUM_DAYS):
            opening_stock = closing_stock

            daily_mult = seasonal_multiplier(current_date, service_area)
            expected_consumption = avg_daily_consumption * daily_mult
            quantity_consumed = int(rng.poisson(lam=max(expected_consumption, 0.05)))

            quantity_received = pending_deliveries.pop(current_date, 0)
            quantity_adjusted = 0

            # Consumption cannot exceed available stock; unmet demand is
            # simply not recorded (that shortfall IS the stockout).
            available = opening_stock + quantity_received + quantity_adjusted
            quantity_consumed = min(quantity_consumed, available)
            closing_stock = available - quantity_consumed

            inventory_batch.append((
                facility_id, commodity_id, current_date,
                opening_stock, quantity_received, quantity_consumed,
                quantity_adjusted, closing_stock
            ))

            # Reorder check (one outstanding order at a time).
            if closing_stock < reorder_point and len(pending_deliveries) == 0:
                lead_time = max(1, int(rng.normal(expected_lead_time, 3)))
                delivery_date = current_date + timedelta(days=lead_time)
                pending_deliveries[delivery_date] = order_quantity

                orders_batch.append((
                    facility_id, commodity_id, supplier_id, current_date, order_quantity
                ))

            current_date += timedelta(days=1)

            if len(inventory_batch) >= BATCH_SIZE:
                flush_inventory_batch()
            if len(orders_batch) >= BATCH_SIZE:
                flush_orders_batch()

    flush_inventory_batch()
    flush_orders_batch()

    print("Simulation complete.")

    cur.close()
    conn.close()


if __name__ == "__main__":
    run_inventory_simulation()