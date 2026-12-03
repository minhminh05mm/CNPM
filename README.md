# PSE.G104 – Quản lý hoạt động bán vé và lịch chiếu

Bản **1.0.0** triển khai quy trình quản lý danh mục, lập lịch, bán vé, in/in lại, hoàn/đổi và báo cáo theo PSE.G104 SRS v1.1. Ứng dụng dùng Flask, SQLite và một tiến trình Waitress trên máy chạy.

## Chạy demo trên Windows

Môi trường đã kiểm tra gồm Windows 64-bit, Python 3.12.16, SQLite 3.53.1, Flask 3.1.3, Waitress 3.0.2 và pytest 8.4.2. Schema dùng bảng STRICT nên cần SQLite từ 3.37.0.

Mở PowerShell ở thư mục gốc kho mã sau khi lấy nhánh cinema-complete-v1.

~~~powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m scripts.seed_shared_demo
.\.venv\Scripts\python.exe run.py
~~~

Mở [giao diện demo](http://127.0.0.1:5000/) hoặc [điểm kiểm tra trạng thái](http://127.0.0.1:5000/health). Dừng máy chủ bằng Ctrl+C. Có thể đổi cổng bằng CINEMA_PORT trước khi chạy ứng dụng.

Script mặc định tạo 20 phim, 40 suất đã công bố ở nhiều ngày, ba phòng và năm tài khoản. Phòng lớn có 120 ghế. Trên thẻ phim, ngày khởi chiếu tại rạp là ngày của suất sớm nhất đã công bố, tính theo giờ Việt Nam. Nếu các suất kéo dài qua nhiều ngày, thẻ phim hiển thị thêm ngày của suất cuối đã công bố.

Tất cả tài khoản mẫu dùng mật khẩu **PSE104-demo-local** trên máy cài. Có thể đặt CINEMA_DEMO_PASSWORD trước khi chạy seed để dùng mật khẩu khác. Mật khẩu được lưu dưới dạng băm. Dùng --minimal với lệnh seed khi cần bộ dữ liệu nhỏ gồm hai suất và một phòng 10 ghế.

| Tài khoản | Thao tác trên giao diện |
|---|---|
| demo_customer | Mua vé trực tuyến, xem vé của mình và hoàn/đổi vé đủ điều kiện. |
| demo_cashier | Bán vé, in mô phỏng lần đầu, tra cứu theo mã vé hoặc mã giao dịch và in lại. |
| demo_scheduler | Tạo, sửa, công bố hoặc hủy suất theo quyền lập lịch. |
| demo_manager | Hủy suất đã có vé, xử lý hoàn/đổi theo A-06, xem lịch sử và báo cáo. |
| demo_admin | Quản trị phim, phòng chiếu, sơ đồ ghế và tài khoản. |

SQLite dùng data/cinema.db theo mặc định. Nếu đã có dữ liệu bản cũ, chọn một tệp mới bằng CINEMA_DB rồi chạy lại seed và ứng dụng với cùng đường dẫn. Seed từ chối ghi vào cơ sở dữ liệu đã có dữ liệu nghiệp vụ.

~~~powershell
$env:CINEMA_DB = "$PWD\data\cinema-v1-demo.db"
.\.venv\Scripts\python.exe -m scripts.seed_shared_demo
.\.venv\Scripts\python.exe run.py
~~~

Cơ sở dữ liệu từ Phuc-integration-demo dùng chung schema v1 và mở trực tiếp được. Nếu dữ liệu cũ chưa có quản trị viên, đặt CINEMA_DB trỏ vào tệp đó rồi chạy .\.venv\Scripts\python.exe -m scripts.create_admin để thêm tài khoản quản trị. Lệnh hỏi mật khẩu trong terminal.

Đặt FLASK_SECRET_KEY để giữ phiên đăng nhập qua các lần khởi động máy chủ. Khi chưa cấu hình, ứng dụng tạo khóa mới mỗi lần chạy. Tài khoản mẫu, thanh toán và in vé mô phỏng dành cho bản demo nội bộ.

## Luồng trình diễn

1. Tra lịch đã công bố theo phim, ngày hoặc mã suất. Giao diện có thông báo khi thiếu tiêu chí, không tìm thấy suất hoặc không tải được lịch.
2. Đăng nhập bằng tài khoản khách hoặc thu ngân. Chọn suất để mở sơ đồ có màn chiếu, các hàng ghế, lối đi và chú giải trạng thái. Chọn từ 1 đến 8 ghế rồi giữ cả đơn. Hạn chung là 5 phút tại quầy hoặc 10 phút trực tuyến. Nếu một ghế vừa được giữ hoặc đã bán, ứng dụng từ chối giữ và tải lại trạng thái ghế.
3. Xác nhận hoặc từ chối thanh toán mô phỏng. Khi mất phản hồi, trạng thái **Cần kiểm tra** hướng người dùng tra lại đơn. Lần gửi lại dùng cùng mã giao dịch nếu chưa nhận kết quả thao tác trước.
4. Thu ngân xác nhận giao dịch tại quầy và nhận kết quả lệnh in mô phỏng. Có thể bật mô phỏng lỗi in lần đầu, sau đó tra và in lại cùng mã vé. Khoản thu và số vé giữ nguyên.
5. Quản trị viên lưu phim, phòng và ghế. Người lập lịch công bố suất mới để chụp sơ đồ hiện hành. Quản lý hủy suất đã bán vé để chuyển các vé liên quan sang **Cần hoàn hoặc đổi** theo quy trình FR-03.
6. Khách hoặc quản lý vào **Hoàn và đổi vé**. Vé online hợp lệ, chưa in, chưa qua soát và còn ít nhất 45 phút có thể hoàn hoặc đổi. Quy ước suất tương đương của bản này là một suất khác của cùng phim, đã công bố và chưa bắt đầu. Khi đổi thành công, mã vé mới liên kết giao dịch gốc và báo cáo ghi giá mới.
7. Quản lý mở **Báo cáo** và chọn tổng hợp theo phim, suất hoặc ngày chiếu. Số liệu dùng giá vé và sơ đồ đã chụp tại suất, tính tại mốc chốt đang hiển thị.

## Mã nguồn và API

| Vị trí | Chức năng |
|---|---|
| app/__init__.py, app/demo.py | Khởi tạo ứng dụng, phiên đăng nhập, vai trò và giao diện. |
| app/templates/, app/static/ | Trang đăng nhập, tra lịch, giao dịch vé và quản lý suất. |
| app/write_queue.py | Ghi mốc thời gian và xếp lượt ngay khi ứng dụng nhận thao tác có thể ghi. Luồng ghi cùng tiến trình xử lý theo lượt để yêu cầu hết hạn đến sau không vượt xác nhận đến trước. |
| app/modules/schedule/ | Lập lịch, kiểm tra xung đột, công bố và hủy. |
| ticket_transaction/ | Chọn ghế, giữ ghế, xác nhận thanh toán mô phỏng và phát vé. |
| app/modules/ticket_lookup/ | Tra cứu lịch, tra vé, in lại mô phỏng. |
| app/modules/catalog.py | Danh mục phim, phòng, ghế và tài khoản. |
| app/modules/ticket_actions.py | Hoàn/đổi trực tuyến, ghi phiếu hoàn và lịch sử. |
| app/modules/reports.py | Doanh thu và lấp đầy trong một ảnh chụp dữ liệu đọc. |
| app/expiry.py | Giải phóng lượt giữ hết hạn qua hàng đợi dùng chung. |
| db/schema.sql, app/database.py | Schema SQLite dùng chung, phiên bản 1. Kết nối bật khóa ngoại, WAL và busy_timeout. |
| scripts/seed_shared_demo.py, run.py | Dữ liệu demo và lệnh chạy Waitress. |

| Mô-đun | Endpoint chính |
|---|---|
| Kiểm tra trạng thái | GET /health |
| Phiên và giao diện | GET /, GET /login, POST /login, POST /logout |
| Schedule | POST /api/showtimes, PUT /api/showtimes/{id}, POST /api/showtimes/{id}/publish, POST /api/showtimes/{id}/cancel, GET /api/showtimes/published |
| Ticket Transaction | GET /api/shows/{id}/seats, POST /api/orders/hold, POST /api/orders/{code}/pay, GET /api/orders/{code} |
| Ticket Lookup | GET /api/lookup/showtimes, GET /api/lookup/tickets, POST /api/lookup/tickets/reprint |
| Catalog | GET /api/catalog, POST hoặc PUT các bản ghi /api/catalog/films, /rooms, /rooms/{id}/seats và /accounts |
| Refund and Exchange | GET /api/ticket-actions/tickets, POST /api/ticket-actions, GET /api/ticket-actions/history |
| Reports | GET /api/reports, tham số group_by, film_id, show_id, date_from và date_to |

## Kiểm tra bản tích hợp

Từ thư mục gốc, chạy hai bộ kiểm tra tự động bằng Python của môi trường ảo.

~~~powershell
.\.venv\Scripts\python.exe -m pytest -q tests
Push-Location ticket_transaction
try { ..\.venv\Scripts\python.exe -m unittest discover -s tests -v } finally { Pop-Location }
~~~

Bộ tự động kiểm tra quyền, ảnh chụp ghế, biên giữ ghế 300/599/600 giây, in lỗi và in lại, biên hoàn/đổi 45 phút, hai lượt đổi tranh ghế và số liệu báo cáo AC-15. Phạm vi và kết quả ghi trong [hồ sơ phiên bản](Phien_ban_demo.md). [Báo cáo xây dựng 0.2.0](C5_Ket_qua_xay_dung.docx) lưu minh chứng của bản tích hợp Phúc.

[Mở nhánh cinema-complete-v1 trên GitHub](https://github.com/minhminh05mm/CNPM/tree/cinema-complete-v1)
