import os
import pandas as pd
import math
import config
from data_structure import VehicleType, VRPData

def time_str_to_minutes(t_str):
    if pd.isna(t_str) or str(t_str).strip() == '': return None
    try:
        t_str = str(t_str).strip()
        if ':' in t_str:
            parts = t_str.split(':')
            return int(parts[0]) * 60 + int(parts[1])
        return None
    except: return None

def parse_allowed_trucks(truck_str):
    if pd.isna(truck_str) or str(truck_str).strip() == '': return []
    clean_str = str(truck_str).replace('{', '').replace('}', '').replace('"', '')
    return [t.strip() for t in clean_str.split(',') if t.strip()]

# Data model creation function
def create_data_model(split_order_file, distance_matrix_file, truck_master_file):
    print("Loading Data and Create Data Model Object")
    
    df_orders = pd.read_csv(split_order_file)
    df_dist_matrix = pd.read_csv(distance_matrix_file, index_col=0)
    df_trucks = pd.read_csv(truck_master_file)
    
    df_dist_matrix.index = df_dist_matrix.index.astype(str)
    df_dist_matrix.columns = df_dist_matrix.columns.astype(str)
    
    daily_customers = df_orders['Customer'].astype(str).unique().tolist()
    valid_locations = [loc for loc in ['Depot'] + daily_customers if loc in df_dist_matrix.index]
    
    df_dist_matrix = df_dist_matrix.loc[valid_locations, valid_locations]
    locations = df_dist_matrix.columns.tolist()

# vehicles list and time matrices list
    vehicles_list = []
    time_matrices_list = []
    
    for idx, row in df_trucks.iterrows():
        type_id = int(idx)
        v_type = VehicleType(
            type_id=int(idx),
            name=str(row['TruckName']),
            capacity_kg=int(row['CapacityKg']),
            capacity_cbm=int(row['CapacityCbm'] * 1000),
            fixed_cost=int(row.get('FixedCost', 0)),
            cost_per_km=int(row.get('CostPerKm', 0)),
            cost_per_hour=int(row.get('CostPerHour', 0)),
            count=config.NUM_TRUCKS_PER_TYPE
        )
        for _ in range(v_type.count):
            vehicles_list.append(v_type)
            
        t_filename = config.FILE_TIME_MATRIX.format(type_id)
        t_path = os.path.join(config.MATRIX_OUTPUT_DIR, t_filename)
        
        if os.path.exists(t_path):
            df_t = pd.read_csv(t_path, index_col=0)
            df_t.index = df_t.index.astype(str)
            df_t.columns = df_t.columns.astype(str)
            df_t = df_t.loc[valid_locations, valid_locations]
            time_matrices_list.append(df_t.round().astype(int).values.tolist())
        else:
            print(f" No file found: {t_filename}. Distance/30kmh as fallback for time matrix.")
            fallback = (df_dist_matrix / (30 * 1000 / 60)).round().astype(int).values.tolist()
            time_matrices_list.append(fallback)
    
    truck_name_to_indices = {}
    for v_idx, v_obj in enumerate(vehicles_list):
        if v_obj.name not in truck_name_to_indices:
            truck_name_to_indices[v_obj.name] = []
        truck_name_to_indices[v_obj.name].append(v_idx)

    demands_kgm = [0]
    demands_cbm = [0]
    dwell_times = [0] 
    time_windows = [[[0, 1440 * 2]]] 
    allowed_vehicles = [list(range(len(vehicles_list)))] 
    order_ids_list = [[]]
    
    depot_lat = df_orders.iloc[0]['DepotLat'] if 'DepotLat' in df_orders.columns else 0
    depot_lon = df_orders.iloc[0]['DepotLong'] if 'DepotLong' in df_orders.columns else 0
    node_coordinates = [(depot_lat, depot_lon)]
    
    coords_map = df_orders.drop_duplicates(subset=['Customer']).set_index('Customer')[['CusLat', 'CusLong']].to_dict('index')

    for location_id in locations[1:]:
        customer_orders = df_orders[df_orders['Customer'] == int(location_id)]
        
        demands_kgm.append(int(math.ceil(customer_orders['KGM'].sum())))
        demands_cbm.append(int(customer_orders['CBM'].sum()))

        if 'TransportOrder' in customer_orders.columns:
            current_oids = customer_orders['TransportOrder'].astype(str).tolist()
        elif 'SO' in customer_orders.columns:
             current_oids = customer_orders['SO'].astype(str).tolist()
        else:
            current_oids = [f"Row_{i}" for i in customer_orders.index]
        order_ids_list.append(current_oids)

        first_order = customer_orders.iloc[0]
        windows_list = []
        s1 = time_str_to_minutes(first_order.get('Beginning1'))
        e1 = time_str_to_minutes(first_order.get('Ending1'))
        s2 = time_str_to_minutes(first_order.get('Beginning2'))
        e2 = time_str_to_minutes(first_order.get('Ending2'))
        
        raw_dwell = first_order.get('DwellTime')
        if pd.notna(raw_dwell):
            dwell_minutes = int(round(float(raw_dwell) * 60))
        else:
            dwell_minutes = int(config.DEFAULT_DWELL_HOURS_PER_ORDER * 60)
        dwell_times.append(dwell_minutes)

        if s1 is not None and e1 is not None:
            if e1 < s1: e1 += 1440
            windows_list.append([s1, e1])
        if s2 is not None and e2 is not None:
            if e2 < s2: e2 += 1440
            windows_list.append([s2, e2])
        if not windows_list:
            windows_list = [[0, 1440 * 2]]
        
        time_windows.append(windows_list)

        raw_allowed = first_order.get('AllowedTrucks')
        allowed_names = parse_allowed_trucks(raw_allowed)
        valid_indices = []
        if not allowed_names:
            valid_indices = list(range(len(vehicles_list)))
        else:
            for name in allowed_names:
                if name in truck_name_to_indices:
                    valid_indices.extend(truck_name_to_indices[name])
            if not valid_indices:
                valid_indices = list(range(len(vehicles_list)))
        allowed_vehicles.append(valid_indices)

        coords = coords_map.get(int(location_id), {})
        node_coordinates.append((coords.get('CusLat', 0), coords.get('CusLong', 0)))
    
    return VRPData(
        distance_matrix=df_dist_matrix.round().astype(int).values.tolist(),
        time_matrices=time_matrices_list, 
        locations=locations,
        node_coordinates=node_coordinates,
        demands_kg=demands_kgm,
        demands_cbm=demands_cbm,
        time_windows=time_windows,
        dwell_times=dwell_times,
        allowed_vehicles=allowed_vehicles,
        order_ids=order_ids_list,
        vehicles=vehicles_list,
        depot_index=0
    )