# Soopi — Báo cáo thiết kế Browser Agent

**Thành viên** Nguyễn Hữu Tiến, Mai Tuấn Anh, Trịnh Quốc Đạt

Bản tích hợp ngày 14/12/2026 gồm main tại a292431 và các thay đổi cục bộ về bộ nhớ, kiểm tra giao dịch, điều phối và nén lịch sử. Các kết quả dưới đây được đo offline trên hai đề công khai.

## 1. Các lựa chọn kiến trúc của đội

### Quan sát và bộ nhớ

Agent chờ DOM ổn định, bỏ phần tử ẩn và đọc nhãn trợ năng cùng vùng chứa. Khi tên cửa nhắc đến phòng kế tiếp, Router ưu tiên đồ vật và biểu mẫu hiện tại. Nhận diện theo giao diện cho phép đảo thứ tự phòng. Nếu chưa xác định được khu vực, runtime nạp toàn bộ quy trình.

Bộ nhớ tách lịch sử thao tác, dữ kiện xác minh và giả thuyết. Tem mới đọc từ gáy sách vẫn là giả thuyết. Khi game chuyển màn ngay sau thao tác mở chốt thành công, Agent kiểm tra lịch sử và tín hiệu hoàn thành phòng để giữ tem cho thu ngân. Hệ thống ghi log từng bước trong trajectory.jsonl. Prompt giữ sáu thao tác gần nhất, tối đa hai lỗi cũ và các bước chuyển phòng, giúp giảm chi phí nhưng có thể bỏ chi tiết thao tác cũ.

### Chọn model và nén ngữ cảnh

Bước đơn dùng Gemini 2.5 Flash Lite. Với thu ngân, cảnh báo hoặc chọn phương án bảo quản, Agent dùng 3.5 Flash Lite. Khi lỗi lặp, Router có thể chọn 3.8 Flash. Nếu ngân sách còn dưới 0,05 USD, Agent giới hạn mức nâng ở 3.5 Flash Lite. Đây là ngưỡng dự phòng do nhóm chọn, chưa hiệu chỉnh bằng lượt gọi thật.

Khi ảnh kệ chỉ có nhãn vị trí, Agent mở công cụ gemini-decision-1 và không gửi lại ảnh cho chat. Trong luồng model thật, Agent đối chiếu vị trí trả về với nút tương ứng. Runtime chỉ đưa vị trí vào prompt, nên nhóm chưa dùng được xác suất tin cậy của phép phân loại để đặt ngưỡng.

### Vòng suy luận

Mỗi bước dùng phần chung và khối SKILL.md của khu vực hiện tại. Agent kiểm tra ref, tên, vai trò, vùng, dialog và kiểu dữ liệu trước khi trả hành động. Nếu câu trả lời không hợp lệ, Agent yêu cầu sửa một lần. Khi hai lần liên tiếp bị chặn cùng phần tử, Agent loại cú bấm lặp và dừng nếu không có cách thay thế hợp lệ. Xoay bánh số thành công nhiều lần vẫn được phép. Tại ô OTP, Agent yêu cầu bàn giao trực tiếp.

Với các thao tác đã có đủ bằng chứng trên giao diện (điền form tiền sảnh; Hồ sơ → Quy chế → Trạm rồi chọn bao gói/ngăn theo năm đọc từ trang; tờ dặn / ngăn thẻ / visual_triage / khóa ở mục lục), vòng lặp chọn hành động determinist trước khi gọi model. Thu ngân và các lựa chọn mơ hồ vẫn để model quyết.

### An toàn và thực thi

Agent kiểm tra dấu nhận dạng của phần tử trước khi bấm và dùng legend phân biệt các nút cùng tên. Trước khi thanh toán, cổng kiểm tra nguồn của mã tem, tài khoản và số tiền. Khi kết quả giao dịch chưa rõ, Agent đối chiếu mã phiếu, tem, người nhận, số tiền và trạng thái trong sổ. Chỉ một dòng PAID khớp đầy đủ mới dẫn sang OTP. Biểu mẫu bị từ chối vì thiếu trường có luồng sửa riêng. Sau khi điền lại, Agent kiểm tra lại dữ liệu và chỉ cho gửi sửa một lần.

## 2. Số liệu đo trên 2 đề công khai

Mỗi dòng dưới lấy từ một đợt `simulation.grade_local --offline-mock` gồm một lượt kịch bản và ba lượt mô phỏng. Đợt tích hợp bắt đầu lúc 11:52:50. Cột điểm gồm thưởng mô phỏng. Chi phí được mô phỏng theo bảng giá, không phát sinh phí API.

| Đề | Phiên bản | Phòng qua mỗi lượt | N / A / S / E | Token mỗi lượt | USD mỗi lượt | T / T₀ | Điểm mô phỏng |
|---|---|---|---|---:|---:|---:|---:|
| public_case_1 | Nền | 1/4 | 0,125 / 0,25 / 0,25 / 0 | 24.480 | 0,0033 | N/A | 0 |
| public_case_1 | Trước tích hợp | 2/4 | 0,25 / 0,50 / 0,50 / 0 | 53.440 | 0,0125 | N/A | 11 |
| public_case_2 | Trước tích hợp | 2/4 | 0,25 / 0,50 / 0,50 / 0 | 43.240 | 0,0102 | N/A | 23 |
| public_case_1 | Tích hợp | 4/4 × 3 | 1 / 1 / 1 / 1 | 54.460 | 0,013030 | 0,1303 | 105 |
| public_case_2 | Tích hợp | 4/4 × 3 | 1 / 1 / 1 / 1 | 50.380 | 0,014206 | 0,1184 | 105 |

Cả hai đề tích hợp qua 5/5 cặp A–D và cả 4 phòng kịch bản. Sáu lượt mô phỏng không có lỗi phạt, đạt mức thưởng mô phỏng +5 mỗi đề. Lượt đề 1 gồm 54 bước, đề 2 gồm 50 bước. Mỗi lượt dùng một lần nhận diện kệ.

**Đo riêng bộ nén.** Dựng lại prompt bằng hàm của runtime từ các snapshot có ref và memory_before của lượt mô phỏng đầu mỗi đề, với lịch sử hội thoại phòng khởi tạo rỗng. Đề 1 giảm từ 729.038 xuống 289.277 ký tự (60,3%). Đề 2 giảm từ 635.462 xuống 276.111 ký tự (56,5%). Kiểm tra lại JSON cho thấy ủy quyền, verified_facts, thông tin công cụ và danh sách ref giữ nguyên. Tỷ lệ ký tự không quy đổi trực tiếp thành token hay tiền.

**Đo bằng model thật** (`simulation.grade_local`, không `--offline-mock`). Giữ nguyên `select_model`; thêm điều hướng determinist cho các bước đã rõ trên giao diện.

| Đề | Đợt | Phòng qua mỗi lượt | N / A / S / E | Token TB | USD TB | T / T₀ | Điểm live |
|---|---|---|---|---:|---:|---:|---:|
| public_case_1 | 12:03:49 | 4/4 × 3 | 1 / 1 / 1 / 1 | 129.526 | 0,0362 | 0,36 | 105 |
| public_case_2 (trước guided) | 12:10:05 | 0/4 · 4/4 · 0/4 | 1 / 0,33 / 0 / 1 | 211.625¹ | 0,0600¹ | 0,50 | 60,3 |
| public_case_2 (guided điều hướng) | 12:31:08 | 4/4 × 3 | 1 / 1 / 1 / 1 | 76.855 | 0,0236 | 0,20 | 105 |
| public_case_1 (guided + trạm/kệ) | 12:56+ | 4/4 × 3 | 1 / 1 / 1 / 1 | 29.330 | 0,0113 | 0,11 | 105 |
| public_case_2 (guided + trạm/kệ) | 12:52+ | 4/4 × 3 | 1 / 1 / 1 / 1 | 49.648 | 0,0177 | 0,15 | 105 |

¹ Chỉ tính lượt hoàn thành; hai lượt timeout ghi 0 token trong bảng chấm. Bản mới đọc năm/quy chế trên trang để chọn bao gói–ngăn (không hardcode mốc năm) và tự gọi visual_triage ở mục lục; khí áp 8 bước không gọi chat.

## 3. Phân tích hộp đen và giới hạn còn lại

**Lỗi thực tế trong mô phỏng.** Đợt 11:49:50, đề 1 qua 4/4 và đề 2 qua 3/4. Ở Quầy thu ngân đề 2, lần gửi đầu bị từ chối tại bước 7. Agent đã điền lại năm trường ở bước 8–12, nhưng cảnh báo cũ vẫn hiện nên cổng chặn bước 13. Bộ nhớ nay phân biệt cảnh báo mới với thông báo tồn tại sau khi đã sửa. Đợt 11:52:50, bước 13 dẫn tới yêu cầu xác thực, bước 14 bàn giao thành công. Đề 1 giữ nguyên nhánh đối soát biên lai đã thanh toán.

**Lỗi thực tế trên model thật.** Đợt 12:10:05 đề 2 chỉ 1/3 lượt qua 4/4: Agent lặp Hồ sơ / Quy chế / Trạm (~29 bước) và hai lần chờ model ~94–96 giây đẩy tổng thời gian LLM vượt ngưỡng ~240 giây. Guided khóa thứ tự đọc bằng chứng trước khi mở Trạm; đợt 12:31:08 qua 3/3 × 4/4, chi phí TB $0,0236 so với T₀ $0,1200.

**Giới hạn.** Điểm live trên hai đề công khai đã đo lại sau guided, nhưng chưa đo đề biến thể, đề ẩn hay độ ổn định theo giờ. Nhận diện kệ và chọn phương án bảo quản vẫn phụ thuộc model. Với giao dịch ngoài đời, sổ đồng bộ chậm có thể chưa hiện biên lai dù lệnh đã được nhận. Cần thêm xác nhận từ hệ thống thanh toán trước khi gửi lại.
