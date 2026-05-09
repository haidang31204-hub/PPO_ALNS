from dataclasses import dataclass, field
from typing import List, Optional

# VEHICLE
@dataclass(frozen=True)
class VehicleType:
    type_id: int            
    name: str               
    capacity_kg: int        
    capacity_cbm: int       
    fixed_cost: int         
    cost_per_km: int        
    cost_per_hour: int      
    count: int              

@dataclass
class VRPData:
    
    distance_matrix: List[List[int]]
    time_matrices: List[List[List[int]]]

    locations: List[str]            
    node_coordinates: List[tuple]   
    
    demands_kg: List[int]
    demands_cbm: List[int]
    time_windows: List[List[List[int]]] 
    dwell_times: List[int]              
    allowed_vehicles: List[List[int]]   
    order_ids: List[List[str]]  
    vehicles: List[VehicleType] = field(default_factory=list)
    
    depot_index: int = 0
    @property
    def num_vehicles(self) -> int:
        return len(self.vehicles)
    @property
    def num_locations(self) -> int:
        return len(self.locations)
    @property
    def vehicle_capacities_kg(self) -> List[int]:
        return [v.capacity_kg for v in self.vehicles]
    @property
    def vehicle_capacities_cbm(self) -> List[int]:
        return [v.capacity_cbm for v in self.vehicles]
    @property
    def vehicle_names(self) -> List[str]:
        return [v.name for v in self.vehicles]