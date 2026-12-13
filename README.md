# Yến Sào Thiên Nga – Product Manager V3.0.1

## V3.0.1 – Tồn kho theo hương vị và lô

- Trong **Admin → Quản lý tồn kho**, chọn sản phẩm và hương vị. Nhập mã lô, hạn sử dụng, số lượng thực tế còn trong lô và giá vốn một sản phẩm (VNĐ). Sản phẩm không có hương vị có một dòng tồn riêng. Dùng **Sửa lô** để kiểm kê lại số lượng hoặc sửa thông tin nhập sai.
- Đơn hàng được trừ kho ngay khi lưu thành công. Hệ thống ưu tiên lô còn hạn có hạn sử dụng gần nhất. Lô được bán đến hết ngày hạn sử dụng theo giờ Việt Nam. Khách chỉ đặt được số lượng còn bán của hương vị đã chọn.
- Hủy đơn đã trừ kho sẽ hoàn số lượng về đúng các lô. Mở lại đơn đã hủy sẽ kiểm tra và trừ từ tồn còn hạn hiện tại. Admin xem các lô đã dùng trong chi tiết đơn.
- Admin cảnh báo hết hàng, sắp hết hàng (1–5 sản phẩm) và các lô còn tồn sắp hết hạn (trong 7 ngày) hoặc đã hết hạn. **Tắt bán / Bật bán** vẫn điều khiển việc bán sản phẩm. Lô của sản phẩm hoặc hương vị đã gỡ vẫn có trong danh sách lô để kiểm kê và nhận hàng hoàn.
- **Thống kê doanh thu** và file Excel có thêm giá vốn và lợi nhuận gộp của đơn hoàn thành. Giá vốn được ghi tại lần trừ kho. Lợi nhuận gộp bằng doanh thu trừ giá vốn hàng bán. Thống kê giữ doanh thu của đơn cũ và đếm riêng số đơn chưa có giá vốn.

### Nâng cấp từ V2.5

1. Khi thực hiện nâng cấp, dừng máy chủ và sao lưu thư mục `database`, `storage` và `config.bat` nếu có. Giữ riêng bản sao trước nâng cấp.
2. Dùng mã nguồn V3.0.1 cùng cơ sở dữ liệu, ảnh và cấu hình hiện có. Lần khởi động đầu tiên tự thêm các bảng kho vào `database/products.db`. Sản phẩm, trạng thái bật/tắt bán, ảnh, đơn hàng và mật khẩu Admin được giữ lại.
3. Nhập tồn khả dụng thực tế theo lô/hương vị trước khi mở bán. Với các đơn V2.5 còn xử lý, trừ phần hàng đã dành cho các đơn đó khi xác định số lượng mở kho. Những đơn này tiếp tục đổi trạng thái như cũ và không phát sinh trừ/hoàn kho tự động. Tồn của hương vị chưa nhập lô bắt đầu từ 0.
4. Nếu cần quay lại V2.5 sau khi đã phát sinh đơn V3.0.1, sao lưu dữ liệu hiện tại để đối chiếu trước khi khôi phục bản cũ. Bản sao trước nâng cấp chỉ chứa dữ liệu đến thời điểm sao lưu.

### Kiểm thử

Chạy từ thư mục dự án sau khi cài `backend/requirements.txt`. Bộ kiểm thử dùng các cơ sở dữ liệu SQLite tạm thời.

```powershell
python -m unittest discover -s tests -v
```

## Tính năng
- Giữ giao diện website hiện tại, giỏ hàng, mục Công dụng và hai ảnh yến 100gr/50gr đã nhúng ở bản gốc.
- Trang quản trị tại `/admin`, đăng nhập bằng PIN.
- Thêm/sửa/xóa sản phẩm, tải ảnh lên, quản lý hương vị.
- Database SQLite được truy cập qua API; website công khai đọc dữ liệu từ API. Các trình duyệt tự tải lại danh sách mỗi 15 giây.

## Chạy trên Windows
1. Cài Python 3.10 trở lên trên máy chủ.
2. Giải nén toàn bộ thư mục vào máy tính sẽ làm máy chủ.
3. Mở `start_server.bat`. Lần đầu cần Internet để cài thư viện Python.
4. Trên máy chủ mở `http://localhost:8000`. Máy khác cùng mạng mở `http://IP-MAY-CHU:8000`.
5. Mở `http://IP-MAY-CHU:8000/admin` để quản trị.

## Bảo mật bắt buộc trước khi dùng thật
- PIN mặc định trong file chạy là `123456`. Đổi dòng `set THIENNGA_ADMIN_PIN=123456` trong `start_server.bat` thành PIN riêng trước khi chạy.
- Chỉ mở cổng 8000 trong mạng LAN tin cậy; không port-forward ra Internet. PIN được xác thực phía server, token quản trị hết hạn sau 8 giờ.
- Không đặt database trực tiếp trên thư mục SMB dùng chung. Hãy chạy server trên một PC và để database trên ổ cục bộ của PC đó. Sao lưu định kỳ thư mục `database` và `storage`.
- Bản này chưa có thanh toán trực tuyến, HTTPS hoặc tài khoản nhiều quản trị viên.

## Dữ liệu
- `database/products.db`: dữ liệu thật, tự tạo khi chạy lần đầu.
- `database/seed_products.json`: 4 sản phẩm ban đầu.
- `storage/product_images`: ảnh sản phẩm, bao gồm ảnh 100gr và 50gr đã trích từ HTML cũ.

## V2 - Đơn hàng, Telegram, Zalo
- Đơn hàng được lưu vào SQLite; Admin xem tại /admin, cập nhật trạng thái, làm mới tự động mỗi 15 giây.
- Telegram: tạo bot bằng @BotFather; Phú và Loan mở bot và bấm Start. Dùng API getUpdates của bot để lấy chat.id của từng người (không chia sẻ token). Sao chép config.example.bat thành config.bat, đặt PIN riêng, token và hai chat ID phân cách bằng dấu phẩy. Khởi động lại server. Không đưa config.bat lên mạng hoặc chia sẻ ZIP chứa token.
- Telegram gửi sau khi lưu đơn; nếu chưa cấu hình hoặc gửi lỗi, Admin vẫn nhận đơn và có thể bấm Gửi lại Telegram. Không gửi lại cho chat đã ghi nhận thành công. Nếu máy chủ dừng đột ngột, kiểm tra đơn chờ gửi và gửi lại thủ công.
- Zalo: khách sao chép đơn rồi mở Zalo Phú hoặc Loan, tự dán và gửi. Không tự động gửi Zalo cá nhân. Cần xác nhận hai tài khoản cho phép liên hệ.
- Dữ liệu khách hàng được lưu trên máy chủ và chuyển qua Telegram nếu bật. Chỉ cấp quyền quản trị cho người có trách nhiệm. Sao lưu database/products.db khi máy chủ đã dừng. Đổi PIN mặc định; chỉ dùng LAN tin cậy, cần HTTPS, giới hạn truy cập và chống spam trước khi công khai Internet.

## Đổi mật khẩu Admin
Sau khi đăng nhập, mở Đổi mật khẩu, nhập mật khẩu hiện tại và mật khẩu mới (ít nhất 8 ký tự), xác nhận rồi lưu. Các phiên đăng nhập cũ bị thu hồi. Mật khẩu được lưu dưới dạng băm trong database/products.db; biến THIENNGA_ADMIN_PIN chỉ dùng khi khởi tạo thông tin đăng nhập lần đầu. Giữ lại cơ sở dữ liệu khi nâng cấp.


## V2.4
Admin: bật âm thanh bằng nút chuông sau khi đăng nhập; kiểm tra đơn mới mỗi 15 giây khi trang hoạt động (trình duyệt có thể trì hoãn). Số trên tab là mọi đơn chưa hoàn thành/chưa hủy. Xuất Excel toàn bộ đơn hàng. Doanh thu theo ngày, tuần, tháng, năm và tổng, theo ngày tạo đơn, chỉ đơn hoàn thành.

## V2.5 - Quản lý tồn hàng
Trong Admin > Quản lý sản phẩm, dùng Tắt bán / Bật bán. Sản phẩm hết hàng vẫn hiển thị nhưng không đặt mua được. Cơ sở dữ liệu cũ tự bổ sung trạng thái khi khởi động; nên sao lưu trước khi nâng cấp.
