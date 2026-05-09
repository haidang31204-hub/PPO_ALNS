import pandas as pd
import os
from ortools.constraint_solver import routing_enums_pb2 
from ortools.constraint_solver import pywrapcp 
from export_solution import export_solution_to_csv_and_map
from input_data import create_data_model
import config

def main():
    split_order_file = os.path.join(config.BASE_DATA_DIR, config.FILE_SPLIT_ORDER)
    distance_matrix_file = os.path.join(config.MATRIX_OUTPUT_DIR, config.FILE_DIST_MATRIX)
    truck_master_file = os.path.join(config.MASTER_DATA_DIR, config.FILE_TRUCK_MASTER)

    df_all_orders = pd.read_csv(split_order_file)
    df_all_orders['DeliveryDate'] = pd.to_datetime(df_all_orders['DeliveryDate']).dt.date

    if config.TEST_ONE_DAY:
        unique_dates = [pd.to_datetime(config.TEST_DATE_STR).date()]
    else:
        unique_dates = df_all_orders['DeliveryDate'].unique()
    
    print(f"Optimizing for {config.DEPOT_ID}")
    
    for delivery_date in unique_dates:
        print(f"\n Processing for: {delivery_date}")
        
        df_daily_orders = df_all_orders[df_all_orders['DeliveryDate'] == delivery_date]
        daily_order_file_temp = f"temp_daily_orders_{config.DEPOT_ID}.csv"
        df_daily_orders.to_csv(daily_order_file_temp, index=False)
        
        # 1. Create Data Model
        vrp_data = create_data_model(daily_order_file_temp, distance_matrix_file, truck_master_file)
        
        os.remove(daily_order_file_temp)
        
        if not vrp_data or vrp_data.num_locations <= 1:
            print("No customers, skipping.")
            continue
            
        # 2. Init Routing
        manager = pywrapcp.RoutingIndexManager(vrp_data.num_locations,
                                               vrp_data.num_vehicles, 
                                               vrp_data.depot_index)
        routing = pywrapcp.RoutingModel(manager)

        # 3. Callbacks & Cost
        for i, vehicle in enumerate(vrp_data.vehicles):
            time_matrix_v = vrp_data.time_matrices[vehicle.type_id]
            def vehicle_cost_callback(from_index, to_index, v=vehicle, t_matrix=time_matrix_v):
                from_node = manager.IndexToNode(from_index)
                to_node = manager.IndexToNode(to_index)
                dist_km = vrp_data.distance_matrix[from_node][to_node] / 1000.0
                cost_dist = dist_km * v.cost_per_km

                travel_time_min = t_matrix[from_node][to_node]
                dwell_time_min = vrp_data.dwell_times[from_node]
                
                total_time_hours = (travel_time_min + dwell_time_min) / 60.0
                cost_time = total_time_hours * v.cost_per_hour
                return int(cost_dist + cost_time)
            cost_index = routing.RegisterTransitCallback(vehicle_cost_callback)
            routing.SetArcCostEvaluatorOfVehicle(cost_index, i)
            routing.SetFixedCostOfVehicle(int(vehicle.fixed_cost), i)
        
        # Time Callback indices
        time_callback_indices = []
        for i, vehicle in enumerate(vrp_data.vehicles):
            current_matrix = vrp_data.time_matrices[vehicle.type_id]
            
            def time_callback_for_vehicle(from_index, to_index, matrix=current_matrix):
                from_node = manager.IndexToNode(from_index)
                to_node = manager.IndexToNode(to_index)
                return int(matrix[from_node][to_node] + vrp_data.dwell_times[from_node])
            
            idx = routing.RegisterTransitCallback(time_callback_for_vehicle)
            time_callback_indices.append(idx)
        
        # Dimension: Time
        routing.AddDimensionWithVehicleTransits(
            time_callback_indices, 
            1440 * 2,  
            config.GLOBAL_HORIZON_MIN, 
            False,     
            'Time'
        )
        time_dimension = routing.GetDimensionOrDie('Time')

        # Dimension: RouteDuration (Max driving time)
        routing.AddDimensionWithVehicleTransits(
            time_callback_indices,
            0,
            config.MAX_ROUTE_DURATION_MIN,
            True,
            'RouteDuration'
        )
        
        # Span Cost Coefficient
        for i, vehicle in enumerate(vrp_data.vehicles):
            cost_per_min = int(vehicle.cost_per_hour / 60)
            span_coeff = cost_per_min
            time_dimension.SetSpanCostCoefficientForVehicle(span_coeff, i)

        # Constraints: Time Windows & Allowed Vehicles
        for location_idx, time_window_list in enumerate(vrp_data.time_windows):
            index = manager.NodeToIndex(location_idx)
            time_var = time_dimension.CumulVar(index)
            if location_idx != 0:
                routing.VehicleVar(index).SetValues(vrp_data.allowed_vehicles[location_idx])
            
            if not time_window_list: continue
            
            desired_start = min(w[0] for w in time_window_list)
            desired_end = max(w[1] for w in time_window_list)
            
            if location_idx == vrp_data.depot_index:
                time_dimension.CumulVar(index).SetRange(desired_start, desired_end)
            else:
                time_dimension.CumulVar(index).SetRange(desired_start, config.GLOBAL_HORIZON_MIN)
                time_dimension.SetCumulVarSoftUpperBound(index, desired_end, config.LATE_PENALTY_COST)
            if len(time_window_list) > 1:
                gap_start = time_window_list[0][1] 
                gap_end = time_window_list[1][0]   
                time_var.RemoveInterval(gap_start, gap_end)
        # 5. Load Dimensions
        def demand_kgm_callback(from_index):
            return int(vrp_data.demands_kg[manager.IndexToNode(from_index)])
        demand_kgm_index = routing.RegisterUnaryTransitCallback(demand_kgm_callback)
        routing.AddDimensionWithVehicleCapacity(
            demand_kgm_index, 0, vrp_data.vehicle_capacities_kg, True, 'KGM')
        def demand_cbm_callback(from_index):
            return int(vrp_data.demands_cbm[manager.IndexToNode(from_index)])
        demand_cbm_index = routing.RegisterUnaryTransitCallback(demand_cbm_callback)
        routing.AddDimensionWithVehicleCapacity(
            demand_cbm_index, 0, vrp_data.vehicle_capacities_cbm, True, 'CBM')
        
        # 6. Solve
        search_parameters = pywrapcp.DefaultRoutingSearchParameters()
        search_parameters.first_solution_strategy = (
            routing_enums_pb2.FirstSolutionStrategy.PATH_CHEAPEST_ARC)
        search_parameters.local_search_metaheuristic = (
            routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH)
        search_parameters.time_limit.FromSeconds(config.SOLVER_TIME_LIMIT_SEC)
        
        solution = routing.SolveWithParameters(search_parameters)

        if solution:
            print(f"Objective: {solution.ObjectiveValue()}")
            export_solution_to_csv_and_map(
                vrp_data, manager, routing, solution,                      
                depot_id=config.DEPOT_ID, 
                time_dimension=time_dimension,   
                kgm_dimension=routing.GetDimensionOrDie('KGM'),           
                cbm_dimension=routing.GetDimensionOrDie('CBM'),      
                delivery_date=str(delivery_date),
                output_dir=config.OUTPUT_RESULT_DIR
            )
        else:
            print(f'No solution found for {delivery_date}!')

if __name__ == '__main__':
    main()