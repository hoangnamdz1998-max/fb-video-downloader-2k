# 🚀 FB Video Downloader 2K - Tải Video Facebook Về Điện Thoại

Ứng dụng web tải video từ Facebook (Reels, Watch, Video bài viết) về trực tiếp thư viện ảnh/tệp của điện thoại (iPhone & Android) với độ phân giải cao nhất lên đến **2K (1440p) / Full HD (1080p)** kèm âm thanh chuẩn rõ nét.

---

## 📱 CÁCH SỬ DỤNG TRÊN ĐIỆN THOẠI (iPhone & Android)

### Bước 1: Khởi động ứng dụng trên máy tính
- Nhấp đúp vào file **`run.bat`** trong thư mục này.
- Cửa sổ terminal sẽ hiện ra kèm **Mã QR** và đường dẫn truy cập (ví dụ: `http://192.168.12.102:8000`).

### Bước 2: Mở ứng dụng trên điện thoại
1. Đảm bảo **điện thoại kết nối cùng mạng WiFi** với máy tính.
2. Dùng Camera điện thoại (hoặc Zalo/QR Scanner) quét **mã QR** trên màn hình máy tính.
3. Hoặc mở Safari (trên iPhone) / Chrome (trên Android) và gõ trực tiếp địa chỉ:  
   `http://192.168.12.102:8000`

> 💡 **Mẹo:** Bạn có thể bấm nút **"Thêm vào Màn hình chính" (Add to Home Screen)** trên Safari/Chrome để tạo biểu tượng ứng dụng riêng trên điện thoại như 1 app tải video thực thụ.

### Bước 3: Tải video Facebook
1. Mở ứng dụng Facebook trên điện thoại, tìm video muốn tải.
2. Bấm nút **Chia sẻ (Share)** -> Chọn **Sao chép liên kết (Copy Link)**.
3. Quay lại ứng dụng tải video, bấm nút **"Dán" (Paste)**.
4. Bấm **"Phân tích & Lấy Video 2K"**.
5. Chọn chất lượng (🌟 **2K Super HD**, **1080p**, hoặc **Tải cao nhất có thể**).
6. Bấm **"TẢI VIDEO VỀ ĐIỆN THOẠI"**.

---

## 💾 HƯỚNG DẪN LƯU VIDEO VÀO CUỘN CAMERA (PHOTOS)

### 🍏 Trên iPhone (iOS Safari):
1. Khi bấm tải, Safari sẽ hiển thị hộp thoại hỏi bạn có muốn tải về không -> bấm **Tải về**.
2. Nhìn góc trên bên trái (hoặc góc dưới thanh địa chỉ), bấm vào biểu tượng **Mũi tên Tải về**.
3. Bấm vào video vừa tải để mở xem -> Bấm nút **Chia sẻ** (biểu tượng hình vuông có mũi tên chỉ lên ở góc dưới).
4. Chọn **"Lưu video" (Save Video)**. Video sẽ lập tức xuất hiện trong ứng dụng **Ảnh (Photos)**!

### 🤖 Trên Android (Google Chrome):
1. Bấm **Tải về**, Chrome sẽ tự động lưu file `.mp4` vào máy.
2. Video sẽ tự động xuất hiện ngay trong thư viện ảnh **Bộ sưu tập (Gallery)** hoặc mục **Tệp đã tải xuống**.

---

## ⚙️ CÔNG NGHỆ BÊN DƯỚI
- **FastAPI (Python)**: Xử lý các yêu cầu API siêu tốc.
- **yt-dlp**: Trích xuất luồng video Facebook chất lượng gốc cao nhất (hỗ trợ DASH manifest 2K/1440p và 1080p).
- **FFmpeg**: Tự động ghép luồng video 2K và âm thanh gốc chuẩn AAC chất lượng 192kbps để tương thích 100% với trình phát trên iPhone và Android.
- **Tailwind CSS & Mobile-First Web App**: Giao diện tối ưu cảm ứng, hiển thị đẹp trên mọi màn hình điện thoại.
