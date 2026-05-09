# --- START OF FILE sensitivity_analysis.py ---

import os
import pandas as pd
import matplotlib.pyplot as plt
import seaborn as sns
from ortools.constraint_solver import routing_enums_pb2
from ortools.constraint_solver import pywrapcp

# Import from project modules
import config
from input_data import create_data_model

# ==========================================
# 1. CORE SOLVER FUNCTION
# ==========================================

def _setup_and_solve_vrp(penalty_val=None, fixed_cost_multiplier=1.0, depot_id=None, date_str=None):
    """
    Internal helper function to setup and solve the VRP model with modified parameters.
    
    Args:
        penalty_val (int): Overrides LATE_PENALTY_COST. If None, uses config default.
        fixed_cost_multiplier (float): Multiplies vehicle fixed costs. Default 1.0.
        depot_id (int): ID of the depot to test. Defaults to config.DEPOT_ID if None.
        date_str (str): Date to test. Defaults to config.TEST_DATE_STR if None.
    
    Returns:
        dict: Metrics {Cost, FleetSize, LateMinutes} or None if failed.
    """
    
    # Use defaults from config if not provided
    if depot_id is None: depot_id = config.DEPOT_ID
    if date_str is None: date_str = config.TEST_DATE_STR

    temp_file = None 
    
    # --- A. DATA PREPARATION ---
    # Construct filename dynamically to ensure it matches the requested depot_id
    # This avoids the OSError by ensuring we use a string, not a module object
    file_name = f"Split_TransportOrder_{depot_id}.csv" 
    split_order_file = os.path.join(config.BASE_DATA_DIR, file_name)
    
    distance_matrix_file = os.path.join(config.MATRIX_OUTPUT_DIR, config.FILE_DIST_MATRIX) # Note: assumes dist matrix matches depot
    truck_master_file = os.path.join(config.MASTER_DATA_DIR, config.FILE_TRUCK_MASTER)
    
    # Load and Filter Data
    try:
        if not os.path.exists(split_order_file):
            print(f"[Error] File not found: {split_order_file}")
            return None

        df_all = pd.read_csv(split_order_file)
        
        # Ensure date format matches
        # Try converting column to string to match config format if needed, 
        # but usually direct string comparison works if data is clean.
        df_daily = df_all[df_all['DeliveryDate'] == date_str]
        
        if df_daily.empty:
            print(f"[Warning] No orders found for date {date_str} in {file_name}")
            return None

        # Create unique temp file name to avoid collisions
        temp_file = f"temp_sens_{depot_id}_{penalty_val}_{fixed_cost_multiplier}.csv"
        df_daily.to_csv(temp_file, index=False)

        vrp_data = create_data_model(temp_file, distance_matrix_file, truck_master_file)
        
        # Cleanup temp file immediately after loading data model
        if os.path.exists(temp_file):
            os.remove(temp_file)
            temp_file = None

    except Exception as e:
        print(f"[Data Error] {e}")
        if temp_file and os.path.exists(temp_file): 
            os.remove(temp_file)
        return None

    if not vrp_data or vrp_data.num_locations <= 1:
        print("[Warning] VRP Data empty or only depot present.")
        return None

    # --- B. APPLY FIXED COST MULTIPLIER ---
    # Apply before creating routing model
    if fixed_cost_multiplier != 1.0:
        for v in vrp_data.vehicles:
            fixed_cost = fixed_cost * fixed_cost_multiplier

    # --- C. INIT ROUTING MODEL ---
    manager = pywrapcp.RoutingIndexManager(vrp_data.num_locations, vrp_data.num_vehicles, vrp_data.depot_index)
    routing = pywrapcp.RoutingModel(manager)

    # --- D. DEFINE COST CALLBACKS ---
    # 1. Arc Cost (Distance) & Fixed Cost
    for i, vehicle in enumerate(vrp_data.vehicles):
        def vehicle_cost_callback(from_index, to_index, v=vehicle):
            from_node = manager.IndexToNode(from_index)
            to_node = manager.IndexToNode(to_index)
            dist_km = vrp_data.distance_matrix[from_node][to_node] / 1000.0
            return int(dist_km * v.cost_per_km)
        
        cost_index = routing.RegisterTransitCallback(vehicle_cost_callback)
        routing.SetArcCostEvaluatorOfVehicle(cost_index, i)
        routing.SetFixedCostOfVehicle(int(vehicle.fixed_cost), i)

    # 2. Time Callback
    time_callback_indices = []
    for i, vehicle in enumerate(vrp_data.vehicles):
        matrix = vrp_data.time_matrices[vehicle.type_id]
        def time_callback(from_index, to_index, m=matrix):
            from_node = manager.IndexToNode(from_index)
            to_node = manager.IndexToNode(to_index)
            return int(m[from_node][to_node] + vrp_data.dwell_times[from_node])
        time_callback_indices.append(routing.RegisterTransitCallback(time_callback))

    # --- E. ADD DIMENSIONS ---
    
    # 1. Capacity Dimensions (KGM & CBM)
    def demand_kgm_callback(from_index):
        return int(vrp_data.demands_kg[manager.IndexToNode(from_index)])
    kgm_index = routing.RegisterUnaryTransitCallback(demand_kgm_callback)
    routing.AddDimensionWithVehicleCapacity(kgm_index, 0, vrp_data.vehicle_capacities_kg, True, 'KGM')

    def demand_cbm_callback(from_index):
        return int(vrp_data.demands_cbm[manager.IndexToNode(from_index)])
    cbm_index = routing.RegisterUnaryTransitCallback(demand_cbm_callback)
    routing.AddDimensionWithVehicleCapacity(cbm_index, 0, vrp_data.vehicle_capacities_cbm, True, 'CBM')

    # 2. Time Dimension & Penalty Configuration
    routing.AddDimensionWithVehicleTransits(
        time_callback_indices, 
        1440 * 2, 
        config.GLOBAL_HORIZON_MIN, 
        False, 
        'Time'
    )
    time_dimension = routing.GetDimensionOrDie('Time')

    # Add Span Cost (Labor Cost)
    for i, vehicle in enumerate(vrp_data.vehicles):
        cost_per_min = int(vehicle.cost_per_hour / 60)
        time_dimension.SetSpanCostCoefficientForVehicle(cost_per_min, i)

    # --- APPLY PENALTY (SENSITIVITY VARIABLE) ---
    actual_penalty = penalty_val if penalty_val is not None else config.LATE_PENALTY_COST
    
    for location_idx, time_window_list in enumerate(vrp_data.time_windows):
        index = manager.NodeToIndex(location_idx)
        if location_idx != 0:
            routing.VehicleVar(index).SetValues(vrp_data.allowed_vehicles[location_idx])
        
        if not time_window_list: continue
        
        desired_start = min(w[0] for w in time_window_list)
        desired_end = max(w[1] for w in time_window_list)
        
        if location_idx == vrp_data.depot_index:
            time_dimension.CumulVar(index).SetRange(desired_start, desired_end)
        else:
            time_dimension.CumulVar(index).SetRange(desired_start, config.GLOBAL_HORIZON_MIN)
            # Apply Sensitivity Penalty Here
            time_dimension.SetCumulVarSoftUpperBound(index, desired_end, actual_penalty)

    # 3. Route Duration (Safety Constraint)
    routing.AddDimensionWithVehicleTransits(
        time_callback_indices, 0, config.MAX_ROUTE_DURATION_MIN, True, 'RouteDuration'
    )

    # --- F. SOLVE ---
    search_parameters = pywrapcp.DefaultRoutingSearchParameters()
    search_parameters.first_solution_strategy = routing_enums_pb2.FirstSolutionStrategy.PATH_CHEAPEST_ARC
    search_parameters.local_search_metaheuristic = routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
    
    # Use config time limit or slightly less for sensitivity loop
    search_parameters.time_limit.FromSeconds(30) 

    solution = routing.SolveWithParameters(search_parameters)

    # --- G. EXTRACT METRICS ---
    if solution:
        total_late_min = 0
        active_vehicles = 0
        
        for vehicle_id in range(vrp_data.num_vehicles):
            index = routing.Start(vehicle_id)
            if not routing.IsEnd(solution.Value(routing.NextVar(index))):
                active_vehicles += 1
            
            while not routing.IsEnd(index):
                node_index = manager.IndexToNode(index)
                arrival_time = solution.Value(time_dimension.CumulVar(index))
                
                if node_index != 0 and vrp_data.time_windows[node_index]:
                    desired_end = max(w[1] for w in vrp_data.time_windows[node_index])
                    if arrival_time > desired_end:
                        total_late_min += (arrival_time - desired_end)
                index = solution.Value(routing.NextVar(index))

        return {
            "Total_Cost": solution.ObjectiveValue(),
            "Late_Minutes": total_late_min,
            "Fleet_Size": active_vehicles
        }
    return None


# ==========================================
# 2. ANALYSIS RUNNERS
# ==========================================

def run_penalty_analysis(depot_id, date_str):
    """Experiment 1: Impact of Time Window Strictness"""
    print(f"\n[1/2] Running PENALTY SENSITIVITY for Depot {depot_id} on {date_str}...")
    
    # Logarithmic scale for penalties
    penalties = [10, 50, 100, 500, 1000, 5000, 10000, 50000]
    results = []
    
    print("-" * 65)
    print(f"{'Penalty':<10} | {'Cost':<15} | {'Late (min)':<12} | {'Fleet':<5}")
    print("-" * 65)

    for p in penalties:
        res = _setup_and_solve_vrp(penalty_val=p, depot_id=depot_id, date_str=date_str)
        if res:
            print(f"{p:<10} | {res['Total_Cost']:<15} | {res['Late_Minutes']:<12} | {res['Fleet_Size']:<5}")
            res['Penalty_Value'] = p
            results.append(res)
    
    # Save & Plot
    if results:
        df = pd.DataFrame(results)
        df.to_csv(f"sensitivity_penalty_{depot_id}.csv", index=False)
        _plot_penalty_chart(df)
    else:
        print("[Error] No results generated for Penalty Analysis.")

def run_fixed_cost_analysis(depot_id, date_str):
    """Experiment 2: Impact of Fixed Cost on Fleet Sizing"""
    print(f"\n[2/2] Running FIXED COST SENSITIVITY for Depot {depot_id} on {date_str}...")
    
    # Multipliers: from 10% cost to 1000% cost
    multipliers = [0.1, 0.5, 1.0, 2.0, 5.0, 10.0]
    results = []
    
    print("-" * 65)
    print(f"{'Multiplier':<10} | {'Fleet Size':<12} | {'Total Cost':<15}")
    print("-" * 65)

    for m in multipliers:
        res = _setup_and_solve_vrp(fixed_cost_multiplier=m, depot_id=depot_id, date_str=date_str)
        if res:
            print(f"{m:<10} | {res['Fleet_Size']:<12} | {res['Total_Cost']:<15}")
            res['Multiplier'] = m
            results.append(res)
            
    # Save & Plot
    if results:
        df = pd.DataFrame(results)
        df.to_csv(f"sensitivity_fixedcost_{depot_id}.csv", index=False)
        _plot_fixed_cost_chart(df)
    else:
        print("[Error] No results generated for Fixed Cost Analysis.")

# ==========================================
# 3. PLOTTING HELPERS
# ==========================================

def _plot_penalty_chart(df):
    try:
        sns.set(style="whitegrid")
        fig, ax1 = plt.subplots(figsize=(10, 6))

        color = 'tab:blue'
        ax1.set_xlabel('Late Penalty Cost (Log Scale)', fontsize=12)
        ax1.set_ylabel('Total Objective Cost', color=color, fontsize=12)
        ax1.plot(df['Penalty_Value'], df['Total_Cost'], color=color, marker='o', linewidth=2)
        ax1.tick_params(axis='y', labelcolor=color)
        ax1.set_xscale('log')

        ax2 = ax1.twinx()
        color = 'tab:red'
        ax2.set_ylabel('Total Late Violation (Minutes)', color=color, fontsize=12)
        ax2.plot(df['Penalty_Value'], df['Late_Minutes'], color=color, marker='s', linestyle='--', linewidth=2)
        ax2.tick_params(axis='y', labelcolor=color)

        plt.title('Sensitivity Analysis: Impact of Time Window Strictness', fontsize=14, pad=20)
        plt.tight_layout()
        plt.savefig('sensitivity_penalty_plot.png', dpi=300)
        print(">> Penalty plot saved to 'sensitivity_penalty_plot.png'")
        # plt.show() # Uncomment if running in notebook/GUI
    except Exception as e:
        print(f"[Plot Error] Could not generate Penalty plot: {e}")

def _plot_fixed_cost_chart(df):
    try:
        sns.set(style="whitegrid")
        fig, ax1 = plt.subplots(figsize=(10, 6))

        color = 'tab:green'
        ax1.set_xlabel('Fixed Cost Multiplier (x Baseline)', fontsize=12)
        ax1.set_ylabel('Fleet Size (Vehicles)', color=color, fontsize=12)
        ax1.plot(df['Multiplier'], df['Fleet_Size'], color=color, marker='D', linewidth=2)
        ax1.tick_params(axis='y', labelcolor=color)
        
        # Force integer ticks for vehicles
        from matplotlib.ticker import MaxNLocator
        ax1.yaxis.set_major_locator(MaxNLocator(integer=True))

        ax2 = ax1.twinx()
        color = 'tab:blue'
        ax2.set_ylabel('Total Objective Cost', color=color, fontsize=12)
        ax2.plot(df['Multiplier'], df['Total_Cost'], color=color, marker='o', linestyle='--', linewidth=2)
        ax2.tick_params(axis='y', labelcolor=color)

        plt.title('Sensitivity Analysis: Impact of Fixed Cost on Fleet Sizing', fontsize=14, pad=20)
        plt.tight_layout()
        plt.savefig('sensitivity_fixedcost_plot.png', dpi=300)
        print(">> Fixed Cost plot saved to 'sensitivity_fixedcost_plot.png'")
        # plt.show() # Uncomment if running in notebook/GUI
    except Exception as e:
        print(f"[Plot Error] Could not generate Fixed Cost plot: {e}")

# ==========================================
# 4. MAIN ENTRY POINT
# ==========================================

if __name__ == "__main__":
    # Use configuration from config.py
    TARGET_DEPOT = config.DEPOT_ID
    TARGET_DATE = config.TEST_DATE_STR
    
    print(f"=== SENSITIVITY ANALYSIS SUITE ===")
    print(f"Target: Depot {TARGET_DEPOT} | Date: {TARGET_DATE}")
    
    # Run Experiment 1
    run_penalty_analysis(TARGET_DEPOT, TARGET_DATE)
    
    # Run Experiment 2
    run_fixed_cost_analysis(TARGET_DEPOT, TARGET_DATE)
    
    print("\n=== ALL ANALYSES COMPLETE ===")