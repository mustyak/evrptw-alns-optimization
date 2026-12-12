"""
PROJECT EVRPTW - Realistic Instance Generator (Istanbul Anatolian Side Corridor)
Generates 1 Central Depot (Gebze/Tuzla), 65 Commercial Customers, and 6 DC Fast Charging Stations.
Saves full dataset with distance and travel time matrices to dataset_65.json.
"""

import json
import math
import os
import random
import config


def haversine_road_distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Calculates road network distance (km) using Haversine formula + road tortuosity factor."""
    R = 6371.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)

    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    straight_km = R * c
    return round(straight_km * config.ROAD_TORTUOSITY_FACTOR, 3)


def min_safe_land_latitude(lon: float) -> float:
    """
    Piecewise linear boundary of the Sea of Marmara coastline on the Anatolian Side.
    Returns the minimum latitude for a given longitude to guarantee the point is strictly on land.
    """
    if lon < 29.08:
        return 40.985
    elif lon < 29.15:
        return 40.945
    elif lon < 29.22:
        return 40.905
    elif lon < 29.28:
        return 40.885
    elif lon < 29.34:
        return 40.845
    else:
        return 40.825


def generate_istanbul_evrptw_instance(seed: int = config.RANDOM_SEED, output_path: str = None):
    rng = random.Random(seed)

    depot = {
        "id": 0,
        "type": "depot",
        "name": "Tuzla-Gebze Ana Lojistik Üssü (V0)",
        "district": "Tuzla/Orhanlı",
        "lat": 40.8920,
        "lon": 29.3650,
        "demand_kg": 0.0,
        "service_time_min": 0.0,
        "tw_early_min": config.SHIFT_START_MIN,
        "tw_late_min": config.SHIFT_END_MIN,
    }

    commercial_hubs = [
        {"district": "Tuzla İAYOSB", "lat": 40.8780, "lon": 29.3350, "weight": 8},
        {"district": "Gebze GOSB / Çayırova", "lat": 40.8550, "lon": 29.3950, "weight": 8},
        {"district": "Pendik Kurtköy", "lat": 40.9180, "lon": 29.3050, "weight": 8},
        {"district": "Pendik Merkez / Tersane", "lat": 40.8950, "lon": 29.2550, "weight": 6},
        {"district": "Kartal Soğanlık / Organize", "lat": 40.9150, "lon": 29.2050, "weight": 7},
        {"district": "Sultanbeyli Ticaret Merkezi", "lat": 40.9680, "lon": 29.2680, "weight": 6},
        {"district": "Sancaktepe Samandıra", "lat": 40.9920, "lon": 29.2280, "weight": 6},
        {"district": "Maltepe Gülsuyu / Cevizli", "lat": 40.9350, "lon": 29.1550, "weight": 5},
        {"district": "Ataşehir Ferhatpaşa / İçerenköy", "lat": 40.9820, "lon": 29.1280, "weight": 5},
        {"district": "Ümraniye İMES / Dudullu OSB", "lat": 41.0080, "lon": 29.1650, "weight": 6},
    ]

    hub_assignments = []
    for hub in commercial_hubs:
        hub_assignments.extend([hub] * hub["weight"])
    while len(hub_assignments) < config.NUM_CUSTOMERS:
        hub_assignments.append(rng.choice(commercial_hubs))
    hub_assignments = hub_assignments[:config.NUM_CUSTOMERS]
    rng.shuffle(hub_assignments)

    tw_bands = [
        (30.0, 210.0),
        (90.0, 280.0),
        (160.0, 360.0),
        (240.0, 450.0),
        (300.0, 540.0),
    ]

    customers = []
    for idx in range(1, config.NUM_CUSTOMERS + 1):
        hub = hub_assignments[idx - 1]
        lat = round(hub["lat"] + rng.gauss(0, 0.009), 5)
        lon = round(hub["lon"] + rng.gauss(0, 0.011), 5)
        lon = max(29.0800, min(29.4150, lon))
        min_lat = min_safe_land_latitude(lon)
        lat = max(min_lat, min(41.0350, lat))

        dist_from_depot = haversine_road_distance_km(depot["lat"], depot["lon"], lat, lon)
        travel_from_depot_min = (dist_from_depot / config.AVG_SPEED_KMH) * 60.0

        band = tw_bands[(idx - 1) % len(tw_bands)]
        jitter_early = rng.randint(-15, 20)
        e_i = max(round(travel_from_depot_min + 10.0), band[0] + jitter_early)
        window_width = rng.randint(150, 220)
        l_i = min(config.SHIFT_END_MIN - 45.0, e_i + window_width)

        demand_kg = float(rng.randrange(60, 210, 10))
        service_time_min = float(rng.choice([8, 10, 12, 15]))

        customers.append({
            "id": idx,
            "type": "customer",
            "name": f"Müşteri-{idx:02d} ({hub['district']})",
            "district": hub["district"],
            "lat": lat,
            "lon": lon,
            "demand_kg": demand_kg,
            "service_time_min": service_time_min,
            "tw_early_min": float(e_i),
            "tw_late_min": float(l_i),
        })

    station_specs = [
        {"id": 66, "name": "CS-66 Tuzla İçmeler DC (120kW)", "district": "Tuzla", "lat": 40.8620, "lon": 29.3150},
        {"id": 67, "name": "CS-67 Pendik Kurtköy Viaport DC (120kW)", "district": "Pendik", "lat": 40.9250, "lon": 29.3120},
        {"id": 68, "name": "CS-68 Kartal E-5 Kavşağı DC (120kW)", "district": "Kartal", "lat": 40.9120, "lon": 29.2120},
        {"id": 69, "name": "CS-69 Sancaktepe TEM Koridoru DC (120kW)", "district": "Sancaktepe", "lat": 40.9850, "lon": 29.2350},
        {"id": 70, "name": "CS-70 Ataşehir İçerenköy Hal DC (120kW)", "district": "Ataşehir", "lat": 40.9760, "lon": 29.1180},
        {"id": 71, "name": "CS-71 Ümraniye Dudullu OSB DC (120kW)", "district": "Ümraniye", "lat": 41.0050, "lon": 29.1680},
    ]

    charging_stations = []
    for st in station_specs:
        charging_stations.append({
            "id": st["id"],
            "type": "charging_station",
            "name": st["name"],
            "district": st["district"],
            "lat": st["lat"],
            "lon": st["lon"],
            "power_kw": config.CHARGING_POWER_KW,
            "demand_kg": 0.0,
            "service_time_min": 0.0,
            "tw_early_min": config.SHIFT_START_MIN,
            "tw_late_min": config.SHIFT_END_MIN,
        })

    all_nodes = [depot] + customers + charging_stations
    all_nodes.sort(key=lambda x: x["id"])
    num_total_nodes = len(all_nodes)

    distance_matrix = [[0.0] * num_total_nodes for _ in range(num_total_nodes)]
    time_matrix = [[0.0] * num_total_nodes for _ in range(num_total_nodes)]

    for i in range(num_total_nodes):
        for j in range(num_total_nodes):
            if i == j:
                continue
            d_km = haversine_road_distance_km(
                all_nodes[i]["lat"], all_nodes[i]["lon"],
                all_nodes[j]["lat"], all_nodes[j]["lon"]
            )
            t_min = round((d_km / config.AVG_SPEED_KMH) * 60.0, 3)
            distance_matrix[i][j] = d_km
            time_matrix[i][j] = t_min

    dataset = {
        "metadata": {
            "project": "PROJECT EVRPTW - Istanbul Anatolian Side Logistics Corridor",
            "seed": seed,
            "num_customers": config.NUM_CUSTOMERS,
            "num_charging_stations": config.NUM_CHARGING_STATIONS,
            "battery_capacity_kwh": config.BATTERY_CAPACITY_KWH,
            "min_soc_kwh": config.MIN_SOC_KWH,
            "vehicle_payload_capacity_kg": config.VEHICLE_PAYLOAD_CAPACITY_KG,
            "charging_power_kw": config.CHARGING_POWER_KW,
            "total_demand_kg": sum(c["demand_kg"] for c in customers),
        },
        "depot": depot,
        "customers": customers,
        "charging_stations": charging_stations,
        "nodes": all_nodes,
        "distance_matrix_km": distance_matrix,
        "time_matrix_min": time_matrix,
    }

    if output_path:
        try:
            with open(output_path, "w", encoding="utf-8") as f:
                json.dump(dataset, f, ensure_ascii=False, indent=2)
        except OSError:
            pass

    return dataset


if __name__ == "__main__":
    data = generate_istanbul_evrptw_instance(config.RANDOM_SEED, "/tmp/dataset_65.json")
    print(f"Total Nodes: {len(data['nodes'])} (1 Depot, {len(data['customers'])} Customers, {len(data['charging_stations'])} Stations)")
    print(f"Total Customer Demand: {data['metadata']['total_demand_kg']} kg")
