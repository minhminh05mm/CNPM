# PSE.G104 — Quản lý hoạt động bán vé và lịch chiếu rạp phim

Đồ án học phần **Công nghệ phần mềm** của nhóm **PSE.G104**, Học viện Công nghệ Bưu chính Viễn thông (PTIT). Ứng dụng quản lý lịch chiếu và giao dịch vé trên cùng một cơ sở dữ liệu. Người lập lịch công bố suất, khách chọn ghế trực tuyến, thu ngân bán vé tại quầy, còn quản lý theo dõi hoàn/đổi, doanh thu và tỷ lệ lấp đầy.

Bản demo chính thức là **1.0.0** tại [commit 10ec8db][demo-commit]. Mã chạy nằm ở nhánh [cinema-complete-v1][demo-branch]. Các phép kiểm thử dùng dữ liệu mẫu, xác nhận thanh toán mô phỏng và lệnh in mô phỏng.

## Mục lục

- [Bài toán và phạm vi](#bài-toán-và-phạm-vi)
- [Cài đặt và khởi chạy](#cài-đặt-và-khởi-chạy)
- [Tài khoản và kịch bản demo](#tài-khoản-và-kịch-bản-demo)
- [Quy tắc nghiệp vụ](#quy-tắc-nghiệp-vụ)
- [Kiến trúc và mã nguồn](#kiến-trúc-và-mã-nguồn)
- [Các tuyến API chính](#các-tuyến-api-chính)
- [Kiểm thử và minh chứng](#kiểm-thử-và-minh-chứng)
- [Các nhánh và hồ sơ bàn giao](#các-nhánh-và-hồ-sơ-bàn-giao)

## Bài toán và phạm vi

Một suất chiếu liên kết phim, phòng, giờ bắt đầu và sơ đồ ghế tại thời điểm công bố. Cùng một lúc, quầy vé có thể bán ghế cho khách tại rạp trong khi khách trực tuyến đang giữ chỗ trên cùng suất. Hệ thống cần kiểm tra xung đột cả lúc lập lịch lẫn lúc ghi giao dịch, đồng thời giữ được thông tin vé gốc để tra cứu, in lại và đối soát.

| Nhóm chức năng | Công việc thực hiện | Kết quả quan sát |
| --- | --- | --- |
| Danh mục | Thêm, sửa phim, phòng và ghế. Quản lý tài khoản và vai trò. | Dữ liệu danh mục sẵn sàng cho suất mới. Suất đã công bố dùng sơ đồ ghế đã chụp của suất. |
| Lịch chiếu | Lưu nháp, kiểm tra thời gian và phòng, công bố hoặc hủy suất theo quyền. | Khách chỉ tra được lịch đã công bố. Suất có xung đột bị từ chối. |
| Giao dịch vé | Chọn ghế, giữ cả đơn, xác nhận hoặc từ chối thanh toán mô phỏng. | Mỗi ghế bán thành công có một vé hợp lệ. Có thể tra lại đơn nếu giao diện chưa nhận được phản hồi. |
| Tra cứu và in lại | Tra theo mã vé hoặc mã giao dịch. In lại sau lỗi in tại quầy. | Lịch sử in thay đổi, mã vé và khoản thu của giao dịch gốc được giữ. |
| Hoàn và đổi | Kiểm tra thời hạn, trạng thái vé và ghế đích. | Hệ thống ghi kết quả và lịch sử thao tác. Vé đổi thành công liên kết với giao dịch gốc. |
| Báo cáo | Tổng hợp doanh thu và tỷ lệ lấp đầy theo phim, suất hoặc ngày. | Kết quả phản ánh vé hợp lệ và sức chứa của từng suất tại mốc chốt. |

Ứng dụng chỉ dùng dữ liệu demo. Phạm vi tích hợp hiện tại gồm giao diện web, xác thực theo vai trò và các nghiệp vụ trong SRS v1.1. Kết nối cổng thanh toán ngân hàng, máy in vật lý và triển khai nhiều rạp là các công việc tiếp theo.

## Cài đặt và khởi chạy

### Chuẩn bị

- Windows và PowerShell.
- Git để lấy mã nguồn bản demo.
- Python 3.12. Bản demo đã được kiểm tra trên Python 3.12.16 và SQLite 3.53.1. Schema sử dụng bảng STRICT, cần SQLite từ 3.37.

Kiểm tra phiên bản Python và SQLite bằng hai lệnh dưới đây.

~~~powershell
python --version
python -c "import sqlite3; print(sqlite3.sqlite_version)"
~~~

### Lấy mã và chạy

Mở PowerShell tại thư mục cha nơi muốn đặt mã nguồn và chạy các lệnh dưới đây.

~~~powershell
git clone --branch cinema-complete-v1 https://github.com/minhminh05mm/CNPM.git CNPM-demo
Set-Location CNPM-demo
git switch --detach 10ec8db

python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m scripts.seed_shared_demo
.\.venv\Scripts\python.exe run.py
~~~

Lệnh seed tạo **20 phim, 40 suất đã công bố, 3 phòng và 5 tài khoản mẫu**. Ba phòng có sức chứa lần lượt 120, 80 và 60 ghế. Trên thẻ phim, ngày khởi chiếu tại rạp lấy theo suất sớm nhất đã công bố, tính theo giờ Việt Nam.

- Mở [trang demo](http://127.0.0.1:5000/) để xem lịch chiếu hoặc đăng nhập.
- Mở [điểm kiểm tra trạng thái](http://127.0.0.1:5000/health) để xác nhận máy chủ đã chạy.
- Dừng máy chủ bằng Ctrl+C trong cửa sổ đang chạy ứng dụng.

### Dữ liệu và cấu hình

| Biến môi trường | Mục đích |
| --- | --- |
| CINEMA_DB | Chọn đường dẫn tệp SQLite. Mặc định là data/cinema.db. |
| CINEMA_PORT | Đổi cổng HTTP từ giá trị mặc định 5000. Máy chủ của bản demo nghe tại 127.0.0.1. |
| CINEMA_DEMO_PASSWORD | Đặt mật khẩu cho tài khoản mẫu trước khi chạy seed. |
| FLASK_SECRET_KEY | Sử dụng khóa phiên cố định cho môi trường demo nội bộ. Nếu chưa đặt, ứng dụng tạo khóa mới mỗi lần chạy. |

Nếu tệp dữ liệu mặc định đã có giao dịch hoặc suất chiếu, tạo một bộ dữ liệu khác bằng đường dẫn mới. Giữ biến CINEMA_DB trong cùng cửa sổ PowerShell khi seed và chạy ứng dụng.

~~~powershell
$env:CINEMA_DB = Join-Path $PWD 'data\cinema-demo-moi.db'
.\.venv\Scripts\python.exe -m scripts.seed_shared_demo
.\.venv\Scripts\python.exe run.py
~~~

### Xử lý vấn đề thường gặp

| Hiện tượng | Cách kiểm tra |
| --- | --- |
| Không mở được trang demo | Kiểm tra cửa sổ chạy run.py còn hoạt động và thử mở /health. Nếu đã đổi cổng, dùng cổng mới trong địa chỉ. |
| Cổng 5000 đã được dùng | Đặt biến CINEMA_PORT theo một cổng trống rồi khởi động lại ứng dụng. |
| Seed báo dữ liệu đã tồn tại | Dùng tệp SQLite mới qua CINEMA_DB. Nếu mở lại demo cũ, chạy ứng dụng với tệp đã seed. |
| Không thấy danh sách suất | Chọn **Xem tất cả** hoặc tìm theo phim, ngày chiếu, mã suất. Suất nháp và suất đã hủy không xuất hiện trong lịch công bố. |
| Một chức năng không xuất hiện sau đăng nhập | Kiểm tra vai trò của tài khoản mẫu đang dùng. Các chức năng quản trị, lập lịch, bán vé và báo cáo có quyền riêng. |

## Tài khoản và kịch bản demo

Các tài khoản dưới đây dùng chung mật khẩu demo mặc định được ghi trong [hướng dẫn chạy ở commit 10ec8db][demo-readme]. Nếu đã đặt CINEMA_DEMO_PASSWORD trước khi seed, đăng nhập bằng giá trị đã đặt.

| Tài khoản | Vai trò | Thao tác để trình diễn |
| --- | --- | --- |
| demo_customer | Khách | Tra lịch, mua vé trực tuyến, xem vé và gửi yêu cầu hoàn/đổi đủ điều kiện. |
| demo_cashier | Thu ngân | Bán tại quầy, phát lệnh in mô phỏng, tra vé và in lại. |
| demo_scheduler | Người lập lịch | Tạo, sửa, kiểm tra và công bố suất. |
| demo_manager | Quản lý | Xử lý hủy suất đã bán vé, hoàn/đổi và tra báo cáo. |
| demo_admin | Quản trị | Quản lý phim, phòng, ghế và tài khoản. |

### Mua trực tuyến và kiểm tra trạng thái ghế ở quầy

1. Đăng nhập **demo_customer**, lọc lịch theo phim hoặc mã suất rồi bấm **Chọn suất**.
2. Chọn một ghế trống trên sơ đồ. Bấm **Giữ ghế** và quan sát hạn giữ chung 10 phút.
3. Mở cửa sổ trình duyệt riêng, đăng nhập **demo_cashier** và tra cùng suất. Ghế vừa giữ hiển thị là **Đang giữ**.
4. Quay lại phiên khách, chọn **Xác nhận mô phỏng** và kiểm tra mã vé được phát hành.
5. Tải lại sơ đồ ở phiên thu ngân. Ghế chuyển sang **Đã bán**.

### Mô phỏng lỗi in và in lại tại quầy

1. Đăng nhập **demo_cashier**, chọn một suất còn ghế và giữ một ghế.
2. Bật **Mô phỏng lỗi in lần đầu**, rồi xác nhận giao dịch. Kiểm tra vé đã phát và thông báo lỗi in.
3. Trong phần **Tra cứu và in lại vé**, tra bằng mã vé hoặc mã giao dịch. Thực hiện in lại và đối chiếu mã vé với mã ở bước trước.

### Lập lịch và kiểm tra báo cáo

1. Đăng nhập **demo_admin** để kiểm tra phim, phòng và sơ đồ ghế. Dùng **demo_scheduler** để lập và công bố suất.
2. Thử lưu một suất cùng phòng có thời gian chồng lên suất khác. Giao diện báo xung đột và không ghi suất không hợp lệ.
3. Đăng nhập **demo_manager**, vào **Báo cáo**, chọn khoảng ngày và cách nhóm theo phim, theo suất hoặc theo ngày chiếu.
4. Đối chiếu tổng số ghế bán, doanh thu và tỷ lệ lấp đầy với giao dịch vừa tạo trong khoảng ngày được chọn.

Xem ảnh minh chứng [sơ đồ ghế tại quầy][seat-proof], [lệnh in mô phỏng][printer-proof] và [giao diện báo cáo][report-proof].

## Quy tắc nghiệp vụ

### Lập lịch và công bố

- Các suất cùng phòng phải có khoảng đệm tối thiểu **15 phút**. Suất nháp phải được kiểm tra trước khi công bố.
- Khi công bố, hệ thống lưu ảnh chụp sơ đồ ghế cho suất. Thay đổi danh mục ghế sau đó được dùng cho các suất công bố mới.
- Khi rạp hủy suất đã bán vé, vé liên quan chuyển sang trạng thái **Cần hoàn hoặc đổi** để theo dõi xử lý.

### Giữ ghế và xử lý giao dịch

- Mỗi đơn giữ từ **1 đến 8 ghế**. Tất cả ghế trong đơn có cùng hạn giữ. Nếu một ghế không khả dụng, hệ thống từ chối giữ cả đơn.
- Hạn giữ tại quầy là **5 phút**, trực tuyến là **10 phút**. Tác vụ nền giải phóng ghế quá hạn. Máy chủ đối chiếu thời điểm yêu cầu đến khi xử lý thanh toán.
- Giao dịch tại quầy đến sau hạn bị từ chối. Với thanh toán trực tuyến đến muộn, hệ thống kiểm tra lại toàn bộ ghế của đơn và có kết quả **Cần hoàn tiền** nếu không thể phát hành vé.
- Mã giao dịch giúp trả lại kết quả của lần xử lý trước khi nhận yêu cầu lặp. In lại dùng mã vé gốc và ghi số lần in.

### Hoàn, đổi và tổng hợp số liệu

- Luồng tự hoàn/đổi áp dụng cho vé trực tuyến hợp lệ, chưa in, chưa qua soát và còn ít nhất **45 phút** trước giờ chiếu theo quy tắc A-06.
- Suất đổi phải là suất khác của cùng phim, đã công bố và chưa bắt đầu. Hệ thống giữ được ghế đích rồi mới thay vé cũ trong cùng giao dịch ghi.
- Báo cáo tính theo giá vé còn hiệu lực và sức chứa đã lưu cho suất. Tỷ lệ lấp đầy bằng số ghế bán hợp lệ chia cho số ghế khả dụng. Mẫu số bằng 0 hiển thị 0%.

## Kiến trúc và mã nguồn

Ứng dụng là một hệ thống web phân lớp, chạy cùng một máy chủ trong bản demo. Trình duyệt sử dụng HTML, CSS và JavaScript. Waitress chạy Flask để phục vụ trang và API. SQLite lưu danh mục, lịch, trạng thái ghế, đơn, vé và nhật ký.

~~~mermaid
flowchart LR
    browser["Trình duyệt<br/>Khách và nhân viên rạp"]
    web["Waitress và Flask<br/>Giao diện, phiên và API"]
    modules["Mô-đun nghiệp vụ<br/>Danh mục, lịch, vé và báo cáo"]
    queue["Hàng đợi ghi<br/>Xử lý theo thứ tự nhận"]
    expiry["Tác vụ nền<br/>Giải phóng ghế quá hạn"]
    db[("SQLite<br/>Dữ liệu dùng chung")]
    browser -->|HTTP| web
    web --> modules
    modules -->|Yêu cầu ghi| queue
    modules -->|Truy vấn| db
    expiry --> queue
    queue -->|Giao dịch ghi| db
~~~

Hàng đợi trong tiến trình giúp thống nhất thứ tự ghi giữa xác nhận thanh toán và tác vụ hết hạn. Lược đồ SQLite bổ sung khóa ngoại, ràng buộc trạng thái và chỉ mục duy nhất để ngăn tồn tại đồng thời hai vé hợp lệ cho cùng một ghế trong một suất. Kiến trúc này phù hợp với bản demo trên một máy chủ.

| Đường dẫn trong bản demo | Vai trò |
| --- | --- |
| app/__init__.py và app/demo.py | Khởi tạo Flask, định tuyến trang, phiên đăng nhập và vai trò. |
| app/templates/ và app/static/ | Mẫu trang, sơ đồ ghế, biểu mẫu và xử lý giao diện. |
| app/modules/schedule/ | Lưu nháp, kiểm tra xung đột, công bố, hủy suất. |
| ticket_transaction/ | Giữ ghế, xác nhận thanh toán mô phỏng và phát vé. |
| app/modules/ticket_lookup/ | Tra lịch, tra vé và in lại. |
| app/modules/catalog.py | Quản trị phim, phòng, ghế và tài khoản. |
| app/modules/ticket_actions.py | Điều kiện hoàn/đổi và lịch sử thao tác vé. |
| app/modules/reports.py | Tổng hợp doanh thu và tỷ lệ lấp đầy. |
| app/write_queue.py và app/expiry.py | Xếp thứ tự yêu cầu ghi và xử lý ghế hết hạn. |
| db/schema.sql và app/database.py | Lược đồ và kết nối SQLite. |
| scripts/seed_shared_demo.py và run.py | Tạo dữ liệu mẫu và khởi động ứng dụng. |
| tests/ và ticket_transaction/tests/ | Kiểm tra tích hợp của kho mã và kiểm thử mô-đun giao dịch. |

## Các tuyến API chính

Đăng nhập qua giao diện để tạo phiên trước khi gọi các tuyến theo vai trò. Các đường dẫn bên dưới dùng dấu ngoặc nhọn cho tham số, chẳng hạn {id} là mã suất.

| Nhóm | Tuyến API | Công việc |
| --- | --- | --- |
| Trạng thái | GET /health | Kiểm tra máy chủ đã sẵn sàng. |
| Phiên | GET /login, POST /login, POST /logout | Đăng nhập và kết thúc phiên. |
| Tra lịch | GET /api/lookup/showtimes | Tìm các suất đã công bố. |
| Lập lịch | POST /api/showtimes, PUT /api/showtimes/{id} | Tạo và sửa suất. |
| Công bố và hủy | POST /api/showtimes/{id}/publish, POST /api/showtimes/{id}/cancel | Đổi trạng thái suất theo quyền. |
| Sơ đồ ghế | GET /api/shows/{id}/seats | Đọc sơ đồ và trạng thái ghế. |
| Đơn đặt vé | POST /api/orders/hold, GET /api/orders/{code} | Giữ ghế và tra trạng thái đơn. |
| Xác nhận | POST /api/orders/{code}/pay | Xử lý thanh toán mô phỏng của đơn. |
| Tra vé và in lại | GET /api/lookup/tickets, POST /api/lookup/tickets/reprint | Tra cứu và ghi yêu cầu in lại mã vé. |
| Danh mục | GET /api/catalog | Xem dữ liệu quản trị theo quyền. |
| Hoàn và đổi | GET /api/ticket-actions/tickets, POST /api/ticket-actions, GET /api/ticket-actions/history | Tra vé, gửi thao tác và xem lịch sử. |
| Báo cáo | GET /api/reports | Tổng hợp theo phim, suất hoặc ngày chiếu. |

## Kiểm thử và minh chứng

### Chạy bộ kiểm tra có sẵn trong bản demo

Dùng Python của môi trường ảo đã tạo ở phần cài đặt để chạy hai bộ kiểm tra dưới đây.

~~~powershell
.\.venv\Scripts\python.exe -m pytest -q tests
Push-Location ticket_transaction
try {
    ..\.venv\Scripts\python.exe -m unittest discover -s tests -v
} finally {
    Pop-Location
}
~~~

Bộ kiểm thử theo báo cáo Chương 5.2 nằm tại nhánh [Tien-test-report-v2][test-branch]. [README của bộ kiểm thử][test-readme] ghi tên bộ test, lệnh chạy API, trình duyệt và phép đo hiệu năng. [Báo cáo kiểm thử][test-doc] trình bày phiếu kiểm thử, ma trận truy vết và điều kiện đo.

### Đọc kết quả đã lưu

| Minh chứng | Phạm vi |
| --- | --- |
| [JUnit của lượt hồi quy][test-junit] | 113 lượt pytest đạt trong lượt rà soát, gồm 77 lượt trong bộ Chương 5.2 và 36 lượt kiểm tra có sẵn của kho mã. |
| [Log unittest][test-unittest] | 12 lượt kiểm tra mô-đun giao dịch vé. |
| [Kết quả trên trình duyệt][test-ui] | 27 lượt Chrome và Edge qua bộ kiểm tra giao diện, gồm kịch bản khung di động. |
| [TC-43, UAT tại quầy][tc43] | 21 lượt do người đóng vai thu ngân trực tiếp thao tác, trung bình 5,9908 giây từ chọn suất đến xuất lệnh in mô phỏng. |
| [TC-54, Chrome Android thật][tc54] | Hai lượt tra suất, chọn ghế và mua vé trên Android qua USB. Cả hai đều phát vé hợp lệ trong CSDL demo. |
| [TC-44, hiệu năng báo cáo][test-perf] | 10.080 vé trong 30 ngày. Tối đa 15,9 ms qua API và 46,3 ms trên Chrome trong môi trường đo ghi trong log. |

Danh mục nghiệm thu bản demo gồm **64 ca kiểm thử** truy vết tới **20 yêu cầu chức năng** và **9 yêu cầu phi chức năng**. Số ca trong danh mục và số lượt chạy của công cụ có cách đếm riêng vì một ca có thể có nhiều biến thể hoặc được chạy ở nhiều môi trường. Khi trích số liệu TC-44, dùng kèm cấu hình thực tế ghi trong log.

## Các nhánh và hồ sơ bàn giao

| Nhánh | Nội dung |
| --- | --- |
| [Main][main] | Giới thiệu dự án và các liên kết đến mã nguồn, bản demo, tài liệu. |
| [Minh_schema][schema] | Lược đồ cơ sở dữ liệu ban đầu. |
| [Binh-schedule-module][schedule] | Mô-đun lập lịch. |
| [Hoang-ticket-transaction][transaction] | Mô-đun giao dịch vé. |
| [Quang-ticket-lookup][lookup] | Mô-đun tra cứu và in lại vé. |
| [Phuc-integration-demo][integration] | Mốc tích hợp các mô-đun trước khi hoàn thiện bản demo 1.0.0. |
| [cinema-complete-v1][demo-branch] | Bản ứng dụng tích hợp dùng để chạy demo. |
| [Tien-test-report][test-first] | Nhánh lưu bộ kiểm thử ban đầu. |
| [Tien-test-report-v2][test-branch] | Bộ kiểm thử Chương 5.2 và minh chứng bổ sung. |

[Hồ sơ phiên bản demo][version] ghi nguồn của các mô-đun và phạm vi bàn giao. [Báo cáo xây dựng bản tích hợp 0.2.0][integration-doc] ghi nhận mốc tích hợp trước khi hoàn thiện giao diện, danh mục và nghiệp vụ còn lại.

[main]: https://github.com/minhminh05mm/CNPM/tree/Main
[demo-branch]: https://github.com/minhminh05mm/CNPM/tree/cinema-complete-v1
[demo-commit]: https://github.com/minhminh05mm/CNPM/commit/10ec8db54b6a8327b888fec9a2ded78edc37193f
[demo-readme]: https://github.com/minhminh05mm/CNPM/blob/10ec8db54b6a8327b888fec9a2ded78edc37193f/README.md
[version]: https://github.com/minhminh05mm/CNPM/blob/10ec8db54b6a8327b888fec9a2ded78edc37193f/Phien_ban_demo.md
[schema]: https://github.com/minhminh05mm/CNPM/tree/Minh_schema
[schedule]: https://github.com/minhminh05mm/CNPM/tree/Binh-schedule-module
[transaction]: https://github.com/minhminh05mm/CNPM/tree/Hoang-ticket-transaction
[lookup]: https://github.com/minhminh05mm/CNPM/tree/Quang-ticket-lookup
[integration]: https://github.com/minhminh05mm/CNPM/tree/Phuc-integration-demo
[integration-doc]: https://github.com/minhminh05mm/CNPM/blob/73deccb385c48a56158404ed73a6a516775d5dc5/C5_Ket_qua_xay_dung.docx
[test-first]: https://github.com/minhminh05mm/CNPM/tree/Tien-test-report
[test-branch]: https://github.com/minhminh05mm/CNPM/tree/Tien-test-report-v2
[test-readme]: https://github.com/minhminh05mm/CNPM/blob/10f9a5fda0672fbaae9436a93f58deed90ec9627/tests_c5/README.md
[test-doc]: https://github.com/minhminh05mm/CNPM/blob/10f9a5fda0672fbaae9436a93f58deed90ec9627/Bao_cao_kiem_thu_C5.docx
[test-junit]: https://github.com/minhminh05mm/CNPM/blob/10f9a5fda0672fbaae9436a93f58deed90ec9627/tests_c5/results/retest/pytest.xml
[test-unittest]: https://github.com/minhminh05mm/CNPM/blob/10f9a5fda0672fbaae9436a93f58deed90ec9627/tests_c5/results/retest/unittest.log
[test-ui]: https://github.com/minhminh05mm/CNPM/blob/10f9a5fda0672fbaae9436a93f58deed90ec9627/tests_c5/results/retest/ui/ui_results.json
[test-perf]: https://github.com/minhminh05mm/CNPM/blob/10f9a5fda0672fbaae9436a93f58deed90ec9627/tests_c5/results/retest/perf/nfr01_perf.json
[tc43]: https://github.com/minhminh05mm/CNPM/blob/10f9a5fda0672fbaae9436a93f58deed90ec9627/tests_c5/results/supplemental/verified_demo_uat_2026-12-03.json#L5-L166
[tc54]: https://github.com/minhminh05mm/CNPM/blob/10f9a5fda0672fbaae9436a93f58deed90ec9627/tests_c5/results/supplemental/verified_demo_uat_2026-12-03.json#L167-L203
[seat-proof]: https://github.com/minhminh05mm/CNPM/blob/10f9a5fda0672fbaae9436a93f58deed90ec9627/tests_c5/results/supplemental/TC47_quay_ba_trang_thai.png
[printer-proof]: https://github.com/minhminh05mm/CNPM/blob/10f9a5fda0672fbaae9436a93f58deed90ec9627/tests_c5/results/supplemental/TC43_quay_lenh_in.png
[report-proof]: https://github.com/minhminh05mm/CNPM/blob/10f9a5fda0672fbaae9436a93f58deed90ec9627/tests_c5/results/retest/ui/chrome-desktop_TC59_bao_cao_tren_giao_dien.png
