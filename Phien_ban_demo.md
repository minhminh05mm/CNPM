# PHIÊN BẢN DEMO – PSE.G104

## 1. Thông tin bàn giao

| Mục | Giá trị |
|---|---|
| Phiên bản | 0.2.0 |
| Nhánh bàn giao | integration-demo-v0.2 |
| Commit mã nguồn dùng để kiểm tra | 1da15dafb846154f303b7e49ca9edcd86a532e90 |
| Bản tích hợp gốc của Vũ Hoàng Phúc | integration-phuc-v2, 79f31fbbffac0c625811437cfd68dec957d7c9d5 |
| Ngày ghi nhận | 03/12/2026 |

[Nhánh bàn giao trên kho chính](https://github.com/minhminh05mm/CNPM/tree/integration-demo-v0.2) · [Bản tích hợp gốc](https://github.com/PhucHoangVu/CNPM/tree/integration-phuc-v2)

## 2. Thành phần tích hợp

| Thành viên | Thành phần | Nhánh nguồn | Commit nguồn |
|---|---|---|---|
| Nguyễn Quang Minh | Cơ sở dữ liệu | Minh_schema | d9b95cadd72623b2e789a9ed5d348ed6bd587684 |
| Tạ Hòa Bình | Lập lịch suất chiếu | Binh-schedule-module | 9a9920538a10f26c6927b30b945d589fc5458152 |
| Đỗ Minh Hoàng | Giao dịch vé | Hoang-ticket-transaction | 6a472be2bbad3489432895617cc6424bd7ef3256 |
| Bùi Lê Minh Quang | Tra cứu và in lại vé | Quang-ticket-lookup | b448cf0431008a437f56bae4d809e436823ae892 |

Ba mô-đun dùng chung schema SQLite phiên bản 1. Thao tác đổi lịch, tra đơn và xem sơ đồ ghế có thể cập nhật dữ liệu. Ứng dụng xếp lượt những thao tác có thể ghi và ghi nhận mốc thời gian tại điểm nhận lượt. Ca xác nhận ở giây 599 giữ quyền xử lý trước yêu cầu giải phóng ghế đến ở giây 600. Quy tắc với xác nhận đến từ đúng giây 600 tiếp tục kiểm tra toàn bộ ghế theo A-03.

Bản 0.2.0 bổ sung phiên đăng nhập, mật khẩu mẫu dạng băm, hai suất đã công bố, giao diện theo vai trò và hướng dẫn chạy bằng Waitress. Thông tin cài đặt, tài khoản và địa chỉ truy cập nằm trong [README.md](README.md).

## 3. Kết quả kiểm tra sơ bộ

Môi trường Windows 64-bit, Python 3.12.16, SQLite 3.53.1, Flask 3.1.3, Waitress 3.0.2 và pytest 8.4.2.

| Ca tự động | Kết quả |
|---|---:|
| Lập lịch suất chiếu | 11/11 |
| Giao dịch vé | 12/12 |
| Tra cứu và in lại vé | 9/9 |
| Workflow tích hợp | 1/1 |
| Bản demo mới, đăng nhập và hồi quy mốc 599/600 | 3/3 |
| Tổng | 36/36 |

Kiểm tra Chrome với Waitress trên localhost đạt các luồng tra lịch (thiếu bộ lọc, rỗng, lỗi tải), tranh ghế và cập nhật sau 409, tra lại đơn khi mất phản hồi thanh toán, tra và in lại vé, tạo/sửa/công bố/hủy suất. Luồng mua trực tuyến chạy đạt trên khung màn hình 390 × 844 mô phỏng điện thoại.

## 4. Công việc bàn giao tiếp theo

- Hoàn thiện chức năng quản trị phim, phòng và sơ đồ ghế (FR-01–02).
- Hoàn thiện hoàn/đổi và lịch sử thao tác (FR-17–18). Luồng hủy suất hiện đã chuyển các vé liên quan sang Cần hoàn hoặc đổi.
- Bổ sung báo cáo doanh thu và tỷ lệ lấp đầy (FR-19–20), kiểm tra quyền và ghi nhận hoạt động tương ứng.
- Mục 5.2 lập kết quả đối chiếu 20 FR và 9 NFR trên commit được thử. Ghi minh chứng tải, giao dịch tại quầy đến lệnh in mô phỏng và tương thích thiết bị. Mục 6.1–6.3 dùng kết quả đó để đánh giá.

Thanh toán và in lại trong bản demo dùng mô phỏng. Bộ kiểm tra tích hợp sơ bộ và kiểm tra trên trình duyệt phục vụ bàn giao mục 5.1.
