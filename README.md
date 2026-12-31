# Facebook Auto Posting Tool

## Comment ảnh vào bài đã đăng

Sau khi bài Facebook đã xử lý xong, chạy chế độ comment:

```bat
.venv\Scripts\python.exe main.py --comment
```

Chế độ `--comment` không đăng bài mới và tự bắt đầu luồng comment. Tool mở lần lượt 7 group đã cấu hình, tìm bài mới nhất của tài khoản đang đăng nhập trong mỗi group, rồi comment cùng một ảnh kèm chữ `Đã bay`. Nếu folder `Comment` không có ảnh thì tool chỉ comment chữ `up`.

Ảnh comment lấy từ folder `Comment`, xem phần **Lấy ảnh từ Dropbox**.

Tool lấy ảnh đầu tiên theo tên file (`.jpg`, `.jpeg`, `.png`, `.webp`) và gắn thẳng vào ô comment. Tool chỉ gửi khi ảnh đã hiện trong ô comment, gửi lại nếu comment vẫn nằm trong ô, và thử lại một lần các group bị lỗi. Mỗi lần chạy dùng một ảnh mới: ảnh đã lên ít nhất một group sẽ bị xóa, và nếu còn group lỗi thì tool liệt kê tên các group đó.

## Treo app để tự comment

Cứ để cửa sổ app mở: 60 phút sau mỗi lượt đăng hoặc comment, app tự comment một ảnh mới vào các group, lặp lại cho đến khi tắt app. Lượt nào folder `Comment` hết ảnh thì app comment chữ `up`. Bỏ tick **Treo app** ở cuối cửa sổ nếu không muốn tự comment. Muốn đổi khoảng cách, sửa `AUTO_COMMENT_MINUTES` đầu file `main.py`.

- `.venv\Scripts\python.exe main.py`: mở lên là đăng bài, sau đó cứ 60 phút comment một lượt.
- `.venv\Scripts\python.exe main.py --comment`: mở lên là comment ngay, sau đó cứ 60 phút một lượt.

Lượt tự chạy không hiện hộp thoại: kết quả ghi ở dòng trạng thái và trong `auto-comment.log`. Nếu Facebook đòi đăng nhập hoặc xác minh, app tự tắt chế độ này. Laptop phải đang mở, không Sleep.

## Đăng bài

Tool local trên Windows để tạo cùng một bài Facebook trong 2 lượt đăng: trước tiên vào group TTCN Joyce bằng URL trực tiếp cùng 8 group phụ đã chọn trên giao diện; tiếp theo vào group `FCO - Mua Bán Acc FC Online Vietnam` bằng URL trực tiếp cùng 9 group phụ đã cấu hình.

## Tính năng

- Tự lấy ảnh từ Dropbox qua internet, hoặc đọc từ folder trên máy.
- Cho phép từ 1 đến tối đa 80 ảnh cho mỗi bài.
- Tự mở Chrome và dùng profile đăng nhập riêng của tool.
- Mở trực tiếp URL của từng group chính, không tìm group qua Facebook Search.
- Đăng TTCN Joyce trước, sau đó đăng group chính thứ hai và các group phụ tương ứng qua popup **Thêm nhóm**.
- Nhập caption mặc định: `Tặng ae ít đồ cổ sưu tầm 💥💥`.
- Chờ Facebook xử lý xong ảnh và kiểm tra caption trước khi báo hoàn tất.
- Tự bắt đầu luồng đăng sau khi chạy app, không cần bấm nút mở Facebook.

## Cấu trúc ảnh Dropbox

Folder Dropbox hiện dùng:

```text
Dropbox\\FConline\\
├── 001.jpg
├── 002.jpg
├── ...
└── 086.jpg
```

Ảnh có thể dùng `.jpg`, `.jpeg`, `.png` hoặc `.webp`. App lấy tối đa 80 ảnh đầu theo thứ tự tên file. Vì vậy nên dùng tên có số 0 ở đầu như `001.jpg`, `002.jpg` để thứ tự luôn ổn định.

Nếu muốn tự chỉ định thứ tự, tạo file `order.txt` trong folder ảnh và ghi tên file, mỗi dòng một ảnh:

```text
anh-uu-tien.jpg
anh-so-02.png
anh-so-03.jpg
```

App sẽ ưu tiên thứ tự trong `order.txt`, sau đó thêm các ảnh còn lại theo tên file.

## Cài đặt lần đầu

Mở Command Prompt (cmd) trong thư mục project:

```bat
py -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Chạy tool

```bat
cd /d C:\facebook-post-tool
.venv\Scripts\python.exe main.py
```

App sẽ tự lấy ảnh từ Dropbox và bắt đầu luồng đăng. Lần đầu, đăng nhập Facebook và hoàn tất 2FA/checkpoint trực tiếp trong Chrome nếu được yêu cầu.

## Lấy ảnh từ Dropbox

Không cần cài Dropbox. App đọc ảnh qua internet, và xóa ảnh comment trên Dropbox sau khi dùng.

Làm một lần:

1. Mở https://www.dropbox.com/developers/apps, bấm **Create app**, chọn **Scoped access** rồi **App folder**, đặt tên bất kỳ. Với **App folder**, app chỉ đụng được vào đúng folder của nó.
2. Ở tab **Permissions**, tick `files.metadata.read`, `files.content.read`, `files.content.write` rồi bấm **Submit**.
3. Ở tab **Settings**, sao chép **App key**.
4. Mở tool. Khi chưa có ảnh, nó tự hiện cửa sổ kết nối (hoặc bấm **Dropbox**). Dán App key, bấm **Mở trang cho phép** rồi bấm Cho phép. Giữ trang có mã đó.
5. Trên dropbox.com, mục **All files** giờ có folder `Apps/<tên app>` (có thể hiện là `Ứng dụng`). Chuyển 2 folder `FCOnline` và `Comment` vào đó.
6. Quay lại tool, dán mã rồi bấm **Kết nối**. Nếu báo mã hết hạn thì bấm **Dropbox** và lấy mã mới.

- Ảnh đăng bài được cập nhật trước mỗi lần đăng.
- Mỗi lượt comment lấy ảnh đầu tiên theo tên trong `Comment`. Ảnh đã lên ít nhất một group thì bị xóa trên Dropbox; xóa nhầm vẫn khôi phục được trong **Deleted files** một thời gian.
- Nếu lúc đó không xóa được (ví dụ mất mạng), app không dùng lại ảnh đó và xóa ở lượt sau.
- Thông tin kết nối lưu trong `.facebook_post_settings.json` trên máy, không đưa lên GitHub. Muốn hủy thì vào phần **Connected apps** trong cài đặt Dropbox.

Nếu ảnh có sẵn trên máy thì bấm **Folder máy** để chọn folder ảnh đăng bài. Ảnh comment phải nằm trong folder tên `Comment` ngay bên cạnh.

## Đồng bộ sang máy khác

Đưa code lên GitHub, còn ảnh và dữ liệu đăng nhập không đưa lên GitHub.

Trên máy mới:

```bat
git clone https://github.com/USERNAME/facebook-post-tool.git C:\facebook-post-tool
cd /d C:\facebook-post-tool
py -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe main.py
```

Sau đó kết nối lại Dropbox trên máy mới (dùng lại App key cũ) và đăng nhập Facebook trong Chrome profile của máy đó.

Không commit các thư mục/file local sau:

```text
.venv\\
chrome-profile\\
.facebook_post_settings.json
images\\
dropbox-cache\\
```

## Lưu ý

- Nếu lần chạy trước dừng giữa chừng, tool hỏi có bỏ qua các group đã gửi không để tránh đăng trùng. Tiến độ lưu trong `.facebook_post_progress.json`.
- Khi có lỗi, Chrome được giữ mở để kiểm tra. Đóng cửa sổ Chrome đó trước khi chạy lại.
- Facebook có thể yêu cầu đăng nhập, 2FA, CAPTCHA hoặc checkpoint.
- Tool không vượt qua các bước xác minh của Facebook.
- Với nhiều ảnh, quá trình upload và xử lý có thể lâu; không đóng Chrome khi đang đăng.
- Tool chỉ báo hoàn tất sau khi trạng thái đăng kết thúc và caption được kiểm tra trên trang.
- Giao diện Facebook có thể thay đổi, khiến bộ chọn phần tử cần cập nhật.
