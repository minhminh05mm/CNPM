# PSE.G104 — Quản lý hoạt động bán vé và lịch chiếu rạp phim

Đồ án học phần Công nghệ phần mềm của nhóm **PSE.G104**, Học viện Công nghệ Bưu chính Viễn thông (PTIT). Hệ thống phục vụ lập lịch chiếu, bán vé tại quầy và trực tuyến, cùng các nghiệp vụ sau bán vé. Bản demo sử dụng thanh toán và in vé mô phỏng.

## Chức năng

- **Danh mục và lịch chiếu** — quản lý phim, phòng và sơ đồ ghế, kiểm tra xung đột trước khi công bố lịch.
- **Bán vé** — tra cứu suất, chọn từ 1 đến 8 ghế, giữ cả đơn trong 5 phút tại quầy hoặc 10 phút trực tuyến, xác nhận thanh toán và phát hành vé.
- **Tra cứu, in lại, hoàn và đổi vé** — tra theo mã vé hoặc mã giao dịch, in lại cùng mã vé, xử lý hoàn hoặc đổi theo điều kiện nghiệp vụ.
- **Quản trị và báo cáo** — phân quyền theo vai trò, ghi nhật ký và tổng hợp doanh thu, tỷ lệ lấp đầy theo phim, suất hoặc ngày.

## Chạy demo trên Windows

Mã ứng dụng chạy được nằm ở nhánh [cinema-complete-v1](https://github.com/minhminh05mm/CNPM/tree/cinema-complete-v1). Bản demo 1.0.0 được báo cáo và kiểm thử tại [commit `10ec8db`](https://github.com/minhminh05mm/CNPM/commit/10ec8db54b6a8327b888fec9a2ded78edc37193f).

Chuẩn bị Git và Python 3.12. Schema yêu cầu SQLite 3.37 trở lên. Chạy các lệnh sau trong PowerShell từ thư mục cha nơi muốn đặt mã nguồn:

```powershell
git clone --branch cinema-complete-v1 https://github.com/minhminh05mm/CNPM.git
Set-Location CNPM
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m scripts.seed_shared_demo
.\.venv\Scripts\python.exe run.py
```

Mở [giao diện demo](http://127.0.0.1:5000/) trên máy đang chạy ứng dụng. Lệnh seed tạo 20 phim, 40 suất chiếu, 3 phòng và 5 tài khoản mẫu:

| Tài khoản mẫu | Nghiệp vụ |
| --- | --- |
| `demo_customer` | Tra lịch, mua vé trực tuyến, xem và hoàn hoặc đổi vé đủ điều kiện |
| `demo_cashier` | Bán vé tại quầy, tra cứu, in và in lại vé |
| `demo_scheduler` | Lập, sửa, công bố và hủy suất theo quyền |
| `demo_manager` | Xử lý suất đã bán vé, hoàn/đổi và xem báo cáo |
| `demo_admin` | Quản lý phim, phòng, sơ đồ ghế và tài khoản |

Mật khẩu mặc định của các tài khoản mẫu được ghi trong [hướng dẫn của bản demo](https://github.com/minhminh05mm/CNPM/blob/10ec8db54b6a8327b888fec9a2ded78edc37193f/README.md). Có thể đặt biến `CINEMA_DEMO_PASSWORD` trước khi tạo dữ liệu.

## Kiến trúc và kiểm thử

Ứng dụng dùng **Flask**, **Waitress** và **SQLite**. Giao diện web nằm trong `app/templates/` và `app/static/`. Các mô-đun danh mục, lập lịch, tra cứu, hoàn/đổi và báo cáo nằm trong `app/modules/`. Luồng giữ ghế và phát hành vé nằm trong `ticket_transaction/`. Hai kênh bán dùng chung lược đồ `db/schema.sql`.

- [Hồ sơ bản demo 1.0.0](https://github.com/minhminh05mm/CNPM/blob/10ec8db54b6a8327b888fec9a2ded78edc37193f/Phien_ban_demo.md)
- [Bộ kiểm thử Chương 5.2](https://github.com/minhminh05mm/CNPM/tree/Tien-test-report-v2/tests_c5) — danh mục ca, lệnh chạy và kết quả kiểm thử.
- [Minh chứng kiểm thử tại quầy và trên Android thật](https://github.com/minhminh05mm/CNPM/blob/10f9a5fda0672fbaae9436a93f58deed90ec9627/tests_c5/results/supplemental/verified_demo_uat_2026-12-03.json)
