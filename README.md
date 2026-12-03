# PSE.G104 – Quản lý hoạt động bán vé và lịch chiếu

Bản tích hợp demo nội bộ **0.2.0** ghép lập lịch suất chiếu, giao dịch vé, tra cứu và in lại vé trên Flask và SQLite. Giao diện phục vụ khách mua trực tuyến, thu ngân, người lập lịch và quản lý rạp. Bản chạy dùng một tiến trình Waitress trên máy cài.

## Chạy demo trên Windows

Môi trường đã kiểm tra gồm Windows 64-bit, Python 3.12.16, SQLite 3.53.1, Flask 3.1.3, Waitress 3.0.2 và pytest 8.4.2. Schema dùng bảng STRICT nên cần SQLite từ 3.37.0.

Mở PowerShell ở thư mục gốc kho mã sau khi lấy nhánh integration-demo-v0.2.

~~~powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m scripts.seed_shared_demo
.\.venv\Scripts\python.exe run.py
~~~

Mở [giao diện demo](http://127.0.0.1:5000/) hoặc [điểm kiểm tra trạng thái](http://127.0.0.1:5000/health). Dừng máy chủ bằng Ctrl+C. Có thể đổi cổng bằng CINEMA_PORT trước khi chạy ứng dụng.

Script tạo hai suất đã công bố trong ngày, một phòng 10 ghế, hai phim và bốn tài khoản. Tất cả tài khoản mẫu dùng mật khẩu **PSE104-demo-local** trên máy cài. Có thể đặt CINEMA_DEMO_PASSWORD trước khi chạy seed để dùng mật khẩu khác. Mật khẩu được lưu dưới dạng băm.

| Tài khoản | Thao tác trên giao diện |
|---|---|
| demo_customer | Chọn suất, giữ ghế trực tuyến, xác nhận thanh toán mô phỏng và nhận mã vé. |
| demo_cashier | Bán vé tại quầy, tra cứu bằng mã vé hoặc mã giao dịch và mô phỏng in lại. |
| demo_scheduler | Tạo, sửa, công bố hoặc hủy suất theo quyền lập lịch. |
| demo_manager | Hủy suất đã có vé hợp lệ và chuyển các vé liên quan sang Cần hoàn hoặc đổi. |

SQLite dùng data/cinema.db theo mặc định. Nếu đã có dữ liệu bản cũ, chọn một tệp mới bằng CINEMA_DB rồi chạy lại seed và ứng dụng với cùng đường dẫn. Seed từ chối ghi vào cơ sở dữ liệu đã có dữ liệu nghiệp vụ.

~~~powershell
$env:CINEMA_DB = "$PWD\data\cinema-demo-0.2.db"
.\.venv\Scripts\python.exe -m scripts.seed_shared_demo
.\.venv\Scripts\python.exe run.py
~~~

Đặt FLASK_SECRET_KEY để giữ phiên đăng nhập qua các lần khởi động máy chủ. Khi chưa cấu hình, ứng dụng tạo khóa mới mỗi lần chạy. Tài khoản mẫu, thanh toán mô phỏng và thao tác in lại mô phỏng dành cho bản demo nội bộ.

## Luồng trình diễn

1. Tra lịch đã công bố theo phim, ngày hoặc mã suất. Giao diện có thông báo khi thiếu tiêu chí, không tìm thấy suất hoặc không tải được lịch.
2. Đăng nhập bằng tài khoản khách hoặc thu ngân, chọn từ 1 đến 8 ghế và giữ cả đơn. Hạn chung là 5 phút tại quầy hoặc 10 phút trực tuyến. Nếu một ghế vừa được giữ hoặc đã bán, ứng dụng từ chối giữ và tải lại trạng thái ghế.
3. Xác nhận hoặc từ chối thanh toán mô phỏng. Khi mất phản hồi, trạng thái **Cần kiểm tra** hướng người dùng tra lại đơn. Lần gửi lại dùng cùng mã giao dịch nếu chưa nhận kết quả thao tác trước.
4. Thu ngân tra mã vé hoặc mã giao dịch. Khi vé còn hợp lệ, chọn **In lại** để kiểm tra giữ nguyên mã vé và cập nhật số lần in lại.
5. Người lập lịch tạo và công bố suất. Người quản lý có thể hủy suất đã bán vé với lý do, chuyển vé sang **Cần hoàn hoặc đổi**.

## Mã nguồn và API

| Vị trí | Chức năng |
|---|---|
| app/__init__.py, app/demo.py | Khởi tạo ứng dụng, phiên đăng nhập, vai trò và giao diện. |
| app/templates/, app/static/ | Trang đăng nhập, tra lịch, giao dịch vé và quản lý suất. |
| app/write_queue.py | Ghi mốc thời gian và xếp lượt ngay khi ứng dụng nhận thao tác có thể ghi. Luồng ghi cùng tiến trình xử lý theo lượt để yêu cầu hết hạn đến sau không vượt xác nhận đến trước. |
| app/modules/schedule/ | Lập lịch, kiểm tra xung đột, công bố và hủy. |
| ticket_transaction/ | Chọn ghế, giữ ghế, xác nhận thanh toán mô phỏng và phát vé. |
| app/modules/ticket_lookup/ | Tra cứu lịch, tra vé, in lại mô phỏng. |
| db/schema.sql, app/database.py | Schema SQLite dùng chung, phiên bản 1. Kết nối bật khóa ngoại, WAL và busy_timeout. |
| scripts/seed_shared_demo.py, run.py | Dữ liệu demo và lệnh chạy Waitress. |

| Mô-đun | Endpoint chính |
|---|---|
| Kiểm tra trạng thái | GET /health |
| Phiên và giao diện | GET /, GET /login, POST /login, POST /logout |
| Schedule | POST /api/showtimes, PUT /api/showtimes/{id}, POST /api/showtimes/{id}/publish, POST /api/showtimes/{id}/cancel, GET /api/showtimes/published |
| Ticket Transaction | GET /api/shows/{id}/seats, POST /api/orders/hold, POST /api/orders/{code}/pay, GET /api/orders/{code} |
| Ticket Lookup | GET /api/lookup/showtimes, GET /api/lookup/tickets, POST /api/lookup/tickets/reprint |

## Kiểm tra bản tích hợp

Từ thư mục gốc, chạy hai bộ kiểm tra tự động bằng Python của môi trường ảo.

~~~powershell
.\.venv\Scripts\python.exe -m pytest -q tests
Push-Location ticket_transaction
try { ..\.venv\Scripts\python.exe -m unittest discover -s tests -v } finally { Pop-Location }
~~~

Bản 0.2.0 đạt **36 ca tự động** gồm 24 ca ở thư mục tests và 12 ca của mô-đun giao dịch vé. Ca hồi quy kiểm tra yêu cầu xác nhận ở giây 599 được ghi trước yêu cầu hết hạn ở giây 600. Chi tiết phạm vi smoke test, nguồn mã và phần bàn giao nằm trong [hồ sơ phiên bản demo](Phien_ban_demo.md) và [báo cáo kết quả xây dựng](C5_Ket_qua_xay_dung.docx).

## Phạm vi tiếp theo

Triển khai quản trị phim, phòng và sơ đồ ghế (FR-01–02), xử lý hoàn/đổi vé (FR-17–18) và báo cáo doanh thu/tỷ lệ lấp đầy (FR-19–20). Hoàn thiện quyền và nhật ký cho các chức năng bổ sung. Mục 5.2 dùng commit bản chạy để ghi nhận kết quả theo 20 FR và 9 NFR của Chương 3, gồm phép đo hiệu năng và kết quả thử trên điện thoại thực tế.

[Mở nhánh tích hợp 0.2.0 trên kho chính](https://github.com/minhminh05mm/CNPM/tree/integration-demo-v0.2)
