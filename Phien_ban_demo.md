# PHIÊN BẢN CHẠY PSE.G104

## 1. Thông tin bàn giao

| Mục | Giá trị |
|---|---|
| Phiên bản | 1.0.0 |
| Nhánh bàn giao | cinema-complete-v1 |
| Nguồn tích hợp ban đầu | Phuc-integration-demo, commit 73deccb385c48a56158404ed73a6a516775d5dc5 |
| Ngày kiểm tra | 03/12/2026 |

[Kho mã bản bàn giao](https://github.com/minhminh05mm/CNPM/tree/cinema-complete-v1) · [Hướng dẫn khởi chạy](README.md)

## 2. Nguồn của các mô-đun ban đầu

| Thành viên | Thành phần | Nhánh nguồn | Commit nguồn |
|---|---|---|---|
| Nguyễn Quang Minh | Cơ sở dữ liệu | Minh_schema | d9b95cadd72623b2e789a9ed5d348ed6bd587684 |
| Tạ Hòa Bình | Lập lịch suất chiếu | Binh-schedule-module | 9a9920538a10f26c6927b30b945d589fc5458152 |
| Đỗ Minh Hoàng | Giao dịch vé | Hoang-ticket-transaction | 6a472be2bbad3489432895617cc6424bd7ef3256 |
| Bùi Lê Minh Quang | Tra cứu và in lại vé | Quang-ticket-lookup | b448cf0431008a437f56bae4d809e436823ae892 |

## 3. Nội dung hoàn tất

| Phạm vi | Kết quả xây dựng |
|---|---|
| FR-01, FR-02 | Quản trị phim, phòng và ghế. Thay đổi ghế áp dụng khi công bố suất mới, sơ đồ đã chụp tiếp tục phục vụ đối soát. |
| FR-10 | Tác vụ kiểm tra lượt giữ quá hạn dùng chung hàng đợi với xác nhận thanh toán. Các thao tác nghiệp vụ tiếp tục kiểm hạn tại mốc nhận yêu cầu. |
| FR-12, FR-15 | Phát lệnh in mô phỏng lần đầu tại quầy và ghi kết quả. Khi mô phỏng lỗi, thu ngân có thể in lại cùng mã vé. |
| FR-16 | Quản trị tài khoản, kiểm tra quyền tại máy chủ, bảo vệ tài khoản quản trị hoạt động cuối cùng. |
| FR-17, FR-18 | Hoàn vé theo A-06 và ghi phiếu hoàn mô phỏng. Đổi vé giữ ghế đích trước khi thay vé cũ, cùng giao dịch ghi. Khách thao tác trên vé thuộc tài khoản. Quản lý xem lịch sử. |
| FR-19, FR-20 | Tổng hợp theo phim, suất hoặc ngày chiếu tại cùng mốc chốt. Dùng giá của vé có hiệu lực, sức chứa đã chụp và tỷ lệ 0% khi mẫu số bằng 0. |

Suất đích tương đương được xác định là suất khác của cùng phim, đã công bố và chưa bắt đầu. Nghiệp vụ đổi lưu giá mới để tra cứu và báo cáo. Hủy suất do rạp sử dụng trạng thái Cần hoàn hoặc đổi theo FR-03.

## 4. Kết quả kiểm tra xây dựng

- **47 ca tự động đạt**, gồm 35 ca pytest và 12 ca unittest của mô-đun giao dịch vé.
- Ca nghiệp vụ kiểm tra đúng mốc 45 phút, vé đã in hoặc đã qua soát, truy cập vé theo chủ sở hữu, đổi thất bại giữ nguyên vé cũ, thử lại với cùng mã, hai lượt đổi tranh ghế và tra đủ vé theo giao dịch gốc.
- AC-15 trả 5.500.000 đồng và 55% khi có 100 ghế, bán 60 vé giá 100.000 đồng và hoàn 5 vé. Phạm vi rỗng trả 0%.
- Chrome chạy qua giao diện quản trị, bán tại quầy rồi in lại sau lỗi, hoàn và đổi vé, mất phản hồi sau khi đổi và báo cáo. Luồng mua, hoàn và đổi cũng chạy trong khung màn hình 390 × 844.
- Phép đo cục bộ bằng Flask test client trên 10.800 vé giả lập trong 30 ngày ghi nhận tối đa 19,8 ms qua 10 lượt lấy báo cáo. Kết quả này đo xử lý phía ứng dụng trên môi trường kiểm tra hiện tại.

Mục 5.2 ghi kết quả nghiệm thu theo 20 FR và 9 NFR, các phép đo trình duyệt theo tải quy định, thời gian UAT tại quầy và cấu hình thiết bị thực tế. [Báo cáo xây dựng 0.2.0](C5_Ket_qua_xay_dung.docx) lưu minh chứng lịch sử của bản Phúc.
