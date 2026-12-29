# Facebook Auto Posting Tool

## Comment ảnh vào bài đã đăng

Sau khi bài Facebook đã xử lý xong, chạy chế độ comment:

```powershell
python main.py --comment
```

Chế độ `--comment` không đăng bài mới và tự bắt đầu luồng comment. Tool mở lần lượt 7 group đã cấu hình, tìm bài mới nhất của tài khoản đang đăng nhập trong mỗi group, rồi comment cùng một ảnh kèm chữ `Đã bay`.

Đặt ảnh comment trong folder `Comment` nằm cùng cấp với folder ảnh chính. Ví dụ, nếu folder ảnh chính là `C:\Users\TEN_USER\Dropbox\FCOnline` thì dùng:

```text
C:\Users\TEN_USER\Dropbox\Comment\
```

Tool lấy ảnh đầu tiên theo tên file (`.jpg`, `.jpeg`, `.png`, `.webp`) và gắn thẳng vào ô comment (nếu không được thì mới dán bằng `Ctrl+V`). Tool chỉ gửi khi ảnh đã hiện trong ô comment, gửi lại nếu comment vẫn nằm trong ô, và thử lại một lần các group bị lỗi. Mỗi lần chạy dùng một ảnh mới: ảnh đã lên ít nhất một group sẽ bị xóa khỏi folder `Comment`, và nếu còn group lỗi thì tool liệt kê tên các group đó.

## Treo app để tự comment

Cứ để cửa sổ app mở: 60 phút sau mỗi lượt đăng hoặc comment, app tự comment một ảnh mới vào các group, lặp lại cho đến khi tắt app. Lượt nào folder `Comment` hết ảnh thì app bỏ qua. Bỏ tick **Treo app** ở cuối cửa sổ nếu không muốn tự comment. Muốn đổi khoảng cách, sửa `AUTO_COMMENT_MINUTES` đầu file `main.py`.

- `python main.py`: mở lên là đăng bài, sau đó cứ 60 phút comment một lượt.
- `python main.py --comment`: mở lên là comment ngay, sau đó cứ 60 phút một lượt.

Lượt tự chạy không hiện hộp thoại: kết quả ghi ở dòng trạng thái và trong `auto-comment.log`. Nếu Facebook đòi đăng nhập hoặc xác minh, app tự tắt chế độ này. Laptop phải đang mở, không Sleep.

## Tìm thẻ trong ảnh

Bấm đúp `tim-the.bat` (hoặc chạy `python search.py`) rồi gõ tên cầu thủ:

- `neymar`: mọi mùa của Neymar.
- `ronaldo 22ts`: đúng một mùa.
- `neymar, ronaldo`: nhiều người, cách nhau bằng dấu phẩy.
- `?`: các thẻ tool chưa đọc được tên hoặc mùa.

Bấm vào thẻ để mở ảnh gốc. Chuột phải để sửa tên hoặc mùa: khi game có mùa mới, tool hiện `?`, chỉ cần đặt tên mùa đó một lần. Mẫu nhãn mùa nằm trong `seasons.json`.

Lần đầu tool đọc hết ảnh mất khoảng 1 phút, sau đó chỉ đọc ảnh mới hoặc ảnh vừa sửa. Bấm **Quét lại** nếu đổi ảnh khi cửa sổ đang mở. Tool chỉ đọc folder ảnh, không sửa gì trong đó.

Xem kết quả ngay trong terminal: `python search.py neymar, ronaldo`.

## Đăng bài

Tool local trên Windows để tạo cùng một bài Facebook trong 2 lượt đăng: trước tiên vào group TTCN Joyce bằng URL trực tiếp cùng 8 group phụ đã chọn trên giao diện; tiếp theo vào group `FCO - Mua Bán Acc FC Online Vietnam` bằng URL trực tiếp cùng 9 group phụ đã cấu hình.

## Tính năng

- Tự đọc ảnh từ folder Dropbox đã chọn.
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

Mở PowerShell trong thư mục project:

```powershell
py -m venv .venv
.\\.venv\\Scripts\\Activate.ps1
python -m pip install -r requirements.txt
python -m playwright install chromium
```

Nếu PowerShell chặn script:

```powershell
Set-ExecutionPolicy -Scope Process Bypass
```

## Chạy tool

```powershell
cd C:\facebook-post-tool
.\\.venv\\Scripts\\Activate.ps1
python main.py
```

App sẽ tự nạp folder Dropbox đã lưu và bắt đầu luồng đăng. Lần đầu, đăng nhập Facebook và hoàn tất 2FA/checkpoint trực tiếp trong Chrome nếu được yêu cầu.

## Chọn folder Dropbox

Nếu chưa chọn folder hoặc đổi máy:

1. Chạy `python main.py`.
2. Bấm **Đổi folder**.
3. Chọn folder Dropbox cá nhân `FConline`.
4. Đảm bảo Dropbox đã đồng bộ ảnh về laptop trước khi chạy đăng bài.

App lưu đường dẫn folder local trong `.facebook_post_settings.json`.

## Đồng bộ sang máy khác

Đưa code lên GitHub, còn ảnh và dữ liệu đăng nhập không đưa lên GitHub.

Trên máy mới:

```powershell
git clone https://github.com/USERNAME/facebook-post-tool.git C:\facebook-post-tool
cd C:\facebook-post-tool
py -m venv .venv
.\\.venv\\Scripts\\Activate.ps1
python -m pip install -r requirements.txt
python -m playwright install chromium
python main.py
```

Sau đó chọn lại folder Dropbox `FConline` trên máy mới và đăng nhập Facebook trong Chrome profile của máy đó.

Không commit các thư mục/file local sau:

```text
.venv\\
chrome-profile\\
.facebook_post_settings.json
images\\
```

## Lưu ý

- Nếu lần chạy trước dừng giữa chừng, tool hỏi có bỏ qua các group đã gửi không để tránh đăng trùng. Tiến độ lưu trong `.facebook_post_progress.json`.
- Khi có lỗi, Chrome được giữ mở để kiểm tra. Đóng cửa sổ Chrome đó trước khi chạy lại.
- Facebook có thể yêu cầu đăng nhập, 2FA, CAPTCHA hoặc checkpoint.
- Tool không vượt qua các bước xác minh của Facebook.
- Với nhiều ảnh, quá trình upload và xử lý có thể lâu; không đóng Chrome khi đang đăng.
- Tool chỉ báo hoàn tất sau khi trạng thái đăng kết thúc và caption được kiểm tra trên trang.
- Giao diện Facebook có thể thay đổi, khiến bộ chọn phần tử cần cập nhật.
