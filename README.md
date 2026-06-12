# Hệ Thống Tối Ưu Hóa Lộ Trình Vận Tải Bằng Thuật Toán PPO-ALNS & Google OR-Tools

Dự án này là Hệ thống Hỗ trợ Ra quyết định (DSS) nhằm thiết kế mạng lưới và lộ trình phân phối tối ưu cho bài toán Vehicle Routing Problem with Time Windows (VRPTW). Mô hình giải quyết bài toán định tuyến điều vận phức tạp với các ràng buộc thực tế khắt khe như đội xe hỗn hợp (Heterogeneous Fleet), tải trọng đa chiều (KGM, CBM), cửa sổ thời gian (Time Windows) và các giới hạn về khu vực cấm tải trọng.

## 🚀 Tính Năng Cốt Lõi (Key Features)
* **Học Tăng Cường Sâu (DRL):** Tích hợp mạng `Proximal Policy Optimization (PPO)` làm bộ điều khiển thượng tầng (Meta-policy) để quyết định thông minh việc lựa chọn cặp toán tử Phá hủy - Sửa chữa theo thời gian thực.
* **Thuật toán ALNS (Adaptive Large Neighborhood Search):** Lõi Metaheuristic mạnh mẽ tích hợp các cơ chế chấp nhận nghiệm (Simulated Annealing, Record-to-Record Travel) giúp vượt bẫy tối ưu cục bộ.
* **Tối Ưu Hóa Công Nghiệp (Google OR-Tools):** Giải pháp lõi phục vụ triển khai thực tế, sử dụng thuật toán Guided Local Search kết hợp với ràng buộc CP (Constraint Programming) để đảm bảo tuân thủ chuẩn SLA.
* **Tích hợp Dữ liệu Thực tế (OSRM):** Gọi API Open Source Routing Machine để trích xuất ma trận thời gian và khoảng cách đường bộ thực tế (hỗ trợ routing polyline) thay vì dùng khoảng cách đường chim bay.
* **Phân Tích Độ Nhạy (Sensitivity Analysis):** Tự động đánh giá và lập báo cáo tác động của chi phí phạt trễ giờ (Late Penalty) và chi phí cố định (Fixed Cost) lên tổng chi phí và quy mô đội xe.
* **Báo cáo Trực quan:** Tự động tạo bản đồ bao lồi (Convex Hull) và lộ trình chi tiết bằng `Folium` (HTML), xuất biểu đồ Gantt thời gian hoạt động và đồ thị Learning Curve (`matplotlib`).

## 📂 Cấu Trúc Thư Mục (Project Structure)
| Tên File / Thư Mục | Chức Năng |
| :--- | :--- |
| `config.py` | Chứa toàn bộ các siêu tham số (Depot ID, Penalty value, Tải trọng, Cấu hình PPO/ALNS). |
| `distance_matrix.py` | Kịch bản trích xuất siêu tốc ma trận khoảng cách/thời gian thực tế từ OSRM API. |
| `main.py` | Vòng lặp tối ưu chính sử dụng bộ giải Google OR-Tools và script huấn luyện tác tử PPO. |
| `run_baseline.py` | Vòng lặp tối ưu thay thế chạy mô hình ALNS truyền thống (Roulette-wheel) làm đối chứng. |
| `ppo/vrptwenv.py` | Môi trường tương tác MDP (Gymnasium) chuẩn hóa các hàm Trạng thái, Hành động và Phần thưởng (Reward). |
| `alns/` | Thư mục chứa lõi heuristic gồm các tiêu chí dừng (`stop/`) và chấp nhận nghiệm (`accept/`). |
| `sensitivity_analysis.py` | Công cụ chạy thực nghiệm động, trích xuất báo cáo điểm hội tụ độ nhạy Penalty. |
| `plot_results.py` | Cỗ máy trích xuất báo cáo log chi tiết và vẽ đồ thị hộp phân phối hành vi. |
| `export_solution.py` | Xử lý hình học không gian, xuất bản đồ HTML Folium và tóm tắt KPI lộ trình. |

## ⚙️ Hướng Dẫn Cài Đặt (Installation)
Clone dự án về máy:
   ```bash
   git clone <your-repo-link>
   cd <your-project-folder>
