# Báo cáo chấm công KiotViet tự động

Chương trình đăng nhập KiotViet bằng trình duyệt, tải bảng chấm công của tất cả chi nhánh, tạo file Excel và gửi báo cáo qua email. GitHub Actions giúp hệ thống chạy kể cả khi máy tính của bạn đã tắt.

## Giao diện web

Web có ba chế độ, cho phép tải Excel trực tiếp hoặc nhập địa chỉ Gmail để nhận file. Web hoạt động độc lập với lịch gửi email.

| Chế độ | Khoảng dữ liệu |
|---|---|
| Hôm nay | Ngày hiện tại theo giờ Việt Nam |
| Manual | Từ ngày 1 của tháng hiện tại đến hôm nay |
| Custom | Một ngày hoặc khoảng ngày tự chọn, kể cả qua nhiều tháng |

### Chạy web trên máy tính

Sau khi cài đặt theo mục 1, thêm mật khẩu truy cập web riêng trong file `.env`.

```env
WEB_ACCESS_PASSWORD=mat_khau_rieng_cua_web
WEB_ADMIN_EMAIL=
```

Chạy:

```powershell
python web_app.py
```

Mở [http://127.0.0.1:8000](http://127.0.0.1:8000). Đăng nhập bằng tên `admin` và mật khẩu WEB_ACCESS_PASSWORD đã đặt lần đầu. Nếu chưa thiết lập mật khẩu khi chạy trên máy cá nhân, chương trình tạo mật khẩu ngẫu nhiên trong Terminal và lưu bản băm.

Sau đó nhập tên gian hàng, tên tài khoản và mật khẩu KiotViet, chọn khoảng ngày, bấm **Đăng nhập & tạo báo cáo**. Khi báo cáo sẵn sàng, chọn **Tải file Excel** hoặc nhập Gmail vào ô nhận báo cáo và bấm **Gửi file qua email**.

Web sử dụng tài khoản KiotViet anh nhập cho mỗi lượt tạo báo cáo. Các thông tin đăng nhập chỉ được giữ trong bộ nhớ của lượt xử lý và giải phóng khi kết thúc; không ghi vào file .env, cookie, cơ sở dữ liệu hoặc nhật ký. Mật khẩu được xóa khỏi form ngay khi gửi yêu cầu.

### Quên mật khẩu quản trị

Tại trang đăng nhập, bấm **Quên mật khẩu? → Gửi liên kết qua Gmail**. Email đặt lại mật khẩu được gửi đến WEB_ADMIN_EMAIL, hoặc SMTP_USER nếu WEB_ADMIN_EMAIL để trống. Mở liên kết trong 15 phút và đặt mật khẩu mới ít nhất 12 ký tự.

Mật khẩu mới có hiệu lực ngay và được lưu dưới dạng băm trong thư mục riêng `.web-state/`. Các phiên đăng nhập cũ hết hiệu lực. WEB_ACCESS_PASSWORD chỉ dùng để khởi tạo lần đầu, mật khẩu đã đổi được giữ khi khởi động lại web trong cùng thư mục hoặc Codespace. Nếu xóa Codespace, cần cập nhật secret khởi tạo trước khi tạo lại.

### Truy cập từ nơi khác bằng GitHub Codespaces

1. Tạo repository **Private** và đưa mã nguồn dự án lên GitHub (bao gồm thư mục `.devcontainer`, `templates`, `static`).
2. Trong repository → **Settings → Secrets and variables → Codespaces**, đảm bảo đã có các secret WEB_ACCESS_PASSWORD, SMTP_USER và SMTP_PASSWORD. Nếu Gmail dùng để nhận liên kết đặt lại mật khẩu khác địa chỉ SMTP_USER, thêm WEB_ADMIN_EMAIL. Web không cần KiotViet Secrets trong Codespaces. Các secret Codespaces độc lập với GitHub Actions Secrets.
3. Mở repository → **Code → Codespaces → Create codespace**. Chờ cài đặt Python, Chromium và khởi động web tự động.
4. Trong Codespace, mở tab **Ports**, tìm cổng 8000 và kiểm tra **Port Visibility = Private**. Bấm **Open in Browser**.
5. Sao chép địa chỉ HTTPS được tạo để mở trên thiết bị khác bằng chính tài khoản GitHub đã tạo Codespace. Sau khi GitHub xác thực, đăng nhập web bằng `admin` và mật khẩu riêng.

Nếu web chưa mở, chạy `python web_app.py` trong Terminal của Codespace. Nếu vừa thêm secret, khởi động lại Codespace.

Nếu việc cài đặt ban đầu bị dừng do lỗi kho gói Yarn, chạy trong Terminal của Codespace:

```bash
git pull --ff-only
bash .devcontainer/setup.sh
bash .devcontainer/start-web.sh
```

Script cài Chromium từ kho Debian chính thức có xác thực chữ ký. Không cần thay đổi các nguồn phần mềm khác.

Codespace phải đang hoạt động để truy cập web, có thể tự dừng khi không sử dụng và chịu hạn mức giờ chạy của GitHub. Khi cần, mở Codespace lại từ [github.com/codespaces](https://github.com/codespaces). Lịch GitHub Actions ở mục 5 hoạt động độc lập. GitHub Pages chỉ phục vụ website tĩnh nên không chạy được Python/Chromium của dự án.

### Bảo mật

- Ưu tiên giữ repository và cổng Codespaces ở chế độ Private. Nếu công khai mã nguồn, vẫn giữ cổng Codespaces ở chế độ Private và giữ thông tin bí mật trong Secrets. Bật xác minh hai bước cho GitHub.
- Chỉ sử dụng đường dẫn HTTPS của Codespaces khi truy cập từ thiết bị khác. Web cục bộ chỉ lắng nghe trên 127.0.0.1.
- Web yêu cầu đăng nhập quản trị; mật khẩu quản trị được lưu dưới dạng băm. Tài khoản KiotViet do người dùng nhập chỉ tồn tại trong RAM của lượt chạy. Mỗi lượt dùng phiên Chromium riêng.
- File Excel tạm được xóa sau khi xử lý, bản tải xuống chỉ dùng được trong phiên quản trị đã tạo báo cáo, tối đa 15 phút hoặc đến khi tạo báo cáo tiếp theo hay đăng xuất. Mỗi báo cáo cho phép gửi tới tối đa 3 địa chỉ/lượt gửi để hạn chế gửi nhầm và lạm dụng SMTP.
- `.env`, file Excel, dữ liệu debug và thư viện cài đặt đã được đưa vào `.gitignore`. Chỉ cấu hình tài khoản dùng cho lịch email trong GitHub Actions Secrets.

GitHub Pages miễn phí chỉ chạy HTML, CSS và JavaScript tĩnh. [Cổng truy cập chấm công](https://pnknguyen27.github.io/kiotviet-attendance/) được xuất bản từ thư mục `docs/`. Trang này dẫn đến ứng dụng Python/Chromium đã chạy trên Codespaces Private và có liên kết khởi động lại Codespace khi cần. Không nhập mật khẩu tại trang GitHub Pages.

Codespaces có hạn mức sử dụng miễn phí theo tài khoản, dừng khi không sử dụng. Nếu cần web hoạt động liên tục, cần dịch vụ hosting hỗ trợ Python và trình duyệt máy chủ. Lịch gửi tự động vẫn cần tài khoản KiotViet riêng trong GitHub Actions Secrets; web không đọc tài khoản đó. Nếu repository Public, workflow không tải artifact debug chứa dữ liệu nhạy cảm.

## 1. Cài đặt lần đầu

Yêu cầu Python 3.10 trở lên. Mở Terminal PowerShell trong VS Code tại thư mục dự án, chạy từng lệnh:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m playwright install --only-shell chromium
python -m unittest discover -s tests
```

Nếu chưa có file `.env`, tạo bằng lệnh:

```powershell
Copy-Item .env.example .env
```

## 2. Điền thông tin tài khoản

Mở file `.env` và điền các thông tin sau.

| Biến | Cách điền |
|---|---|
| KIOTVIET_RETAILER | Tên gian hàng. Ví dụ `cuahangabc` từ địa chỉ `cuahangabc.kiotviet.vn` |
| KIOTVIET_USERNAME | Tài khoản có quyền xuất chấm công các chi nhánh |
| KIOTVIET_PASSWORD | Mật khẩu KiotViet |
| SMTP_USER | Địa chỉ Gmail dùng để gửi báo cáo |
| SMTP_PASSWORD | Mật khẩu ứng dụng Gmail (cần bật xác minh hai bước) |
| EMAIL_TO | Email nhận báo cáo. Nhiều địa chỉ cách nhau bằng dấu phẩy |
| SMTP_HOST | `smtp.gmail.com` |
| SMTP_PORT | `465` |

Giữ file `.env` trên máy cá nhân vì chứa mật khẩu.

**Cách lấy SMTP_PASSWORD cho Gmail**

1. Đăng nhập tài khoản Gmail dùng để gửi báo cáo.
2. Bật [xác minh hai bước](https://myaccount.google.com/security).
3. Mở [trang mật khẩu ứng dụng](https://myaccount.google.com/apppasswords), đặt tên ứng dụng và tạo mật khẩu.
4. Sao chép mã 16 ký tự, bỏ khoảng trắng phân nhóm rồi điền vào `SMTP_PASSWORD` trong `.env`.

## 3. Chọn thời gian báo cáo

Chỉnh bốn dòng dưới đây trong file `.env` theo nhu cầu.

| Báo cáo | REPORT_MODE | DAY | MONTH | YEAR |
|---|---|---|---|---|
| Hôm nay | daily | Để trống | Để trống | Để trống |
| Ngày 20/12/2026 | daily | 20 | 12 | 2026 |
| Tháng hiện tại | monthly | Để trống | Để trống | Để trống |
| Tháng 12/2026 | monthly | Để trống | 12 | 2026 |
| Tháng trước | previous_month | Để trống | Để trống | Để trống |

Ví dụ, để gửi báo cáo hôm nay:

```env
REPORT_MODE=daily
DAY=
MONTH=
YEAR=
```

Ngày, tháng và năm để trống lấy theo giờ Việt Nam. Chế độ `monthly` bỏ qua DAY, còn `previous_month` tự xác định tháng trước.

## 4. Chạy thử trên máy tính

Đóng file báo cáo nếu đang mở trong Excel. Điền email nhận thử trong `EMAIL_TO`, sau đó chạy:

```powershell
python main.py
```

Chương trình sẽ tải dữ liệu, tạo file `output/BẢNG CHẤM CÔNG CHT.xlsx` và gửi email thật.

Kiểm tra số chi nhánh, số ca và tổng giờ làm với KiotViet trước khi đưa vào sử dụng chính thức. Các bộ chọn trên giao diện KiotViet cần được xác nhận bằng tài khoản thực tế.

## 5. Thiết lập GitHub Actions

### Cấu hình một lần

1. Tạo repository GitHub ở chế độ **Private**.
2. Đưa mã nguồn, thư mục `.github`, `tests`, README, `.gitignore` và `.env.example` lên nhánh mặc định. Giữ file `.env`, Excel chấm công và thư mục debug ở máy cá nhân.
3. Vào repository → **Settings → Secrets and variables → Actions → New repository secret**.
4. Tạo sáu Secrets bên dưới, với giá trị tương ứng trong file `.env`.

| Secrets cần tạo |
|---|
| KIOTVIET_RETAILER |
| KIOTVIET_USERNAME |
| KIOTVIET_PASSWORD |
| SMTP_USER |
| SMTP_PASSWORD |
| EMAIL_TO |

Nếu sử dụng máy chủ email khác Gmail, cấu hình `SMTP_HOST` và `SMTP_PORT` trong môi trường của bước chạy workflow. Cổng 465 dùng SSL/TLS, các cổng khác dùng STARTTLS.

### Lịch gửi tự động

| Giờ Việt Nam | Nội dung |
|---|---|
| 23:00 mỗi ngày | Báo cáo riêng ngày hôm đó |
| 07:00 ngày 1 mỗi tháng | Báo cáo toàn bộ tháng vừa kết thúc |

Ví dụ, 07:00 ngày 01/01/2027 sẽ gửi báo cáo tháng 12/2026. GitHub có thể chạy trễ nếu máy chủ đang bận.

### Gửi báo cáo thủ công

Vào **Actions → Daily attendance → Run workflow**.

- Chọn `mode = daily` và nhập `day`, `month`, `year` để báo cáo một ngày cụ thể.
- Chọn `mode = monthly` và nhập `month`, `year` để báo cáo cả tháng.
- Để trống ngày/tháng/năm để sử dụng thời gian hiện tại tương ứng với chế độ đã chọn.

Bấm **Run workflow**. Mỗi lần chạy thành công sẽ gửi thêm một email.

## 6. Nội dung báo cáo Excel

- Mỗi chi nhánh có một sheet riêng, kể cả khi không có ca làm.
- Dữ liệu lấy từ sheet `Bảng chi tiết chấm công` của KiotViet. Báo cáo ngày lọc đúng ngày đã chọn trước khi tính tổng.
- Mỗi dòng có ít nhất một giờ vào hoặc giờ ra được tính là một ca.
- Ca thiếu giờ vào/ra được tô màu cảnh báo và không tính số giờ làm.
- Ca qua đêm được tính đến ngày tiếp theo.

Giờ làm được làm tròn theo file mẫu: làm tròn xuống từng nửa giờ, cộng thêm 0,5 giờ nếu phần dư đạt 20 phút. Ví dụ 4 giờ 15 phút tính 4 giờ, 4 giờ 20 phút tính 4,5 giờ. Số giờ trong Excel là giá trị đã tính sẵn.

Email có tổng số ca, tổng giờ làm và số ca thiếu giờ vào/ra của từng chi nhánh.

## 7. Xử lý lỗi

| Vấn đề | Cách kiểm tra |
|---|---|
| Lỗi đăng nhập | Kiểm tra tên gian hàng, mật khẩu và quyền tài khoản |
| CAPTCHA hoặc xác minh bổ sung | Xử lý xác minh với quản trị viên tài khoản |
| Lỗi gửi email | Kiểm tra Gmail, mật khẩu ứng dụng và email nhận |
| Lỗi giao diện, tải Excel | Xem ảnh và thông tin trong thư mục `debug/` hoặc GitHub Actions → Artifacts |
| Chấm công bổ sung sau giờ gửi | Chạy thủ công lại ngày hoặc tháng tương ứng |

Khi có lỗi, chương trình cố gắng gửi email cảnh báo kèm ảnh màn hình. Artifact lỗi được lưu 3 ngày. Nếu lỗi xảy ra trước khi trình duyệt khởi động hoặc SMTP bị lỗi, cảnh báo có thể thiếu ảnh hoặc không gửi được. Bật thông báo lỗi GitHub Actions để theo dõi. File Excel cũ trên máy có thể vẫn còn nếu lần chạy mới thất bại.

### Điều chỉnh giao diện KiotViet khi cần

Nếu giao diện khác với bộ chọn mặc định, cấu hình bộ chọn Playwright trong `.env` hoặc **Settings → Secrets and variables → Actions → Variables** trên GitHub.

| Biến | Thành phần giao diện |
|---|---|
| KV_USER, KV_PASSWORD, KV_LOGIN | Ô đăng nhập và nút đăng nhập |
| KV_STAFF, KV_ATTENDANCE | Menu Nhân viên và Bảng chấm công |
| KV_BRANCH, KV_OPTIONS | Nút chọn chi nhánh và danh sách từng chi nhánh |
| KV_MONTH, KV_APPLY | Ô chọn tháng và nút áp dụng (nếu có) |
| KV_MORE, KV_EXPORT, KV_CONFIRM | Menu thao tác, nút xuất file và nút xác nhận (nếu có) |

Các biến này nhận bộ chọn giao diện, ví dụ CSS selector. Nếu danh sách chi nhánh tải theo cuộn, menu chỉ hiện khi rê chuột, đổi chi nhánh làm đổi trang hoặc ô tháng chỉ dùng lịch, cần điều chỉnh `kiotviet_bot.py`. Chương trình kiểm tra tên chi nhánh và khoảng ngày trên tiêu đề file xuất trước khi gửi báo cáo.
