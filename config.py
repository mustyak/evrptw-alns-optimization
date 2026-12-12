"""
PROJECT EVRPTW - Configuration & Model Parameters
Case Study: Istanbul Anatolian Side Logistics Corridor (Gebze/Tuzla Depot Base)
"""

# Random Seed for Reproducibility
RANDOM_SEED = 42

# Network Dimensions
NUM_CUSTOMERS = 65          # C = {1, ..., 65}
NUM_CHARGING_STATIONS = 6   # R = {66, ..., 71}
DEPOT_ID = 0                # V_0 = 0

# Shift & Planning Horizon (Minutes from 08:00 AM to 19:30 PM)
SHIFT_START_MIN = 0.0       # 08:00
SHIFT_END_MIN = 690.0       # 19:30 (11.5-hour operational window)

# Electric Commercial Vehicle (ETA) Specifications
BATTERY_CAPACITY_KWH = 80.0         # Q_bat = 80 kWh
NOMINAL_RANGE_KM = 220.0            # Nominal driving range = 220 km (unloaded flat highway)
MIN_SOC_RATIO = 0.15                # 15% minimum safety SoC
MIN_SOC_KWH = BATTERY_CAPACITY_KWH * MIN_SOC_RATIO  # 12.0 kWh
VEHICLE_PAYLOAD_CAPACITY_KG = 1500.0  # Maximum cargo capacity per vehicle (kg) -> enables 6-vehicle fleet for 8670 kg total demand
AVG_SPEED_KMH = 42.0                # Average commercial speed in corridor (km/h)
ROAD_TORTUOSITY_FACTOR = 1.55       # Haversine to Istanbul road network multiplier (E-5/TEM connectors & hills)

# Energy Consumption Parameters: Delta_B_ij = (ALPHA_KWH_PER_KM + BETA_LOAD_FACTOR * load_kg) * d_ij
# Includes commercial HVAC/refrigeration & Anatolian Side gradient factor
ALPHA_KWH_PER_KM = 0.68             # Base commercial van consumption in urban traffic & hills (kWh/km)
BETA_LOAD_FACTOR = 0.00020          # Load-dependent consumption factor (kWh / (km * kg))

# Charging Station Specifications
CHARGING_POWER_KW = 120.0           # 120 kW DC Fast Charger
CHARGING_RATE_KWH_PER_MIN = CHARGING_POWER_KW / 60.0  # 2.0 kWh per minute
TARGET_RECHARGE_SOC_RATIO = 0.88    # Target fast-charge level (88% = 70.4 kWh)

# Objective Function Cost Coefficients (TL)
# Total Cost = c_d * Total_Dist + c_f * Num_Vehicles + c_e * Total_Energy_kWh + c_c * Total_CO2_kg
COST_PER_KM_EV = 6.80               # c_d: Maintenance, tire, toll & depreciation per km (TL/km)
FIXED_VEHICLE_COST_EV = 780.0       # c_f: Daily fixed operational/driver cost per EV (TL/day)
COST_PER_KWH = 5.20                 # c_e: Commercial electricity / DC fast charging blended tariff (TL/kWh)
CARBON_TAX_PER_KG = 2.50            # c_c: Carbon price (2,500 TL / ton CO2e = 2.50 TL / kg)

# Diesel Reference Parameters (for Benchmark Comparison)
COST_PER_KM_DIESEL = 19.80          # Fuel and maintenance (scenario assumption) + AdBlue + heavy maintenance (TL/km)
FIXED_VEHICLE_COST_DIESEL = 880.0   # Daily fixed cost per Diesel commercial vehicle (TL/day)
EMISSION_FACTOR_EV_KG_PER_KWH = 0.35      # Indirect grid emission factor (kg CO2e / kWh)
EMISSION_FACTOR_DIESEL_KG_PER_KM = 0.82   # Direct tailpipe emission factor (kg CO2e / km)

# Penalty Weights (for Unfeasible / Soft Evaluation in Heuristics)
PENALTY_TW_VIOLATION_PER_MIN = 150.0
PENALTY_SOC_VIOLATION_PER_KWH = 500.0
PENALTY_CAP_VIOLATION_PER_KG = 100.0
PENALTY_UNASSIGNED_CUSTOMER = 10000.0

# ALNS Hyperparameters (Prepared for Night 2)
ALNS_INITIAL_TEMP = 250.0
ALNS_COOLING_RATE = 0.995           # alpha = 0.995
ALNS_REACTION_FACTOR = 0.10         # r = 0.10
ALNS_SEGMENT_LENGTH = 50
ALNS_SIGMA1 = 33.0                  # New global best
ALNS_SIGMA2 = 13.0                  # Better than current
ALNS_SIGMA3 = 5.0                   # Accepted worse solution
