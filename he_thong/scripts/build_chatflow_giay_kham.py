"""Build the Dify Chatflow DSL of the work / school / visa check-up bot ("Trợ lý khám sức khỏe đi làm, đi học, visa").

The same flow as the driving-licence bot (build_chatflow_lai_xe.py), with the Catalog's POST /giay_kham
(he_thong/catalog/giay_kham.py) and the customer's document (đi làm, đi học, visa, work permit), age and visa country
in place of the licence class:
  Start -> Parameter Extractor "Hiểu nhu cầu" -> IF/ELSE "Đúng chủ đề?" (topic "Khác" -> fixed refusal)
  -> Code "Gộp nhu cầu" (bot_giay_kham/gop_nhu_cau.py) -> Tool "Tra cứu nơi khám" (Catalog POST /giay_kham)
  -> Code "Tách kết quả" -> LLM "Trả lời" (bot_giay_kham/prompt_tra_loi.txt) -> Answer (+ choice panel) -> save

Usage: python3 build_chatflow_giay_kham.py               -> he_thong/bot_giay_kham/chatflow_giay_kham.yml (Dify local)
       DIFY_NOI=dev|prod python3 build_chatflow_giay_kham.py -> chatflow_giay_kham.<NOI>.yml (Dify Cloud)
The Catalog custom tool of each environment (its id and name) is read from he_thong/bot_giay_kham/.env.<NOI>, else
from he_thong/bot_lai_xe/.env.<NOI> (both bots call the same Catalog); the tool's schema must have the giay_kham
operation (he_thong/catalog/openapi_cloud.json).
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_chatflow import MODEL, PROVIDER, TOOL_PROVIDER, TOOL_PROVIDER_ID, edge, memory, model, node  # noqa: E402
from build_chatflow_lai_xe import CATALOG_PUBLIC, NOI, TACH_CODE, code  # noqa: E402

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "catalog"))
from giay_kham_chon import FORM  # noqa: E402

HE_THONG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
BOT = os.path.join(HE_THONG, "bot_giay_kham")


def read(name):
    with open(os.path.join(BOT, name), encoding="utf-8") as f:
        return f.read().strip()


TU_CHOI = ("Xin lỗi, mình chỉ hỗ trợ tư vấn **khám sức khỏe lấy giấy đi làm, đi học và xin visa**: nơi khám, giá, "
           "giấy tờ cần mang và quy định. Bạn cần tìm nơi khám ở khu vực nào?")

CLASSIFIER_INSTRUCTION = (
    "- chu_de: xét câu hỏi mới nhất của khách theo ngữ cảnh các lượt trước. Chọn \"Khám sức khỏe đi làm, đi học, visa\" "
    "khi câu hỏi liên quan tới khám sức khỏe để lấy giấy khám đi làm, xin việc, đi học, nhập học, xin visa, du học, xuất "
    "khẩu lao động, work permit (người nước ngoài làm việc tại Việt Nam): nơi khám, giá, giấy tờ, ảnh, mẫu giấy, xét "
    "nghiệm, thời hạn giấy, Thông tư 32 / 25; cả lời chào, lời cảm ơn, xin tư vấn / số điện thoại, câu trả lời ngắn cho "
    "điều trợ lý vừa hỏi (\"Hà Nội\", \"đi làm\", \"visa Úc\", \"dưới 500k\", tên một bệnh viện), tin nhắn từ bảng lựa "
    "chọn (các dòng \"Khu vực: ...\", \"Giới tính: ...\", \"Khoảng giá: ...\"), và câu nói chuyện tiếp (\"ok\", \"đặt "
    "luôn\"). Câu hỏi chung về gói khám, nơi khám, giá mà không nói rõ mục đích khác MẶC ĐỊNH là chủ đề này. "
    "Chỉ chọn \"Khác\" khi khách NÊU RÕ việc khác: khám sức khỏe lái xe / bằng lái, khám tổng quát / định kỳ không vì "
    "giấy tờ, khám doanh nghiệp (cả công ty / đoàn), khám một bệnh hay chuyên khoa, hay chủ đề không liên quan sức khỏe.\n")

EXTRACTOR_INSTRUCTION = (
    "Trích xuất nhu cầu khám sức khỏe đi làm, đi học, visa từ câu hỏi mới nhất của khách; đọc các lượt trước để hiểu câu "
    "trả lời ngắn.\n"
    "Tin nhắn từ bảng lựa chọn có dạng các dòng \"Khu vực: ...\", \"Nơi ở: ...\", \"Giới tính: ...\", \"Nhu cầu: ...\", "
    "\"Khoảng giá: ...\", \"Giá: ...\" (dòng thiếu là khách không chọn; bảng cũ có thể có \"Loại giấy: ...\"): Khu vực -> "
    "tinh (\"TP.HCM\" -> \"Thành phố Hồ Chí Minh\"); Nơi ở -> khu_vuc (hoặc tinh nếu là tên tỉnh); Giới tính -> gioi_tinh; "
    "Loại giấy -> loai_giay; Nhu cầu (nếu có) đọc như câu khách viết; Giá (nếu có) thay cho Khoảng giá; tim_noi_kham true.\n"
    "NHU CẦU ĐÃ BIẾT (hệ thống tự giữ): {{#conversation.nhu_cau#}}\n"
    "Chỉ điền trường mà câu mới nhất nêu mới hoặc đổi; điều đã biết mà khách không nhắc lại thì để trống / 0.\n"
    + CLASSIFIER_INSTRUCTION +
    "- tinh: \"Hà Nội\", \"Thành phố Hồ Chí Minh\" (TP.HCM, Sài Gòn, HCM), hoặc tên tỉnh/thành khác khách nêu (\"Đà Nẵng\", "
    "\"Cần Thơ\"); \"Tỉnh khác\" khi khách chọn Tỉnh khác mà không nêu tên. Khách chỉ nêu quận / phường quen thuộc của Hà "
    "Nội hay TP.HCM thì điền tỉnh/thành tương ứng.\n"
    "- khu_vuc: phường / quận khách nêu, chép đúng tên (\"Q1\" -> \"Quận 1\").\n"
    "- loai_giay: \"Đi làm\" (đi làm, xin việc, hồ sơ xin việc, tuyển dụng, khám định kỳ cá nhân để nộp công ty), \"Đi học\" "
    "(đi học, nhập học, thi đại học, học sinh, sinh viên trong nước), \"Visa\" (xin visa, định cư, du học nước ngoài, "
    "xuất khẩu lao động, đi Nhật / Hàn / Úc...), \"Work permit\" (người nước ngoài xin giấy phép lao động ở Việt Nam).\n"
    "- gioi_tinh: \"Nam\" hoặc \"Nữ\": giới tính người đi khám khi khách nêu (\"mình là nữ\", \"cho chồng mình\" -> Nam, "
    "\"giá cho nữ\" -> Nữ); để trống nếu không nói.\n"
    "- do_tuoi: tuổi của người đi khám khi khách nêu (\"con mình 10 tuổi\" -> 10, \"học lớp 1\" -> 6), 0 nếu không nói.\n"
    "- nuoc: nước xin visa / du học / đi làm, chép tên tiếng Việt (\"Mỹ\", \"Úc\", \"Canada\", \"Hàn Quốc\", \"Nhật\").\n"
    "- gia_toi_thieu, gia_toi_da (đồng): \"Dưới 1 triệu\" -> 0 và 1000000; \"Dưới 500.000đ\", \"dưới 500k\" -> 0 và "
    "500000; \"500.000đ – 1 triệu\" -> "
    "500000 và 1000000; \"Trên 1 triệu\" -> 1000000 và 0; \"khoảng 500k\" -> 400000 và 600000; \"rẻ\" (không nêu số) -> "
    "0 và 500000.\n"
    "- bo_gia: true khi khách nói giá nào cũng được. bo_khu_vuc: true khi khách muốn tìm ở khu vực khác / chỗ nào cũng được.\n"
    "- co_so: tên bệnh viện / phòng khám khách hỏi, chép nguyên văn; \"\" nếu không.\n"
    "- tim_noi_kham: true khi khách hỏi khám ở đâu, giá, gợi ý nơi khám, hỏi một cơ sở, trả lời khu vực / giới tính / loại giấy / "
    "khoảng giá, hoặc muốn đặt lịch; false khi chỉ hỏi quy định, giấy tờ, thời hạn, xét nghiệm.\n"
    "- noi_khac: true khi khách hỏi còn nơi khác, bên khác ngoài các nơi trợ lý vừa nêu.\n"
    "- muon_dat_lich: true khi khách muốn đặt lịch, đăng ký khám ngay (\"đặt lịch\", \"đặt luôn\", \"đặt gói đầu tiên\"); "
    "khách nêu hay chỉ tới một nơi trợ lý vừa nêu thì điền thêm co_so là tên nơi khám đó. false khi chỉ hỏi về việc đặt lịch.\n"
    "- hoi_thoi_gian: true khi khách hỏi khám mất bao lâu, bao lâu có giấy / kết quả, lấy giấy trong ngày không; false khi "
    "hỏi giờ mở cửa hay giấy khám có giá trị bao lâu. Chỉ hỏi mất bao lâu thì tim_noi_kham là false.\n"
    "- hoi_danh_muc: true khi khách hỏi gói khám gồm những gì, khám những mục nào, có xét nghiệm gì ở một nơi; chỉ hỏi như "
    "vậy thì tim_noi_kham là false. Khách chỉ tới một nơi trợ lý vừa nêu thì điền co_so.\n"
    "- cau_hoi: viết lại câu mới nhất thành câu hỏi đầy đủ, tự hiểu được (thay \"nơi đó\", \"gói này\" bằng tên trong "
    "hội thoại).")

CHU_DE = "Khám sức khỏe đi làm, đi học, visa"
PARAMS = [
    ("chu_de", "select", "Chủ đề câu hỏi mới nhất", [CHU_DE, "Khác"]),
    ("tinh", "string", "Tỉnh/thành khách muốn khám", None),
    ("khu_vuc", "string", "Phường / quận khách muốn khám", None),
    ("loai_giay", "select", "Loại giấy khám khách cần", ["Đi làm", "Đi học", "Visa", "Work permit"]),
    ("gioi_tinh", "select", "Giới tính người đi khám", ["Nam", "Nữ"]),
    ("do_tuoi", "number", "Tuổi người đi khám, 0 nếu không nói", None),
    ("nuoc", "string", "Nước xin visa / du học / đi làm", None),
    ("gia_toi_thieu", "number", "Giá thấp nhất khách muốn (đồng), 0 nếu không nói", None),
    ("gia_toi_da", "number", "Giá cao nhất khách muốn (đồng), 0 nếu không nói", None),
    ("bo_gia", "boolean", "Khách bỏ điều kiện giá", None),
    ("bo_khu_vuc", "boolean", "Khách bỏ khu vực đã nêu", None),
    ("co_so", "string", "Tên bệnh viện / phòng khám khách hỏi", None),
    ("tim_noi_kham", "boolean", "Khách muốn biết nơi khám / giá / gợi ý cơ sở", None),
    ("noi_khac", "boolean", "Khách hỏi còn nơi khác ngoài các nơi trợ lý đã nêu", None),
    ("muon_dat_lich", "boolean", "Khách muốn đặt lịch khám ngay", None),
    ("hoi_thoi_gian", "boolean", "Khách hỏi khám mất bao lâu / bao lâu có giấy", None),
    ("hoi_danh_muc", "boolean", "Khách hỏi gói khám gồm những mục gì", None),
    ("cau_hoi", "string", "Câu hỏi mới nhất viết lại cho đủ ý", None),
]


def tool_provider():
    if not NOI:
        return TOOL_PROVIDER_ID, TOOL_PROVIDER
    for bot in ("bot_giay_kham", "bot_lai_xe"):
        path = os.path.join(HE_THONG, bot, f".env.{NOI}")
        if os.path.exists(path):
            env = open(path, encoding="utf-8").read()
            m = re.search(r"^DIFY_TOOL_PROVIDER_ID=(\S+)", env, re.M)
            if m:
                n = re.search(r"^DIFY_TOOL_PROVIDER_NAME=(\S+)", env, re.M)
                return m.group(1), n.group(1) if n else TOOL_PROVIDER
    sys.exit(f"Chưa có DIFY_TOOL_PROVIDER_ID trong he_thong/bot_giay_kham/.env.{NOI} hay he_thong/bot_lai_xe/.env.{NOI}")


def main():
    provider_id, provider_name = tool_provider()
    nodes = [
        node("start", 30, {"type": "start", "title": "Bắt đầu", "desc": "", "variables": []}),
        node("phan_loai", 630, {
            "type": "if-else", "title": "Đúng chủ đề?", "desc": "Câu hỏi khác thì từ chối",
            "cases": [{"case_id": "khac", "id": "khac", "logical_operator": "and", "conditions": [
                {"id": "chu_de_khac", "varType": "string", "variable_selector": ["hieu", "chu_de"],
                 "comparison_operator": "is", "value": "Khác"}]}]}),
        {**node("tu_choi", 930, {"type": "answer", "title": "Từ chối", "desc": "", "answer": TU_CHOI, "variables": []}),
         "position": {"x": 930, "y": 520}, "positionAbsolute": {"x": 930, "y": 520}},
        node("hieu", 330, {
            "type": "parameter-extractor", "title": "Hiểu nhu cầu", "desc": "Tỉnh, khu vực, giới tính, loại giấy, tuổi, nước, giá",
            "query": ["sys", "query"], "model": model(0, 2000, effort="low"), "memory": memory(window=6),
            "reasoning_mode": "function_call", "instruction": EXTRACTOR_INSTRUCTION, "vision": {"enabled": False},
            "parameters": [{"name": n, "type": t, "description": d, "required": False, **({"options": o} if o else {})}
                           for n, t, d, o in PARAMS]}),
        code("gop", 930, "Gộp nhu cầu", read("gop_nhu_cau.py") + "\n",
             [("truoc", ["conversation", "nhu_cau"]), ("query", ["sys", "query"]), ("da_neu", ["conversation", "da_neu"])]
             + [(n, ["hieu", n]) for n, *_ in PARAMS if n != "chu_de"],
             [("nhu_cau", "string"), ("yeu_cau", "string")]),
        node("tra_cuu", 1230, {
            "type": "tool", "title": "Tra cứu nơi khám", "desc": "Catalog POST /giay_kham: nơi khám, quy định, lưu ý",
            "provider_id": provider_id, "provider_type": "api", "provider_name": provider_name,
            "tool_name": "giay_kham", "tool_label": "giay_kham", "tool_configurations": {},
            "tool_parameters": {"yeu_cau": {"type": "mixed", "value": "{{#gop.yeu_cau#}}"}}}),
        code("chon", 1530, "Tách kết quả", TACH_CODE,
             [("text", ["tra_cuu", "text"]), ("da_neu_truoc", ["conversation", "da_neu"])],
             [("noi_kham", "string"), ("quy_dinh", "string"), ("da_neu", "string"), ("form", "string")]),
        node("tra_loi", 1830, {
            "type": "llm", "title": "Trả lời", "desc": "", "model": model(0.1, 8000, effort="low"),
            "memory": memory(window=8),
            "prompt_template": [{"role": "system", "text": read("prompt_tra_loi.txt").replace("{CATALOG}", CATALOG_PUBLIC)
                                 + "\n\n## NHU CẦU\n{{#gop.nhu_cau#}}\n\n## NƠI KHÁM\n{{#chon.noi_kham#}}"
                                 + "\n\n## QUY ĐỊNH VÀ LƯU Ý\n{{#chon.quy_dinh#}}"}],
            "context": {"enabled": False, "variable_selector": []}, "variables": [], "vision": {"enabled": False}}),
        node("answer", 2130, {"type": "answer", "title": "Trả lời khách", "desc": "", "answer": "{{#tra_loi.text#}}{{#chon.form#}}",
                              "variables": []}),
        node("luu", 2430, {"type": "assigner", "version": "2", "title": "Lưu nhu cầu", "desc": "",
                           "items": [{"variable_selector": ["conversation", "nhu_cau"], "input_type": "variable",
                                      "operation": "over-write", "write_mode": "over-write", "value": ["gop", "nhu_cau"]},
                                     {"variable_selector": ["conversation", "da_neu"], "input_type": "variable",
                                      "operation": "over-write", "write_mode": "over-write", "value": ["chon", "da_neu"]}]}),
    ]
    edges = [edge("start", "hieu", "start", "parameter-extractor"),
             edge("hieu", "phan_loai", "parameter-extractor", "if-else"),
             {**edge("phan_loai", "tu_choi", "if-else", "answer"), "sourceHandle": "khac", "id": "phan_loai-khac-tu_choi"},
             {**edge("phan_loai", "gop", "if-else", "code"), "sourceHandle": "false", "id": "phan_loai-false-gop"},
             edge("gop", "tra_cuu", "code", "tool"), edge("tra_cuu", "chon", "tool", "code"),
             edge("chon", "tra_loi", "code", "llm"), edge("tra_loi", "answer", "llm", "answer"),
             edge("answer", "luu", "answer", "assigner")]
    dsl = {
        "version": "0.3.1", "kind": "app",
        "app": {"name": "Trợ lý khám sức khỏe đi làm, đi học, visa", "mode": "advanced-chat", "icon": "📄",
                "icon_background": "#E6F4F3", "use_icon_as_answer_icon": False,
                "description": "Tư vấn khám sức khỏe lấy giấy đi làm, đi học, xin visa: nơi khám, giá, quy định từ "
                               "Catalog API (POST /giay_kham)."},
        "dependencies": [],
        "workflow": {
            "conversation_variables": [{"id": "5c1e8a2f-3b7d-4c9e-a1f6-2d8b4e7c9a31", "name": "nhu_cau",
                                        "selector": ["conversation", "nhu_cau"], "value": "", "value_type": "string",
                                        "description": "Nhu cầu đã gộp qua các lượt (JSON), xem bot_giay_kham/gop_nhu_cau.py"},
                                       {"id": "9e4b2d71-6a3c-4f8e-b2d5-7c1a9e3f5b48", "name": "da_neu",
                                        "selector": ["conversation", "da_neu"], "value": "", "value_type": "string",
                                        "description": "Mã các nơi khám đã nêu cho khách (để trả lời \"còn bên khác\")"}],
            "environment_variables": [],
            "features": {
                "opening_statement": "Xin chào! Mình là trợ lý tư vấn khám sức khỏe lấy giấy đi làm, đi học và xin visa "
                                     "của BookingCare. Chọn nhanh các tiêu chí bên dưới rồi bấm **Tìm gói**, hoặc hỏi "
                                     "mình về giấy tờ, quy định khám." + FORM,
                "suggested_questions": [],
                "suggested_questions_after_answer": {"enabled": False}, "retriever_resource": {"enabled": False},
                "sensitive_word_avoidance": {"enabled": False}, "speech_to_text": {"enabled": False},
                "text_to_speech": {"enabled": False, "language": "", "voice": ""}, "file_upload": {},
            },
            "graph": {"nodes": nodes, "edges": edges, "viewport": {"x": 0, "y": 0, "zoom": 0.6}},
        },
    }
    out = os.path.join(BOT, "chatflow_giay_kham" + (f".{NOI}" if NOI else "") + ".yml")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(dsl, f, ensure_ascii=False, indent=1)
    print("wrote", out, f"({PROVIDER} / {MODEL})")


if __name__ == "__main__":
    main()
