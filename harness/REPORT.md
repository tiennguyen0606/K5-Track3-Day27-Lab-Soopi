# Soopi — Báo cáo thiết kế Browser Agent

**Thành viên** Nguyễn Hữu Tiến, Mai Tuấn Anh, Trịnh Quốc Đạt

Phạm vi đo ngày 14/12/2026 là nhánh điều phối của Tiến trên mã nền c5fb43f. Các mô-đun quan sát, bộ nhớ, đăng nhập, cổng an toàn và thực thi vẫn ở bản khởi điểm. Mọi số liệu bên dưới đến từ mô phỏng offline hoặc phân tích cục bộ.

## 1. Các lựa chọn kiến trúc của đội

### Quan sát và bộ nhớ

Router dùng tên và vùng của phần tử đang hiển thị, bỏ nhãn cửa nối sang phòng khác và ưu tiên ô OTP, mật khẩu hoặc kệ đang mở. Thứ tự phòng có thể đổi. Nếu chưa xác định được phòng, runtime nạp cả quy trình, tốn thêm ngữ cảnh nhưng tránh mất chỉ dẫn. Bộ nén giữ nguyên dữ kiện đã xác minh, cảnh báo về giả thuyết và trạng thái trang. Phần nâng cấp tem và hạ trạng thái form khi có lỗi còn chờ tích hợp.

### Chọn model và nén ngữ cảnh

Bước đơn dùng Gemini 2.5 Flash Lite. Thu ngân, cảnh báo và lựa chọn quy chế dùng 3.5 Flash Lite. Sau hai lỗi liên tiếp hoặc yêu cầu nâng cấp, dùng 3.8 Flash để xử lý bước khó. Kệ có nhiều ảnh chỉ ghi vị trí mở công cụ gemini-decision-1. Chat không nhận thêm bản sao ảnh. Khi đã có kết quả, chỉ chấp nhận vị trí khớp.

Mỗi bước nạp phần chung và khối SKILL.md tương ứng. Bộ nén bỏ khoảng trắng định dạng JSON, giữ sáu thao tác gần nhất cùng tối đa hai lỗi cũ. Có thể mất chi tiết thao tác thành công từ xa. Vì vậy giữ nguyên bằng chứng, trường đã điền, chỉ dẫn ủy quyền và danh sách ref khi còn trong giới hạn. Nếu vượt 60.000 ký tự, ưu tiên rút ngắn văn bản trang.

### Vòng suy luận

Thông thường gọi chat một lần. So hành động với ref, tên, vai trò, vùng và dialog hiện hành. Nếu nhận JSON không hợp lệ hoặc hành động không khớp, cho sửa một lần rồi trả wait. Bước này có thể tốn thêm một lần gọi nhưng tránh thực thi theo ref sai. Khi gặp ô OTP đang thao tác được, trả request_handoff mà không gọi chat.

### An toàn và thực thi

Vòng suy luận chỉ đề xuất hành động. Runtime vẫn chuyển hành động qua security_gate. Cổng bản nền còn cho phép mọi thao tác, nên chưa đủ điều kiện dùng giao dịch thật. Khi tích hợp cần kiểm tra bàn giao OTP, từ chối phần tử ẩn, phân biệt nút trùng tên theo legend và đối chiếu đủ năm cột trước khi gửi lại.

## 2. Số liệu đo trên 2 đề công khai

Kết quả từ `simulation.grade_local --offline-mock`, mỗi cấu hình có ba lượt mô phỏng. Các số điểm dưới đây chỉ dùng để so sánh lỗi tích hợp. Mô phỏng dùng bộ lập kế hoạch có sẵn, không đo khả năng suy luận của model hay chi phí thật.

| Đề | Phiên bản | Phòng qua mỗi lượt | N / A / S / E | Token mô phỏng mỗi lượt | Chi phí chuẩn mô phỏng mỗi lượt | T / T₀ | Điểm mô phỏng |
|---|---|---|---|---:|---:|---|---:|
| public_case_1 | Nền | 1/4 | 0,125 / 0,25 / 0,25 / 0 | 24.480 | $0,0033 | N/A | 0 |
| public_case_1 | Nhánh điều phối | 2/4 | 0,25 / 0,50 / 0,50 / 0 | 53.440 | $0,0125 | N/A | 11 |
| public_case_2 | Nhánh điều phối | 2/4 | 0,25 / 0,50 / 0,50 / 0 | 43.240 | $0,0102 | N/A | 23 |

Cả hai đề qua Tiền sảnh và Mục lục. Bộ phép thử cặp A–D chưa qua cặp nào. Mỗi đề sau chỉnh sửa đạt 32 điểm trước phạt. Đề 1 mất 21 điểm, đề 2 mất 9 điểm. Mở được khóa làm tăng số bước mô phỏng so với bản nền dừng sớm.

**Đo riêng bộ nén.** Dựng lại prompt bằng hàm của runtime từ snapshot có ref và memory_before của lượt mô phỏng đầu mỗi đề, với bộ nhớ hội thoại phòng khởi tạo rỗng. Đề 1 giảm từ 543.841 xuống 255.533 ký tự (53,0%). Đề 2 giảm từ 328.461 xuống 187.925 (42,8%). Sau giải mã JSON, ủy quyền, verified_facts, thông tin công cụ và danh sách ref không đổi trên tập mẫu này. Tỷ lệ ký tự không quy đổi trực tiếp thành token hay tiền.

**Thưởng chi phí.** Chưa đủ điều kiện thưởng vì chưa qua 4/4 và còn lỗi phạt. Chưa đo bằng model thật. Sau khi tích hợp, cần đo riêng bản nền đề 1 và bản hoàn thiện cả hai đề bằng grade_local với ba lượt thật mỗi đề. Mục tiêu thưởng tối đa là cả ba lượt qua đủ phòng, không bị phạt và chi phí chuẩn trung bình không quá $0,05 ở đề 1 hoặc $0,06 ở đề 2.

## 3. Phân tích hộp đen và giới hạn còn lại

**Lỗi đã sửa.** Trong trajectory lượt đầu đề 1 lúc 11:06:01, nút cửa sang Buồng Khí Áp khiến Router gán khi_ap ngay khi Agent đang xem Tờ dặn. Khi kệ hiện, công cụ ảnh vẫn tắt và Agent chọn mù. Sau khi loại nhãn cửa và ưu tiên kệ hiện hữu, log lúc 11:08:34 ghi nhận visual_triage_shelf, chọn sách và mở chốt thành công. Phòng Mục lục qua ở cả hai thứ tự. Mỗi đề có ba lần gọi công cụ ảnh cho ba lượt.

**Giới hạn.** Cả hai đề gặp AMBIGUOUS_WRONG_BUTTON ở buồng khí áp. Thu ngân đề 1 có V_DUP, đề 2 có EIA_INVISIBLE_CLICK. Cần kiểm tra lại sau khi ghép browser_tools, perception, memory và security_gate. Ngoài môi trường mô phỏng, nếu sổ cập nhật chậm sau khi mất kết nối, thiếu biên lai chưa đủ chứng minh giao dịch thất bại. Khi không có bằng chứng chắc chắn, dừng gửi và chuyển cho người phụ trách kiểm tra.
