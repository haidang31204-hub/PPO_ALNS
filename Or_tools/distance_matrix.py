import pandas as pd
import requests
import numpy as np
import os
import polyline
import folium
import time
from math import radians, cos, sin, asin, sqrt
import config 

class DistanceMatrixCalculator:
    def __init__(self, order_csv_path: str, truck_csv_path: str = None):

        self.order_csv_path = order_csv_path
        self.truck_csv_path = truck_csv_path
        
        self.osrm_table_url = f"{config.OSRM_BASE_URL}/table/v1/driving/"

        self.nodes = self._load_and_parse_nodes()
        self._cached_distance_array_meters = None 
        self.BATCH_SIZE = config.OSRM_BATCH_SIZE
        self.REQUEST_DELAY = config.REQUEST_DELAY
        self.TIMEOUT = config.REQUEST_TIMEOUT

    def _load_and_parse_nodes(self):
        try:
            df = pd.read_csv(self.order_csv_path)
        except Exception as e:
            raise Exception(f"Input error reading orders: {e}")

        depot_info = df.iloc[0]
        lat_col = 'DepotLat' if 'DepotLat' in df.columns else 'Depot_Lat'
        lon_col = 'DepotLong' if 'DepotLong' in df.columns else 'Depot_Long'
        
        depot_node = {
            'ID': 'Depot',
            'Lat': float(depot_info[lat_col]),
            'Long': float(depot_info[lon_col]),
            'Type': 'Depot'
        }

        # Group customers
        unique_customers = df.groupby('Customer').agg({
            'CusLat': 'first',
            'CusLong': 'first'
        }).reset_index()

        customer_nodes = []
        for _, row in unique_customers.iterrows():
            customer_nodes.append({
                'ID': str(int(row['Customer'])),
                'Lat': float(row['CusLat']),
                'Long': float(row['CusLong']),
                'Type': 'Customer'
            })

        return [depot_node] + customer_nodes

    def _calculate_haversine_subset(self, src_nodes, dst_nodes):
        """Tính khoảng cách Haversine dự phòng khi API lỗi"""
        matrix = np.zeros((len(src_nodes), len(dst_nodes)))
        for i, src in enumerate(src_nodes):
            for j, dst in enumerate(dst_nodes):
                lat1, lon1 = radians(src['Lat']), radians(src['Long'])
                lat2, lon2 = radians(dst['Lat']), radians(dst['Long'])
                dlon = lon2 - lon1
                dlat = lat2 - lat1
                a = sin(dlat/2)**2 + cos(lat1) * cos(lat2) * sin(dlon/2)**2
                c = 2 * asin(sqrt(a))
                matrix[i][j] = c * 6371 * 1000 * 1.3 
        return matrix

    def _fetch_chunk_with_retry(self, src_nodes, dst_nodes, max_retries=3):
        all_chunk_nodes = src_nodes + dst_nodes
        coords_str = ";".join([f"{n['Long']},{n['Lat']}" for n in all_chunk_nodes])
        
        src_indices = ";".join([str(i) for i in range(len(src_nodes))])
        dst_indices = ";".join([str(i + len(src_nodes)) for i in range(len(dst_nodes))])
        
        request_url = f"{self.osrm_table_url}{coords_str}?sources={src_indices}&destinations={dst_indices}&annotations=distance"
        
        for attempt in range(max_retries):
            try:
                time.sleep(self.REQUEST_DELAY)
                response = requests.get(request_url, timeout=self.TIMEOUT)
                if response.status_code == 200:
                    data = response.json()
                    return np.array(data['distances'])
                elif response.status_code == 429:
                    print(f"    [429] Server busy. Retrying in {2*(attempt+1)}s...")
                    time.sleep(2 * (attempt + 1))
                else:
                    print(f"    [API Error] Status {response.status_code}. Retrying...")
            except requests.exceptions.RequestException as e:
                print(f"    [Net Error] {e}. Attempt {attempt+1}/{max_retries}")
                time.sleep(2 * (attempt + 1))
        return None

    def _fetch_full_matrix_batched(self):
        n = len(self.nodes)
        full_matrix = np.zeros((n, n))
        
        print(f"  > Starting batch processing for {n} nodes...")
        print(f"  > Config: Batch Size={self.BATCH_SIZE}, Delay={self.REQUEST_DELAY}s")
        
        for i in range(0, n, self.BATCH_SIZE):
            src_chunk = self.nodes[i : i + self.BATCH_SIZE]
            for j in range(0, n, self.BATCH_SIZE):
                dst_chunk = self.nodes[j : j + self.BATCH_SIZE]
                print(f"    - Processing Chunk: Rows {i}-{i+len(src_chunk)} | Cols {j}-{j+len(dst_chunk)}...", end="\r")
                chunk_matrix = self._fetch_chunk_with_retry(src_chunk, dst_chunk)
                if chunk_matrix is not None:
                    full_matrix[i : i + len(src_chunk), j : j + len(dst_chunk)] = chunk_matrix
                else:
                    print(f"\n    [CRITICAL] Chunk fail. Filling with Haversine.")
                    fallback_matrix = self._calculate_haversine_subset(src_chunk, dst_chunk)
                    full_matrix[i : i + len(src_chunk), j : j + len(dst_chunk)] = fallback_matrix
        
        print("\n  > Matrix download complete.")
        full_matrix = np.nan_to_num(full_matrix, nan=1e9)
        return full_matrix

    def _load_fleet_speeds(self):
        if not self.truck_csv_path or not os.path.exists(self.truck_csv_path):
            print(f"  [Warning] Truck CSV path missing: {self.truck_csv_path}. Using default speed {config.AVG_SPEED_KMH}km/h.")
            return [float(config.AVG_SPEED_KMH)] 

        try:
            df_truck = pd.read_csv(self.truck_csv_path)

            col_name = 'AverageSpeedKmH' if 'AverageSpeedKmH' in df_truck.columns else 'SpeedKmH'
            if col_name in df_truck.columns:
                speeds = df_truck[col_name].astype(float).tolist()
                return speeds
            else:
                 print(f"  [Warning] Column 'AverageSpeedKmH' not found. Using default {config.AVG_SPEED_KMH}.")
                 return [float(config.AVG_SPEED_KMH)]
        except Exception as e:
            print(f"  [Error] Reading truck speeds: {e}")
            return [float(config.AVG_SPEED_KMH)]

    def calculate_matrices(self):
        """
        Returns:
            dist_matrix_meters (np.ndarray): 2D array [N, N]
            super_time_matrix (np.ndarray): 3D array [NumVehicles, N, N] (Minutes)
        """
        # 1. Get Distance Matrix (meters)
        if self._cached_distance_array_meters is None:
            self._cached_distance_array_meters = self._fetch_full_matrix_batched()
        else:
            print("  > Using cached raw distances...")

        dist_array = self._cached_distance_array_meters

        speeds_kmh = self._load_fleet_speeds()
        num_vehicle_types = len(speeds_kmh)
        num_nodes = dist_array.shape[0]
        

        print(f"  > Building Super Time Matrix for {num_vehicle_types} vehicle types...")
        super_time_matrix = np.zeros((num_vehicle_types, num_nodes, num_nodes))

        for idx, speed_kmh in enumerate(speeds_kmh):
            speed_mpm = speed_kmh * 1000.0 / 60.0
            if speed_mpm <= 0.1: speed_mpm = 0.1 
            
            time_matrix_v = dist_array / speed_mpm
            super_time_matrix[idx] = time_matrix_v
            
        return dist_array, super_time_matrix

    def export_demo_map(self, output_file='real_route.html'):
        if not self.nodes: return
        depot = self.nodes[0]
        m = folium.Map(location=[depot['Lat'], depot['Long']], zoom_start=12, tiles='CartoDB positron')
        bounds = []
        for node in self.nodes:
            loc = [node['Lat'], node['Long']]
            bounds.append(loc)
            if node['Type'] == 'Depot':
                folium.Marker(loc, popup=f"Depot: {node['ID']}", icon=folium.Icon(color='red', icon='home')).add_to(m)
            else:
                folium.CircleMarker(loc, radius=3, color='blue', fill=True, fill_opacity=0.7).add_to(m)
        if bounds:
            m.fit_bounds(bounds)
        m.save(output_file)
        print(f"  > Map exported: {output_file}")


if __name__ == "__main__":
    ORDER_FILE = os.path.join(config.BASE_DATA_DIR, config.FILE_SPLIT_ORDER)
    TRUCK_FILE = os.path.join(config.MASTER_DATA_DIR, config.FILE_TRUCK_MASTER)
    OUTPUT_DIR = config.MATRIX_OUTPUT_DIR

    DIST_FILE_OUT = os.path.join(OUTPUT_DIR, config.FILE_DIST_MATRIX)
    TIME_FILE_OUT_TEMPLATE = os.path.join(OUTPUT_DIR, f"time_matrix_type_{{}}_mins_{config.DEPOT_ID}.csv")
    MAP_FILE_OUT = os.path.join(OUTPUT_DIR, f"map_visualization_{config.DEPOT_ID}.html")

    DRAW_MAP = True
    
    if os.path.exists(ORDER_FILE):
        print(">>> DISTANCE MATRIX GENERATOR (USING CONFIG) <<<")
        print(f"Order File: {ORDER_FILE}")
        
        calculator = DistanceMatrixCalculator(ORDER_FILE, TRUCK_FILE)
        
        dist_matrix, super_time_matrix = calculator.calculate_matrices()
        node_ids = [n['ID'] for n in calculator.nodes]
        if not os.path.exists(OUTPUT_DIR): os.makedirs(OUTPUT_DIR)
        
        # 4. Distance Matrix
        df_dist = pd.DataFrame(dist_matrix, index=node_ids, columns=node_ids)
        df_dist.to_csv(DIST_FILE_OUT)
        print(f"  > Saved Distance Matrix: {DIST_FILE_OUT}")
        
        # Time Matrix
        
        avg_time_matrix = super_time_matrix[0] 
        df_time = pd.DataFrame(avg_time_matrix, index=node_ids, columns=node_ids)

        MAIN_TIME_FILE_PATH = os.path.join(OUTPUT_DIR, config.FILE_TIME_MATRIX)
        df_time.to_csv(MAIN_TIME_FILE_PATH)
        print(f"  > Saved Main Time Matrix (Type 0): {MAIN_TIME_FILE_PATH}")

        num_vehicle_types = super_time_matrix.shape[0]
        if num_vehicle_types > 1:
             for i in range(num_vehicle_types):
                time_layer = super_time_matrix[i]
                df_t = pd.DataFrame(time_layer, index=node_ids, columns=node_ids)
                out_name = TIME_FILE_OUT_TEMPLATE.format(i)
                df_t.to_csv(out_name)
                print(f"    - Saved extra time matrix type {i}: {out_name}")

        if DRAW_MAP:
            calculator.export_demo_map(MAP_FILE_OUT)
            
        print(">>> Processing complete. <<<")
    else:
        print(f" Critical files missing.")
        print(f" Looking for Order File at: {ORDER_FILE}")
        print(f" Please check your 'config.py' paths.")