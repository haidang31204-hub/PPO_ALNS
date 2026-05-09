import pandas as pd
import os

# Ver 3: Added CBM conversion (m3 -> dm3)
class TransportOrderSplitter:
    def __init__(self, input_file_path, output_dir):
        self.input_file_path = input_file_path
        self.df = None
        self.output_dir = output_dir
        # Mapping đổi tên cột
        self.column_mapping = {
            'Shipping Point': 'Depot',
            'DepotLongitude': 'DepotLong',
            'DepotLatitude': 'DepotLat',
            'Ship to': 'Customer',
            'CusLongitude': 'CusLong',
            'CusLatitude': 'CusLat',
            'Planned Delivery Date': 'DeliveryDate',
            'Number of HUs': 'HUs',
            'Dwell Time': 'DwellTime',
            'Total Volume': 'CBM',
            'Total Weight': 'KGM'
            # Các cột DOW, Beginning1... giữ nguyên tên
        }

    def load_data(self):
        """Đọc file Aggregate"""
        if not os.path.exists(self.input_file_path):
            raise FileNotFoundError(f"Không tìm thấy file: {self.input_file_path}")
        print(f">>> Đang đọc file {self.input_file_path}...")
        self.df = pd.read_csv(self.input_file_path)

    def process_data(self):
        """Đổi tên cột và xử lý dữ liệu"""
        print(">>> Đang xử lý dữ liệu (Đổi tên & Quy đổi đơn vị)...")
        
        # 1. Đổi tên cột
        self.df.rename(columns=self.column_mapping, inplace=True)
        
        # 2. Convert ngày tháng
        if 'DeliveryDate' in self.df.columns:
            self.df['DeliveryDate'] = pd.to_datetime(self.df['DeliveryDate'])
            
        # 3. [MỚI] Quy đổi CBM: Nhân 1000 để chuyển m3 -> dm3 (lít)
        # Kiểm tra xem cột CBM có tồn tại không để tránh lỗi
        if 'CBM' in self.df.columns:
            # Fillna bằng 0 trước khi nhân để an toàn
            self.df['CBM'] = self.df['CBM'].fillna(0) * 1000.0
            print("    -> Đã nhân cột CBM với 1000.")
        
        # (Tùy chọn) Làm tròn số liệu để file gọn hơn
        if 'KGM' in self.df.columns:
            self.df['KGM'] = self.df['KGM'].fillna(0).round(2)

    def split_and_save(self):
        if 'Depot' not in self.df.columns:
            raise ValueError("Không tìm thấy cột 'Depot' (Shipping Point cũ) để chia tách.")

        unique_depots = self.df['Depot'].unique()
        print(f">>> Tìm thấy {len(unique_depots)} Depot: {unique_depots}")

        if not os.path.exists(self.output_dir):
            os.makedirs(self.output_dir)

        for depot in unique_depots:
            # Lọc dữ liệu cho từng Depot
            sub_df = self.df[self.df['Depot'] == depot].copy()
            
            # Sắp xếp theo ngày giao hàng
            if 'DeliveryDate' in sub_df.columns:
                sub_df = sub_df.sort_values(by='DeliveryDate', ascending=True)
            
            # Tạo tên file output
            safe_depot_name = str(depot).replace('/', '_').replace('\\', '_')
            output_name = f"{self.output_dir}/Split_TransportOrder_{safe_depot_name}.csv"
            
            # Xuất file
            sub_df.to_csv(output_name, index=False)
            print(f"    -> Đã xuất file: {output_name} ({len(sub_df)} dòng)")

    def run(self):
        self.load_data()
        self.process_data() # Gọi hàm xử lý mới
        self.split_and_save()

# --- PHẦN THỰC THI CODE ---
if __name__ == "__main__":
    # Đường dẫn đến file Aggregate
    DIR = "CleanData"
    input_aggregate_file = f"{DIR}/AggregateTransportOrder.csv"
    
    splitter = TransportOrderSplitter(input_aggregate_file, output_dir=DIR)
    splitter.run()