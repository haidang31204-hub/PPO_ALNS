import pandas as pd
import folium
from folium.features import DivIcon
import os
import random
import requests
import time
import polyline
import numpy as np
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
from scipy.spatial import ConvexHull
import config
from data_structure import VRPData


def get_distinct_colors(n):
    return [f'#{random.randint(0,180):02x}{random.randint(0,180):02x}{random.randint(0,180):02x}' for _ in range(n)]

def format_minutes_to_time(minutes):
    if minutes is None: return ""
    hours = int(minutes // 60)
    mins = int(minutes % 60)
    days = hours // 24
    display_hours = hours % 24
    if days > 0:
        return f"{display_hours:02d}:{mins:02d} (+{days}d)"
    return f"{display_hours:02d}:{mins:02d}"

def create_numbered_icon(number, color):
    return DivIcon(
        icon_size=(28, 28), icon_anchor=(14, 14),
        html=f"""<div style="background-color: {color}; color: white; border-radius: 50%; width: 28px; height: 28px; 
            display: flex; justify-content: center; align-items: center; font-weight: bold; 
            font-family: Arial; border: 2px solid white; box-shadow: 2px 2px 4px rgba(0,0,0,0.4);">
            {number}</div>"""
    )

def get_route_geometry_from_osrm(points, max_retries=3):
    if len(points) < 2: return None
    coords_str = ";".join([f"{lon},{lat}" for lat, lon in points])
    url = f"http://router.project-osrm.org/route/v1/driving/{coords_str}?overview=full&geometries=polyline"
    for attempt in range(max_retries):
        try:
            response = requests.get(url, timeout=15)
            if response.status_code == 200 and response.json()['code'] == 'Ok':
                return response.json()['routes'][0]['geometry']
        except: time.sleep(1)
    return None

def calculate_node_metrics(data: VRPData, from_node, to_node, arrival_time, time_window, vehicle_id):
    dist_km = data.distance_matrix[from_node][to_node] / 1000.0
    vehicle = data.vehicles[vehicle_id]
    matrix = data.time_matrices[vehicle.type_id]
    
    travel_time_h = matrix[from_node][to_node] / 60.0
    dwell_h = data.dwell_times[from_node] / 60.0
    
    op_cost = (dist_km * vehicle.cost_per_km) + ((travel_time_h + dwell_h) * vehicle.cost_per_hour)
    
    desired_end = max(w[1] for w in time_window) if time_window else 1440*3
    late_minutes = max(0, arrival_time - desired_end)
    penalty_cost = late_minutes * config.LATE_PENALTY_COST
    
    return int(op_cost), int(penalty_cost), dist_km

def get_allowed_truck_names(data, node_index):
    allowed_ids = data.allowed_vehicles[node_index]
    if len(allowed_ids) == data.num_vehicles: return "{All}"
    allowed_names = sorted(list(set([data.vehicles[i].name for i in allowed_ids])))
    return "{" + ", ".join(allowed_names) + "}"

def generate_gantt_chart(df_details, output_path):
    plt.figure(figsize=(16, 8))
    vehicles = df_details['VehicleID'].unique()
    
    y_ticks = []
    y_labels = []
    
    for idx, v_id in enumerate(vehicles):
        vehicle_data = df_details[df_details['VehicleID'] == v_id].sort_values('StopOrder')
        y_ticks.append(idx)
        v_name = vehicle_data.iloc[0]['VehicleType']
        y_labels.append(f"Xe {v_id} ({v_name})")

        start_node = vehicle_data[vehicle_data['StopOrder'] == 0]
        if start_node.empty: continue
        
        current_time_cursor = start_node.iloc[0]['Arrival_Min'] 
        
        for _, row in vehicle_data.iterrows():
            if row['StopOrder'] == 0: continue
            
            arrival = row['Arrival_Min']
            wait = row['Wait_Min']
            service_start = row['Service_Start_Min']
            service_dur = row['Service_Duration_Min']
            
            drive_duration = arrival - current_time_cursor
            if drive_duration > 0:
                plt.barh(idx, drive_duration, left=current_time_cursor, 
                         color='skyblue', edgecolor='grey', height=0.4, alpha=0.9,
                         label='Driving' if idx==0 and row['StopOrder']==1 else "")
            if wait > 0:
                plt.barh(idx, wait, left=arrival, color='orange', hatch='///', 
                         height=0.4, alpha=0.6, label='Waiting' if idx==0 and row['StopOrder']==1 else "")
            if service_dur > 0:
                plt.barh(idx, service_dur, left=service_start, color='green', 
                         edgecolor='black', height=0.6, label='Service' if idx==0 and row['StopOrder']==1 else "")
            
            current_time_cursor = service_start + service_dur

    plt.yticks(y_ticks, y_labels)
    plt.xlabel('Time (Minutes from midnight)')
    plt.title('Vehicle Schedule (Just-in-Time)')
    plt.grid(True, axis='x', linestyle='--', alpha=0.5)
    
    patches = [mpatches.Patch(color='skyblue', label='Driving'),
               mpatches.Patch(color='orange', hatch='///', label='Waiting'),
               mpatches.Patch(color='green', label='Service')]
    plt.legend(handles=patches, loc='upper right')
    plt.tight_layout()
    plt.savefig(output_path)
    plt.close()
    print(f"  > Saved Gantt Chart: {output_path}")

def generate_load_profile(df_summary, output_path):
    plt.figure(figsize=(12, 6))
    df_plot = df_summary.sort_values('VehicleID')
    x = range(len(df_plot))
    plt.bar(x, df_plot['Capacity_KGM'], color='lightgray', label='Capacity (kg)', width=0.6)
    bars = plt.bar(x, df_plot['Total_Load_KGM'], color='teal', label='Actual Load (kg)', width=0.4)
    for idx, rect in enumerate(bars):
        height = rect.get_height()
        cap = df_plot.iloc[idx]['Capacity_KGM']
        percent = (height / cap * 100) if cap > 0 else 0
        plt.text(rect.get_x() + rect.get_width()/2., height, f'{percent:.1f}%', ha='center', va='bottom')
    plt.xticks(x, df_plot['VehicleID'].apply(lambda z: f"Vehicle {z}"))
    plt.title('Load Profile')
    plt.legend()
    plt.tight_layout()
    plt.savefig(output_path)
    plt.close()
    print(f"  > Saved Load Profile: {output_path}")

def validate_solution(vrp_data, summary_df, details_df):

    print("\nVALIDATION REPORT")
    errors = []
    warnings = []
    
    # 1. Check Capacity
    overloaded = summary_df[summary_df['Total_Load_KGM'] > summary_df['Capacity_KGM']]
    if not overloaded.empty:
        errors.append(f"CRITICAL: Có {len(overloaded)} xe bị quá tải tải trọng!")
        for _, row in overloaded.iterrows():
            errors.append(f"  - Xe {row['VehicleID']}: Load {row['Total_Load_KGM']} > Cap {row['Capacity_KGM']}")

    # 2. Check Time Logic
    vehicles = details_df['VehicleID'].unique()
    for v in vehicles:
        route = details_df[details_df['VehicleID'] == v].sort_values('StopOrder')
        prev_dep = -1
        for _, row in route.iterrows():
            if prev_dep != -1:
                if row['Arrival_Min'] < prev_dep - 1:
                    errors.append(f"TIMING ERROR: Xe {v} Stop {row['StopOrder']} đến lúc {row['Arrival_Min']} "
                                  f"trước khi rời điểm cũ lúc {prev_dep}")
            prev_dep = row['Service_Start_Min'] + row['Service_Duration_Min']
    
    # 3. Check Unassigned Orders
    total_orders_input = sum(len(ids) for ids in vrp_data.order_ids if ids)
    total_orders_output = details_df['Num_Orders'].sum()
    
    if total_orders_output < total_orders_input:
        warnings.append(f"WARNING: {total_orders_input - total_orders_output} Dropped!")

    if not errors:
        print("PASSED: Valid result.")
    else:
        print("FAILED: Critical issues found:")
        for e in errors: print(e)
        
    if warnings:
        print("WARNINGS:")
        for w in warnings: print(w)


def export_solution_to_csv_and_map(data: VRPData, manager, routing, solution, depot_id, 
                                   time_dimension, kgm_dimension, cbm_dimension, 
                                   delivery_date, output_dir="results"):
    
    print(f"Exporting result for {delivery_date}")
    os.makedirs(output_dir, exist_ok=True)
    plot_dir = os.path.join(output_dir, "plots")
    os.makedirs(plot_dir, exist_ok=True)
    
    detailed_results = []
    summary_results = []
    vehicle_routes = {} 
    
    for vehicle_id in range(data.num_vehicles):
        index = routing.Start(vehicle_id)
        if routing.IsEnd(solution.Value(routing.NextVar(index))):
            continue 
            
        route_nodes = []
        route_poly = [] 
        route_seq_ids = []
        
        total_op_cost = 0
        total_penalty_cost = 0
        total_dist_km = 0 
        
        # BACK-CALCULATION
        next_index = solution.Value(routing.NextVar(index))
        next_node = manager.IndexToNode(next_index)
        depot_node = manager.IndexToNode(index)
        
        first_arrival = solution.Min(time_dimension.CumulVar(next_index))
        
        v_type = data.vehicles[vehicle_id].type_id
        travel_time_to_first = data.time_matrices[v_type][depot_node][next_node]
        real_start_time = max(0, first_arrival - travel_time_to_first)
        
        # DEPOT START
        loc_id = str(data.locations[depot_node])
        route_seq_ids.append(loc_id)
        
        route_nodes.append({
            'VehicleID': vehicle_id,
            'StopOrder': 0, 
            'LocationID': loc_id + "_Start",
            'List_Order_IDs': "START", 'Num_Orders': 0,
            'Latitude': data.node_coordinates[depot_node][0],
            'Longitude': data.node_coordinates[depot_node][1],
            'Allowed_Trucks': "{All}",
            
            # ETA
            'ETA': format_minutes_to_time(real_start_time),
            'Arrival_Min': real_start_time,
            'Wait_Min': 0, 'Service_Start_Min': real_start_time, 'Service_Duration_Min': 0,
            
            'TimeWindow': "N/A", 'Demand_KGM': 0, 'Demand_CBM': 0,
            'Segment_Dist_KM': 0, 'Segment_Cost': 0
        })
        route_poly.append((data.node_coordinates[depot_node][0], data.node_coordinates[depot_node][1]))
        
       # Node processing loop
        curr_index = routing.Start(vehicle_id)
        
        while not routing.IsEnd(curr_index):
            to_index = solution.Value(routing.NextVar(curr_index))
            if routing.IsEnd(to_index): break 
                
            to_node_index = manager.IndexToNode(to_index)
            from_node_index = manager.IndexToNode(curr_index)
            
            arrival_min = solution.Min(time_dimension.CumulVar(to_index))
            windows_list = data.time_windows[to_node_index]
            window_start = windows_list[0][0] if windows_list else 0
            
            wait_min = max(0, window_start - arrival_min)
            service_start_min = arrival_min + wait_min
            dwell_min = data.dwell_times[to_node_index]
            
            # Distance, Cost
            dist_km = data.distance_matrix[from_node_index][to_node_index] / 1000.0
            op_cost, pen_cost, _ = calculate_node_metrics(
                data, from_node_index, to_node_index, arrival_min, windows_list, vehicle_id
            )
            
            total_op_cost += op_cost
            total_penalty_cost += pen_cost
            total_dist_km += dist_km
            
            loc_id = str(data.locations[to_node_index])
            route_seq_ids.append(loc_id)
            window_strs = [f"{format_minutes_to_time(s)}-{format_minutes_to_time(e)}" for s, e in windows_list]
            
            route_nodes.append({
                'VehicleID': vehicle_id,
                'StopOrder': len(route_nodes),
                'LocationID': loc_id,
                'List_Order_IDs': ", ".join(data.order_ids[to_node_index]), 
                'Num_Orders': len(data.order_ids[to_node_index]),
                'Latitude': data.node_coordinates[to_node_index][0],
                'Longitude': data.node_coordinates[to_node_index][1],
                'Allowed_Trucks': get_allowed_truck_names(data, to_node_index),
                
                'ETA': format_minutes_to_time(arrival_min),
                'Arrival_Min': arrival_min,
                'Wait_Min': wait_min,
                'Service_Start_Min': service_start_min,
                'Service_Duration_Min': dwell_min,
                
                'TimeWindow': " / ".join(window_strs),
                'Demand_KGM': data.demands_kg[to_node_index],
                'Demand_CBM': data.demands_cbm[to_node_index] / 1000.0,
                'Segment_Dist_KM': round(dist_km, 2),
                'Segment_Cost': op_cost + pen_cost
            })
            route_poly.append((data.node_coordinates[to_node_index][0], data.node_coordinates[to_node_index][1]))
            
            curr_index = to_index

        # DEPOT END
        end_index = solution.Value(routing.NextVar(curr_index))
        end_node_index = manager.IndexToNode(end_index)
        
        arrival_at_depot = solution.Min(time_dimension.CumulVar(end_index))
        dist_km = data.distance_matrix[manager.IndexToNode(curr_index)][end_node_index] / 1000.0
        total_dist_km += dist_km
        
        route_seq_ids.append(str(data.locations[end_node_index]))
        route_nodes.append({
            'VehicleID': vehicle_id,
            'StopOrder': len(route_nodes),
            'LocationID': data.locations[end_node_index] + "_End",
            'List_Order_IDs': "END", 'Num_Orders': 0,
            'Latitude': data.node_coordinates[end_node_index][0],
            'Longitude': data.node_coordinates[end_node_index][1],
            'Allowed_Trucks': "{All}",
            'ETA': format_minutes_to_time(arrival_at_depot),
            'Arrival_Min': arrival_at_depot,
            'Wait_Min': 0, 'Service_Start_Min': arrival_at_depot, 'Service_Duration_Min': 0,
            'TimeWindow': "Full Day", 'Demand_KGM': 0, 'Demand_CBM': 0,
            'Segment_Dist_KM': round(dist_km, 2), 'Segment_Cost': 0
        })
        route_poly.append((data.node_coordinates[end_node_index][0], data.node_coordinates[end_node_index][1]))

        # Summary
        encoded_geometry = get_route_geometry_from_osrm(route_poly)
        sum_kgm = sum(n['Demand_KGM'] for n in route_nodes)
        sum_cbm = sum(n['Demand_CBM'] for n in route_nodes)
        
        current_vehicle = data.vehicles[vehicle_id]
        fixed_cost = current_vehicle.fixed_cost
        variable_cost = total_dist_km * current_vehicle.cost_per_km
        final_total_cost = fixed_cost + variable_cost + total_penalty_cost
        
        cap_kgm = current_vehicle.capacity_kg
        cap_cbm = current_vehicle.capacity_cbm / 1000.0
        
        summary_results.append({
            'RouteID': f'R_{delivery_date}_{vehicle_id}',
            'VehicleID': vehicle_id,
            'VehicleType': current_vehicle.name,
            'Num_Stops': len(route_nodes) - 2,
            'Total_Distance_KM': round(total_dist_km, 2),
            'Total_Duration_Min': arrival_at_depot - real_start_time,
            'Total_Load_KGM': sum_kgm,
            'Total_Load_CBM': sum_cbm,
            'Capacity_KGM': cap_kgm,
            'Capacity_CBM': cap_cbm,
            'Util_KGM_%': round((sum_kgm/cap_kgm)*100, 1) if cap_kgm > 0 else 0,
            'Util_CBM_%': round((sum_cbm/cap_cbm)*100, 1) if cap_cbm > 0 else 0,
            'Fixed_Cost': fixed_cost,
            'Variable_Cost': variable_cost,
            'Penalty_Cost': total_penalty_cost,
            'Total_Trip_Cost': final_total_cost,
            'Cost_Per_KG': round(final_total_cost/sum_kgm, 2) if sum_kgm > 0 else 0,
            'Simple_Route_Sequence': " -> ".join(route_seq_ids)
        })

        curr_kgm = sum_kgm
        for node in route_nodes:
            node['RouteID'] = f'R_{delivery_date}_{vehicle_id}'
            node['VehicleType'] = current_vehicle.name
            node['Route_Total_Cost'] = final_total_cost
            node['Load_On_Board'] = curr_kgm
            curr_kgm -= node['Demand_KGM']
            detailed_results.append(node)
            
        vehicle_routes[vehicle_id] = {'nodes': route_nodes, 'geometry': encoded_geometry}

    if not summary_results:
        print("  [INFO] Không có lời giải nào được sinh ra.")
        return

    # Export CSV
    summary_csv = f"route_summary_{depot_id}_{delivery_date}.csv"
    details_csv = f"stop_details_{depot_id}_{delivery_date}.csv"
    summary_path = os.path.join(output_dir, summary_csv)
    details_path = os.path.join(output_dir, details_csv)
    
    df_summary = pd.DataFrame(summary_results)
    df_details = pd.DataFrame(detailed_results)
    
    # Sort columns logic
    cols = list(df_details.columns)
    priority = ['RouteID', 'VehicleID', 'StopOrder', 'LocationID', 'ETA', 'Arrival_Min']
    reordered = priority + [c for c in cols if c not in priority]
    
    df_summary.to_csv(summary_path, index=False, encoding='utf-8-sig')
    df_details[reordered].to_csv(details_path, index=False, encoding='utf-8-sig')
    print(f"  > Saved CSVs: {summary_csv} & {details_csv}")

    # Generate Plots
    gantt_file = os.path.join(plot_dir, f"gantt_{depot_id}_{delivery_date}.png")
    load_file = os.path.join(plot_dir, f"load_profile_{depot_id}_{delivery_date}.png")
    generate_gantt_chart(df_details, gantt_file)
    generate_load_profile(df_summary, load_file)

    # Generate Map
    map_filename = f"map_{depot_id}_{delivery_date}.html"
    map_filepath = os.path.join(output_dir, map_filename)
    
    center_lat = df_details['Latitude'].mean() if not df_details.empty else 0
    center_lon = df_details['Longitude'].mean() if not df_details.empty else 0
    m = folium.Map(location=[center_lat, center_lon], zoom_start=11, tiles='cartodbpositron')
    colors = get_distinct_colors(len(vehicle_routes))
    
    depot_loc = data.node_coordinates[data.depot_index]
    folium.Marker(depot_loc, icon=folium.Icon(color='black', icon='warehouse', prefix='fa'), tooltip="DEPOT").add_to(m)
    
    for i, (v_id, route_data) in enumerate(vehicle_routes.items()):
        color = colors[i]
        # Hull
        points_hull = np.array([(n['Latitude'], n['Longitude']) for n in route_data['nodes']])
        if len(points_hull) >= 3:
            try:
                hull = ConvexHull(points_hull)
                folium.Polygon(points_hull[hull.vertices].tolist(), color=color, fill=True, fill_opacity=0.08, weight=0).add_to(m)
            except: pass
        
        # Line
        points = polyline.decode(route_data['geometry']) if route_data['geometry'] else [(n['Latitude'], n['Longitude']) for n in route_data['nodes']]
        folium.PolyLine(points, color='white', weight=5, opacity=0.8).add_to(m)
        folium.PolyLine(points, color=color, weight=3, opacity=0.9).add_to(m)
        
        # Marker
        for node in route_data['nodes']:
            if "Start" in node['LocationID'] or "End" in node['LocationID']: continue
            folium.Marker((node['Latitude'], node['Longitude']), icon=create_numbered_icon(node['StopOrder'], color), 
                          popup=f"Stop {node['StopOrder']}<br>ETA: {node['ETA']}").add_to(m)
            
    m.save(map_filepath)
    print(f"  > Saved Map: {map_filepath}")

    validate_solution(data, df_summary, df_details)