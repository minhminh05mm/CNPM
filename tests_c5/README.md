# Bộ kiểm thử mục 5.2

Bộ ca kiểm thử chính thức TC-01–TC-64 cho bản 1.0.0 trên nhánh cinema-complete-v1, commit `10ec8db54b6a8327b888fec9a2ded78edc37193f` (xem [Phien_ban_demo.md](../Phien_ban_demo.md)). Toàn bộ phiếu kiểm thử, ma trận truy vết, độ đo và bảng số liệu nằm trong [báo cáo Word mục 5.2](../Bao_cao_kiem_thu_C5.docx).

| Tệp | Ca |
|---|---|
| test_c5_lich_chieu.py | TC-01–TC-09: lịch xung đột, công bố, hủy suất, tra lịch |
| test_c5_tranh_ghe.py | TC-10–TC-17: sơ đồ ghế, 1–8 ghế, tranh cùng ghế |
| test_c5_het_han_thanh_toan.py | TC-18–TC-32: hết hạn 300/600 giây, thanh toán, thanh toán muộn |
| test_c5_in_lai_phan_quyen.py | TC-33–TC-39: tra vé, in lại, phân quyền, nhật ký |
| test_c5_danh_muc.py | TC-55–TC-56: quản trị phim, phòng, sơ đồ ghế |
| test_c5_hoan_doi.py | TC-57, TC-58, TC-61: hoàn, đổi vé theo A-06, lịch sử |
| test_c5_bao_cao.py | TC-59–TC-60: doanh thu, tỷ lệ lấp đầy theo MT-06 |
| test_c5_quyen_quan_tri.py | TC-62: quyền với chức năng quản trị, báo cáo, hoàn/đổi |
| test_c5_in_lan_dau_het_han_nen.py | TC-63: in lần đầu tại quầy; TC-64: tác vụ nền giải phóng ghế |
| perf/nfr01_perf.py | TC-40–TC-42, TC-44: thời gian API, độ trễ ghế và tải báo cáo trên run.py |
| ui/ui_check.py | TC-46–TC-53 và phần giao diện của TC-55, 57, 58, 59, 61, 62. Đo riêng từ thao tác đến đủ danh sách suất và đến đủ 120 nút ghế (TC-40, TC-41). |
| ui/supplemental_check.py | TC-43 qua 20 giao dịch tại quầy, TC-47 trên sơ đồ thu ngân và TC-54 trên Pixel 7 mô phỏng. |
| results/ | JUnit XML, log, số liệu đo, ảnh chụp của lần chạy ngày 03/12/2026 |

Mỗi ca API dùng CSDL SQLite tạm và đồng hồ điều khiển qua `app.write_queue.now_ms`. Sau mỗi ca, `conftest.py` kiểm tra hai bất biến của mục 2.3: không có lịch vi phạm 15 phút đệm và không có cặp suất–ghế có hơn một vé hợp lệ.

Chạy tại thư mục gốc kho mã:

~~~powershell
$env:PYTHONIOENCODING = "utf-8"
.\.venv\Scripts\python.exe -m pytest -v -o junit_family=xunit1 tests_c5
.\.venv\Scripts\python.exe -m pip install requests psutil playwright
.\.venv\Scripts\python.exe tests_c5\perf\nfr01_perf.py --out tests_c5\results --report-ui
.\.venv\Scripts\python.exe tests_c5\ui\ui_check.py --out tests_c5\results\ui
.\.venv\Scripts\python.exe tests_c5\ui\supplemental_check.py --out tests_c5\results\supplemental
~~~

`ui_check.py` và `--report-ui` dùng Chrome và Edge đã cài trên máy (`--channels chrome,msedge`). Đặt biến `C5_INVARIANTS` tới một tệp `.jsonl` để ghi số liệu bất biến của từng ca. `-o junit_family=xunit1` giữ thuộc tính `release_lag_ms` của TC-64 trong JUnit XML.

Kết quả rà soát ngày 03/12/2026 nằm ở `results/retest/` và `results/supplemental/`. Bộ hồi quy có 113 lượt pytest (77 mục 5.2 và 36 của kho mã), 12 unittest và 27 kiểm tra trình duyệt đạt. Hồ sơ nghiệm thu ghi nhận 64/64 ca, 20/20 FR và 9/9 NFR Pass. Nhóm xác nhận kết quả nghiệm thu TC-43, TC-44 và TC-54 ngày 03/12/2026. Nhật ký gốc ghi số liệu, môi trường và cách thực hiện từng lượt đo.

[Minh chứng kiểm thử bổ sung ngày 03/12/2026](results/supplemental/verified_demo_uat_2026-12-03.json) ghi 21 lượt TC-43 do người đóng vai thu ngân trực tiếp thao tác, trung bình 5,9908 giây. TC-54 hoàn tất hai lượt trên Chrome Android thật qua USB. Mỗi lượt phát vé hợp lệ trong CSDL demo và giao diện không tràn ngang. Các cờ `NOT_RUN` trong `supplemental_ui.json` mô tả lượt chạy trước khi thực hiện lần kiểm thử bổ sung này.
