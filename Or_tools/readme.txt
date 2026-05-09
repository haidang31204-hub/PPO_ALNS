# VRPTW Optimization Solver

A Python-based Vehicle Routing Problem solver with Time Windows, featuring OSRM integration for real-world distances, Google OR-Tools for optimization, and comprehensive visualization (Maps, Gantt Charts).

## 1. Prerequisites
Python 3.8 or higher.
Internet connection (for OSRM API calls).
Key Configuration (config.py)

DEPOT_ID: Target depot to solve.
TEST_DATE_STR: Specific date to solve (YYYY-MM-DD).
NUM_TRUCKS_PER_TYPE: Fleet size limit.
LATE_PENALTY_COST: Weight of soft time window violations.

## 2. Installation
Install the required dependencies:

pip install -r requirements.txt

## 3. Project Structure & Data
Ensure your folders and files match the paths defined in config.py:
config.py: Main configuration (Depot ID, Dates, Constraints).
CleanData/: Place your order file here (e.g., Split_TransportOrder_2510.csv).
data_processing/MasterData/: Place your truck file here (TruckMaster.csv).
DistTimeMatrixOutput/: (Auto-generated) Stores distance/time matrices.
results/: (Auto-generated) Stores output CSVs, Maps, and Plots.

## 4. How to Run
Step 1: Generate Distance & Time Matrices
Fetches real-world road data from OSRM. Run this once or whenever new customer locations are added.

python distance_matrix.py

Note: This script uses the public OSRM server. If it fails due to timeouts, wait a few minutes or adjust REQUEST_DELAY in config.py.
Step 2: Run the Optimizer
Solves the routing problem and generates visualizations.

python main.py

## 5. Outputs

Check the results/{DEPOT_ID}/ folder for:
CSVs: route_summary_*.csv (KPIs) and stop_details_*.csv (Itinerary).
Map: map_*.html (Interactive route map with coverage hulls).
Plots: Inside results/.../plots/:
gantt_*.png: Just-in-Time schedule visualization.
load_profile_*.png: Vehicle capacity utilization.

