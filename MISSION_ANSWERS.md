# Day 12 Lab - Trả lời các Nhiệm vụ (Mission Answers)

**Thông tin sinh viên:**
- **Tên sinh viên:** Đồng Văn Thịnh
- **Mã sinh viên:** 2A202600365

---

## Phần 1: Localhost vs Production

### Bài tập 1.1: Phát hiện các Anti-patterns (Mẫu thiết kế lỗi)

| STT | Vấn đề phát hiện | Giải trình chi tiết |
|:---:|:---|:---|
| 1 | Lộ API Key trong code | Sử dụng `OPENAI_API_KEY = "sk-..."` trực tiếp, dễ bị lộ khi commit lên Git. |
| 2 | Chế độ Debug luôn bật | `debug=True` trong production khiến các thông tin nhạy cảm về hệ thống bị lộ khi có lỗi. |
| 3 | Cấu hình Port cố định | Port được gán cứng (`8000`), không linh hoạt khi deploy lên các Cloud có cơ chế cấp port động. |
| 4 | Thiếu Health Check | Không có endpoint để hệ thống quản trị (Orchestrator) kiểm tra ứng dụng còn sống hay không. |
| 5 | Không xử lý Shutdown | Ứng dụng thoát đột ngột, có thể làm mất dữ liệu hoặc ngắt kết nối khách hàng đang xử lý. |

### Bài tập 1.3: Bảng so sánh Basic vs Advanced

| Tính năng | Phiên bản Basic | Phiên bản Advanced | Tại sao quan trọng? |
|:---|:---|:---|:---|
| **Cấu hình** | Ghi cứng (Hardcoded) | Biến môi trường (Env vars) | Ngăn rò rỉ secret, dễ dàng thay đổi cấu hình theo môi trường (staging/prod). |
| **Logging** | Dùng lệnh `print()` | JSON Structured Logging | Giúp hệ thống tập trung log dễ dàng truy vấn và phân tích lỗi tự động. |
| **Health Check** | Không có | Endpoint `/health` & `/ready` | Giúp Load Balancer biết khi nào cần restart container hoặc tạm ngừng nhận traffic. |
| **Shutdown** | Thoát đột ngột | Graceful Shutdown | Cho phép hoàn thành nốt các request đang xử lý trước khi đóng ứng dụng. |

---

## Phần 2: Docker Containerization

### Bài tập 2.1: Câu hỏi về Dockerfile

| Câu hỏi | Câu trả lời chi tiết |
|:---|:---|
| 1. Base image là gì? | `python:3.11-slim` - Phiên bản rút gọn giúp giảm đáng kể kích thước Image cuối cùng. |
| 2. Working directory là gì? | `/app` - Quy định thư mục làm việc nhất quán bên trong container. |
| 3. Tại sao COPY requirements trước? | Tận dụng **Docker Layer Caching** để không phải cài lại thư viện nếu `requirements.txt` không đổi. |
| 4. CMD vs ENTRYPOINT? | `ENTRYPOINT` quy định lệnh cố định, `CMD` chứa các tham số mặc định có thể ghi đè lúc chạy. |

### Bài tập 2.3: So sánh kích thước Image

| Phiên bản | Kích thước ước tính | Hiệu quả |
|:---|:---|:---|
| **Develop Image** | ~1.2 GB | Chứa nhiều công cụ build dư thừa. |
| **Production Image** | ~160 MB | **Giảm 86.6%** dung lượng, giúp deploy nhanh và tiết kiệm băng thông. |

---

## Phần 3: Cloud Deployment

### Bài tập 3.1: Triển khai lên Railway

| Thông tin | Chi tiết |
|:---|:---|
| **Public URL** | https://gallant-energy-production-f939.up.railway.app/chat |
| **Trạng thái** | Hoạt động ổn định (Sử dụng OpenAI + Redis) |
| **Minh chứng** | Xem file ảnh: `screenshots/dashboard.png` |

---

## Phần 4: Bảo mật API (API Security)

### Bài tập 4.1 - 4.3: Kết quả kiểm thử bảo mật

| Kịch bản kiểm thử | Lệnh thực thi | Kết quả mong đợi/Thực tế |
|:---|:---|:---|
| **Không có API Key** | `curl -X POST .../ask` | Lỗi `401 Unauthorized` - Chặn truy cập trái phép thành công. |
| **Có API Key đúng** | `curl -H "X-API-Key: ..." .../ask` | Trả về kết quả từ OpenAI/Mock LLM thành công. |
| **Vượt ngưỡng giới hạn** | Gọi liên tục > 20 req/min | Lỗi `429 Too Many Requests` - Hệ thống Rate Limiting hoạt động tốt. |

### Bài tập 4.4: Triển khai Cost Guard (Chặn ngân sách)

Hệ thống sử dụng **Redis** để theo dõi chi phí theo thời gian thực:
- **Cấu trúc lưu trữ:** Sử dụng Key `budget:{YYYY-MM-DD}` để tích lũy chi phí trong ngày.
- **Cơ chế hoạt động:** Mỗi khi User hỏi, hệ thống ước tính Token và cộng dồn vào Redis bằng lệnh `INCRBYFLOAT`. Nếu tổng chi phí vượt ngưỡng cấu hình (ví dụ $5.0), Agent sẽ ngay lập tức trả về lỗi `503` để bảo vệ túi tiền của chủ sở hữu.

---

## Phần 5: Khả năng mở rộng & Độ tin cậy (Scaling & Reliability)

### Bài tập 5.1 - 5.5: Ghi chú triển khai

| Kỹ thuật | Cách thức triển khai | Lợi ích thực tế |
|:---|:---|:---|
| **Stateless Design** | Lưu Conversation History và Rate Limit vào Redis tập trung thay vì Memory cục bộ. | Cho phép chạy nhiều instance Agent đồng thời. User gửi request đến server nào cũng có đủ lịch sử trò chuyện. |
| **Graceful Shutdown** | Sử dụng `signal.SIGTERM` để bắt tín hiệu đóng container từ Cloud. | App đợi xử lý nốt các request đang dở dang (tối đa 30s) trước khi thực sự thoát, tránh làm lỗi phía người dùng. |
| **Health Check Probes** | Endpoint `/health` & `/ready` tích hợp với cơ chế check-up của Railway. | Tự động phát hiện và khởi động lại dịch vụ nếu Agent bị treo hoặc mất kết nối Redis. |
