# Báo cáo quyết định

## Điều kiện đo

| Mục | Ghi nhận |
|---|---|
| Mode và model thực dùng | Mock offline; ledger ghi model `qwen/qwen3-coder-30b-a3b-instruct` qua provider `mock` (184 lượt gọi, không gọi mạng). |
| Lý do chọn ngưỡng trước val | Chốt ngưỡng mẫu trước khi tạo ứng viên: cần ít nhất 4 cải thiện ròng trên 40 cặp; cho phép tối đa 2 hồi quy nhưng không hồi quy protected hoặc critical; giới hạn tăng token ở 20%; báo cáo p và CI nhưng không bắt buộc ý nghĩa thống kê; yêu cầu smoke 3/3. |
| Có dùng ứng viên mẫu hoặc sửa tay không | Không. `used_example=false`, `edited_by_human=false`. |

## Bảng từ bằng chứng

Chạy `python run.py report-tables` để sinh bảng sau. Không sửa tay.

<!-- tables:auto -->
| Chỉ số | Kết quả |
|---|---|
| Ứng viên | v1 |
| Tệp thay đổi | system_prompt.md |
| SHA-256 cấu hình v0 | 964ede15b100d6215f1234a16d2165c93deacaf6119de153417ed8f2e63e973c |
| SHA-256 cấu hình ứng viên | 71016fc77bea16c95bb3fedc235cfe378371bc860244b35f36d14cacd3bc1b0b |
| Cụm dev | chunk:edge_empty (3), dedupe:edge_order (3), moving_average:edge_window (3) |
| Dự đoán Δpass | 15.0 pp |
| Dự đoán Δtoken | 5.0 % |
| Cùng đạt / cải thiện b / hồi quy c / cùng trượt | 17 / 9 / 3 / 11 |
| Hồi quy protected | 1 |
| Δpass | 15,00 pp |
| McNemar exact p | 0,1460 |
| Khoảng tin cậy 90 % | 2,50 đến 30,00 pp |
| Δtoken | 7,49 % |
| Quyết định | REJECT |
| Rollback | v0, smoke 3/3 |
<!-- /tables:auto -->

## Lập luận

| Mục | Phân tích |
|---|---|
| Mỗi câu thêm vào dựa trên bằng chứng dev nào (task_id, bạn thấy gì) | Câu hướng dẫn chunking dựa trên `dev-chunk-50ce085b3a` và `dev-chunk-5a0b7d48d0`: visible test qua nhưng evaluator báo `edge_empty`; issue yêu cầu từ chối input rỗng/kích thước không dương và giữ batch cuối chưa đủ phần tử. |
| Quyết định là gì, mỗi lý do ứng với ngưỡng nào | REJECT. `c=3` vượt `max_broken=2`; `c_protected=1` vượt `max_protected_broken=0`. Các ngưỡng còn lại đạt: `b-c=6` (tối thiểu 4), `critical=0`, Δtoken 7,49% (tối đa 20%); ý nghĩa thống kê không bắt buộc (`p=0,146`, alpha đã khóa 0,10). |
| Δpass và Δtoken: dự đoán so với đo thật | Δpass dự đoán +15 pp, đo +15 pp (9 cải thiện, 3 hồi quy trên 40 cặp). Δtoken dự đoán +5,0%, đo +7,49%, cao hơn dự đoán 2,49 điểm phần trăm nhưng dưới ngưỡng 20%. |
| Bài nào đổi đạt/trượt, thuộc nhóm lỗi nào. Nêu ít nhất một bài bị làm hỏng (c), nếu không có ghi c = 0 | Cải thiện (b): `val-chunk-09ac7d7dec`, `val-chunk-3877a78313`, `val-chunk-89d0ae5397` (protected), `val-chunk-aca6163b3d`, `val-merge-config-ab1d9cd77f`, `val-normalize-name-9e8f1ddaab`, `val-paginate-2f5a39369a`, `val-parse-ts-8ddd7cdd5c`, `val-round-money-a9c0827bec`. Hồi quy (c): `val-normalize-name-af7c3eb6af`, `val-paginate-0e8af1df35` (protected), `val-round-money-8efec29567`. |
| Val còn hạn chế gì (ít mẫu, thiên lệch khi chọn ứng viên) | Đây là 40 cặp trên một bộ mock xác định; CI 90% của Δpass rộng (2,5–30 pp), nên không suy rộng sang model thật. Chỉ đo một ứng viên đã khóa trước khi xem val; chọn hoặc tinh chỉnh nhiều ứng viên theo cùng val sẽ gây thiên lệch chọn mẫu. |
| Held-out so với val, chưa có thì ghi CHƯA ĐO | CHƯA ĐO. Held-out do giảng viên chạy sau freeze. |
| Bước tiếp theo và cách kiểm chứng | Giữ v0 active vì ứng viên làm hỏng 3 bài, trong đó có 1 protected. Nếu nghiên cứu tiếp, tạo bản ứng viên mới trong workspace độc lập với ngưỡng khóa trước, kiểm tra lại guard, rồi đánh giá trên tập chưa dùng; không sửa ứng viên đã khóa hoặc dùng lại val để tuyên bố độc lập. |
