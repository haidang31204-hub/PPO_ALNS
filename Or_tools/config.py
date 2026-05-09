import os

# Set up
DEPOT_ID = 2524
AVG_SPEED_KMH = 30
TEST_ONE_DAY = False
TEST_DATE_STR = "2023-03-16"  # Format: YYYY-MM-DD

# file path
BASE_DATA_DIR = "CleanData"
MATRIX_OUTPUT_DIR = "DistTimeMatrixOutput"
MASTER_DATA_DIR = "data_processing/MasterData"
OUTPUT_RESULT_DIR = f"results/{DEPOT_ID}"

# file path templates config
FILE_SPLIT_ORDER = f"Split_TransportOrder_{DEPOT_ID}.csv"
FILE_TIME_MATRIX = f"time_matrix_type_{{}}_mins_{DEPOT_ID}.csv"
FILE_DIST_MATRIX = f"distance_matrix_{DEPOT_ID}.csv"
FILE_TRUCK_MASTER = "TruckMaster.csv"
# 3. OSRM & NETWORK CONFIG

OSRM_BASE_URL = "http://router.project-osrm.org"
# Max node per 1 request 
OSRM_BATCH_SIZE = 60 
REQUEST_DELAY = 1.0 
REQUEST_TIMEOUT = 30

COL_CUSTOMER_ID = 'Customer'
COL_ORDER_ID = 'TransportOrder' 
COL_WEIGHT = 'KGM'
COL_VOLUME = 'CBM'
COL_LAT = 'CusLat'
COL_LON = 'CusLong'
COL_DWELL_TIME = 'DwellTime' #hours

# Truck types, time, cost config
NUM_TRUCKS_PER_TYPE = 10  

MAX_ROUTE_DURATION_MIN = 10 * 60 

GLOBAL_HORIZON_MIN = 24 * 60 + 4 * 60 
LATE_PENALTY_COST = 5000 

SPAN_COST_COEF = 1

DEFAULT_DWELL_HOURS_PER_ORDER = 0.5

BASE_SERVICE_TIME_MINUTES = 15 
VARIABLE_TIME_PER_TON_MINUTES = 2 

#Or-tools solver config
SOLVER_TIME_LIMIT_SEC = 40
LOG_SEARCH = True
MAP_ZOOM_START = 11
MAP_TILES = 'cartodbpositron' # 'OpenStreetMap', 'cartodbpositron', etc.