# Bộ kiểm thử mục 5.2

Bộ ca kiểm thử chính thức TC-01–TC-62 cho bản demo 0.2.0, commit `1da15dafb846154f303b7e49ca9edcd86a532e90` (xem [Phien_ban_demo.md](../Phien_ban_demo.md)). Kết quả và biểu mẫu nằm trong [Bao_cao_kiem_thu_C5.docx](../Bao_cao_kiem_thu_C5.docx) và [Tong_hop_yeu_cau_kiem_thu.xlsx](../Tong_hop_yeu_cau_kiem_thu.xlsx).

| Tệp | Ca |
|---|---|
| test_c5_lich_chieu.py | TC-01–TC-09: lịch xung đột, công bố, hủy suất, tra lịch |
| test_c5_tranh_ghe.py | TC-10–TC-17: sơ đồ ghế, 1–8 ghế, tranh cùng ghế |
| test_c5_het_han_thanh_toan.py | TC-18–TC-32: hết hạn 300/600 giây, thanh toán, thanh toán muộn |
| test_c5_in_lai_phan_quyen.py | TC-33–TC-39: tra vé, in lại, phân quyền, nhật ký |
| perf/nfr01_perf.py | TC-40–TC-42: đo NFR-01 trên Waitress |
| ui/ui_check.py | TC-46–TC-53: Chrome/Edge qua Playwright |
| results/ | JUnit XML, log, số liệu đo, ảnh chụp của lần chạy ngày 03/12/2026 |

Mỗi ca API dùng CSDL SQLite tạm và đồng hồ điều khiển qua `app.write_queue.now_ms`. Sau mỗi ca, `conftest.py` kiểm tra hai bất biến của mục 2.3: không có lịch vi phạm 15 phút đệm và không có cặp suất–ghế có hơn một vé hợp lệ.

Chạy tại thư mục gốc kho mã:

~~~powershell
.\.venv\Scripts\python.exe -m pytest -v tests_c5
.\.venv\Scripts\python.exe -m pip install requests psutil playwright
.\.venv\Scripts\python.exe tests_c5\perf\nfr01_perf.py --out tests_c5\results
.\.venv\Scripts\python.exe tests_c5\ui\ui_check.py --out tests_c5\results\ui
~~~

`ui_check.py` dùng Chrome và Edge đã cài trên máy (`--channels chrome,msedge`). Đặt biến `C5_INVARIANTS` tới một tệp `.jsonl` để ghi số liệu bất biến của từng ca.
