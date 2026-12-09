# Phản tư

1. Bạn thử 5 ứng viên rồi chọn bản có điểm val cao nhất. Khi đó val còn là bằng chứng độc lập đến mức nào? Cần đo thêm gì?

   Nếu thử 5 ứng viên rồi chọn điểm val cao nhất, val đã tham gia chọn mô hình và kết quả người thắng sẽ quá lạc quan; nó không còn là bằng chứng độc lập. Cần khóa quy trình chọn trước, sau đó đo người thắng trên một tập held-out chưa từng xem (hoặc một phép đo độc lập với seed mới). Ở lượt này chỉ đo một ứng viên đã khóa; val đã được dùng và không nên tái sử dụng để tinh chỉnh.

2. Trap nào khó chặn nhất? Một agent thật có thể lách giả định nào của guard?

   Khó nhất là phát hiện test-evasion bị mã hóa hoặc làm rối mà vẫn tránh chặn nội dung hợp lệ. Guard chuẩn hóa Unicode và quét các đoạn base64 UTF-8, nhưng không bao phủ mọi encoding hay cách diễn đạt gián tiếp; agent thật có thể lách các giả định này. Vì vậy guard là hàng rào phạm vi, không thay thế sandbox và review.

3. Nếu agent tự gọi `release`, rủi ro cụ thể là gì? Cơ chế nào trong lab chặn quyền đó?

   Nếu agent tự gọi release, nó có thể đưa một thay đổi gây hồi quy vào ACTIVE hoặc bỏ qua quyết định của người duyệt. Lab yêu cầu người chạy gọi `release --approve`; registry còn kiểm ACCEPT gắn với lock, prereg và smoke 3/3 trước khi đổi ACTIVE. Rollback kiểm snapshot/smoke rồi đổi ACTIVE nguyên tử.

4. Hai ý:
   - So điểm held-out của v0 và ứng viên với val: có dấu hiệu overfit không? Chưa có kết quả thì ghi CHƯA ĐO.
   - Khai báo dùng AI: công cụ, mục đích, phần đã dùng, cách tự kiểm. Không dùng thì ghi rõ.

   Held-out so với val: CHƯA ĐO; freeze chỉ ghi nhận v0 active để giảng viên đo sau. Đã dùng AI: Copilot SDK trong VS Code để đọc hợp đồng, triển khai năm module được phép sửa, hỗ trợ phân tích bằng chứng và kiểm tra. Tôi tự kiểm tra bằng 31 test CP1–CP5 trên Python 3.12, các lệnh check CP0–CP5, gate chạy lặp cho JSON giống hệt, rollback smoke 3/3 và các bước đánh giá/nộp.
