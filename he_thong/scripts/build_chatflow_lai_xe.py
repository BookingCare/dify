"""Build the Dify Chatflow DSL of the driving-licence check-up bot ("Trợ lý khám sức khỏe lái xe").

Places, prices and regulations come from the Catalog API (POST /lai_xe, he_thong/catalog/lai_xe.py reading
du_lieu/), through the same Dify custom tool "catalog_bookingcare" as the package bot. No Knowledge base: Dify
Cloud's free plan allows 50 documents and about 10 Knowledge requests a minute.

Flow: Start -> Parameter Extractor "Hiểu nhu cầu" (topic, province, area, licence class, price, facility named,
      question) -> IF/ELSE "Đúng chủ đề?" (topic "Khác" -> fixed refusal)
      -> Code "Gộp nhu cầu" (bot_lai_xe/gop_nhu_cau.py, + conversation.nhu_cau)
      -> Tool "Tra cứu nơi khám" (Catalog POST /lai_xe: places chosen and ordered, regulations, general notes)
      -> Code "Tách kết quả" -> LLM "Trả lời" -> Answer (+ the choice panel form of US5 when the province is not
      known) -> save the needs and the places shown

Usage: python3 build_chatflow_lai_xe.py   -> he_thong/bot_lai_xe/chatflow_lai_xe.yml (Dify local)
       DIFY_NOI=dev python3 build_chatflow_lai_xe.py    -> chatflow_lai_xe.dev.yml  (Dify Cloud, Catalog goikham-catalog.dev)
       DIFY_NOI=prod python3 build_chatflow_lai_xe.py   -> chatflow_lai_xe.prod.yml (Dify Cloud, Catalog laixe.bookingcare.vn)
       Each environment's settings (app, tool provider id and name) are in he_thong/bot_lai_xe/.env.<DIFY_NOI>.
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_chatflow import MODEL, PROVIDER, TOOL_PROVIDER, TOOL_PROVIDER_ID, edge, memory, model, node  # noqa: E402

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "catalog"))
from lai_xe_chon import FORM  # noqa: E402  the choice panel (US5), also in the opening message
import lai_xe  # noqa: E402

BOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "bot_lai_xe")
NOI = os.environ.get("DIFY_NOI", "")  # dev / prod: settings in bot_lai_xe/.env.<NOI>; empty: Dify local
NOI = {"cloud": "dev"}.get(NOI, NOI)  # the old name of dev
# Where browsers reach the Catalog of each environment (PUBLIC_URL of dify_catalog, Platform deployer/*/bin/dify-deploy.sh):
# the contact block's Zalo and hotline links go through its GET /lien_he, which counts the clicks
CATALOG_PUBLIC = {"dev": "https://catalog.dev.bookingcare.vn", "prod": "https://catalog.bookingcare.vn"}.get(NOI, lai_xe.PUBLIC_URL)

# Splits the Catalog's JSON answer into the blocks the answer step reads (the whole string is the node's code).
TACH_CODE = """import json


def main(text: str, da_neu_truoc: str = "") -> dict:
    try:
        o = json.loads(text or "")
    except ValueError:
        o = {}
    if not isinstance(o, dict) or "noi_kham" not in o:
        # the Catalog did not answer: say so instead of telling the customer we have no information
        return {"noi_kham": "LỖI TRA CỨU: theo mục 0.", "quy_dinh": "LỖI TRA CỨU: theo mục 0.", "da_neu": da_neu_truoc or "",
                "form": ""}
    return {"noi_kham": o.get("noi_kham") or "", "quy_dinh": o.get("quy_dinh") or "", "da_neu": o.get("da_neu") or "",
            "form": o.get("form") or ""}
"""


def read(name):
    with open(os.path.join(BOT, name), encoding="utf-8") as f:
        return f.read().strip()


TU_CHOI = ("Xin lỗi, mình chỉ hỗ trợ tư vấn **khám sức khỏe lái xe**: nơi khám, giá, giấy tờ cần mang và quy định "
           "theo Thông tư 36/2024/TT-BYT. Bạn cần tìm nơi khám sức khỏe lái xe ở khu vực nào?")

# The topic check is a field of the extractor, not its own Question Classifier: one model call fewer (about 1-4 s).
CLASSIFIER_INSTRUCTION = (
    "- chu_de: xét câu hỏi mới nhất của khách theo ngữ cảnh các lượt trước. Chọn \"Khám sức khỏe lái xe\" khi câu hỏi "
    "liên quan tới khám sức khỏe để thi / đổi / cấp lại giấy phép lái xe: nơi khám, giá, giờ làm việc, giấy tờ, ảnh, "
    "xét nghiệm, thời hạn giấy, hạng bằng, bệnh tật có thi bằng được không, Thông tư 36; cả lời chào, lời cảm ơn, "
    "xin tư vấn / số điện thoại, và câu trả lời ngắn cho điều trợ lý vừa hỏi (\"Hà Nội\", \"bằng B\", \"dưới 500k\", "
    "\"ở Cầu Giấy\", tên một bệnh viện), tin nhắn từ bảng lựa chọn (các dòng \"Khu vực: ...\", \"Hạng bằng: ...\", "
    "\"Khoảng giá: ...\"), và câu nói chuyện tiếp trong hội thoại đang bàn về khám lái xe (\"ok\", "
    "\"để mình xem\", \"họ đang ngủ\", \"đặt luôn\", \"lát mình gọi\"). Đây là trợ lý khám sức khỏe lái xe, nên câu "
    "hỏi chung về gói khám, nơi khám, giá, khoảng giá, địa điểm mà không nói rõ mục đích khác (\"tìm gói khám từ 500k-600k\", "
    "\"có gói nào rẻ không\", \"khám ở đâu\", \"ở Hà Đông có chỗ nào\") MẶC ĐỊNH là \"Khám sức khỏe lái xe\". "
    "Khám định kỳ của tài xế / người lái xe hành nghề (xe khách, xe tải, taxi) cũng là \"Khám sức khỏe lái xe\". "
    "Chỉ chọn \"Khác\" khi khách NÊU RÕ việc khác: khám tổng quát / định kỳ không vì lái xe, khám doanh nghiệp, "
    "giấy khám đi làm / đi học / visa / du học, khám một bệnh hay chuyên khoa cụ thể, xét nghiệm không vì bằng lái, hay chủ đề không "
    "liên quan sức khỏe.\n")

EXTRACTOR_INSTRUCTION = (
    "Trích xuất nhu cầu khám sức khỏe lái xe từ câu hỏi mới nhất của khách; đọc các lượt trước để hiểu câu trả lời "
    "ngắn (\"Hà Nội, bằng B, dưới 500k\" là trả lời câu trợ lý vừa hỏi).\n"
    "Tin nhắn từ bảng lựa chọn có dạng các dòng \"Khu vực: ...\", \"Nơi ở: ...\", \"Hạng bằng: ...\", "
    "\"Nhu cầu: ...\", \"Khoảng giá: ...\", \"Giá: ...\" (dòng trống hay thiếu là khách không chọn): "
    "Khu vực -> tinh (\"TP.HCM\" -> \"Thành phố Hồ Chí Minh\"); Nơi ở -> khu_vuc (hoặc tinh nếu là tên tỉnh); Nhu cầu "
    "(nếu có) thay cho Hạng bằng; Giá (nếu có) thay cho Khoảng giá; tim_noi_kham true.\n"
    "NHU CẦU ĐÃ BIẾT (hệ thống tự giữ): {{#conversation.nhu_cau#}}\n"
    "Chỉ điền trường mà câu mới nhất nêu mới hoặc đổi; điều đã biết mà khách không nhắc lại thì để trống / 0.\n"
    + CLASSIFIER_INSTRUCTION +
    "- tinh: \"Hà Nội\", \"Thành phố Hồ Chí Minh\" (TP.HCM, Sài Gòn, HCM) hoặc \"Tỉnh khác\" (khách nêu tỉnh/thành khác). "
    "Khách chỉ nêu quận / phường quen thuộc của Hà Nội (Ba Đình, Cầu Giấy, Hà Đông...) hay TP.HCM (Quận 1, Thủ Đức, Gò "
    "Vấp...) thì điền tỉnh/thành tương ứng.\n"
    "- khu_vuc: phường / quận khách nêu, chép đúng tên (\"gần Cầu Giấy\" -> \"Cầu Giấy\"; \"Q1\" -> \"Quận 1\").\n"
    "- hang_bang: hạng bằng viết hoa khi khách nêu hạng (\"bằng B2\" -> \"B2\", \"bằng C\" -> \"C\"); khách chỉ nói loại "
    "xe thì chép đúng: \"Xe máy\", \"Ô tô cá nhân\" (ô tô, xe con), \"Hành nghề\" (lái xe hành nghề, xe tải, xe khách, "
    "taxi).\n"
    "- gia_toi_thieu, gia_toi_da (đồng): \"Dưới 500.000đ\", \"dưới 500k\" -> 0 và 500000; \"500.000đ – 1 triệu\" -> "
    "500000 và 1000000; \"Trên 1 triệu\", \"trên 1tr\" -> 1000000 và 0; \"dưới 1tr\" -> 0 và 1000000; \"khoảng 500k\" "
    "-> 400000 và 600000; \"rẻ\", \"giá rẻ\", \"rẻ nhất\" (không nêu số) -> 0 và 500000.\n"
    "- bo_gia: true khi khách nói giá nào cũng được. bo_khu_vuc: true khi khách muốn tìm ở khu vực khác / chỗ nào cũng được.\n"
    "- co_so: tên bệnh viện / phòng khám khách hỏi, chép nguyên văn (\"MEDLATEC\", \"Bệnh viện Giao thông vận tải\"); "
    "\"\" nếu không.\n"
    "- tim_noi_kham: true khi khách hỏi khám ở đâu, giá, gợi ý nơi khám, hỏi một cơ sở, hoặc trả lời khu vực / hạng "
    "bằng / khoảng giá (dù là câu đầu tiên hay trả lời câu trợ lý vừa hỏi, ví dụ \"TP.HCM, bằng A, quận Gò Vấp\"), hoặc muốn đặt lịch (\"đặt luôn\", \"đặt lịch\", \"book\"); false khi chỉ hỏi quy định, giấy tờ, thời hạn, bệnh tật.\n"
    "- noi_khac: true khi khách hỏi còn nơi khác, bên khác, chỗ nào nữa ngoài các nơi trợ lý vừa nêu (\"còn bên khác ko\").\n"
    "- muon_dat_lich: true khi khách muốn đặt lịch, đặt khám, đăng ký khám ngay (\"đặt lịch\", \"đặt cái lịch\", \"đặt luôn\", "
    "\"book cho mình\", \"đặt gói đầu tiên\"); khách nêu tên nơi khám muốn đặt, hoặc chỉ tới một gói trợ lý vừa nêu (\"gói đầu "
    "tiên\") thì điền thêm co_so là tên nơi khám đó. false khi chỉ hỏi về việc đặt lịch (\"có cần đặt lịch trước không\").\n"
    "- hoi_thoi_gian: true khi khách hỏi khám mất bao lâu, bao lâu có kết quả / có giấy, có lấy giấy trong ngày không; false khi "
    "hỏi giờ mở cửa, giờ làm việc, hay giấy khám có giá trị bao lâu. Chỉ hỏi mất bao lâu thì tim_noi_kham là false; hỏi nơi nào "
    "khám nhanh, lấy giấy ngay thì cả hai là true.\n"
    "- hoi_danh_muc: true khi khách hỏi gói khám / buổi khám gồm những gì, khám những mục nào, có xét nghiệm gì (\"danh mục khám\", "
    "\"gói này khám gì\"); chỉ hỏi như vậy thì tim_noi_kham là false. Khách chỉ tới một nơi trợ lý vừa nêu thì điền co_so.\n"
    "- cau_hoi: viết lại câu mới nhất thành câu hỏi đầy đủ, tự hiểu được (thay \"nơi đó\", \"gói này\" bằng tên trong "
    "hội thoại).")

PARAMS = [
    ("chu_de", "select", "Chủ đề câu hỏi mới nhất", ["Khám sức khỏe lái xe", "Khác"]),
    ("tinh", "select", "Tỉnh/thành khách muốn khám", ["Hà Nội", "Thành phố Hồ Chí Minh", "Tỉnh khác"]),
    ("khu_vuc", "string", "Phường / quận khách muốn khám", None),
    ("hang_bang", "string", "Hạng bằng lái khách thi / đổi", None),
    ("gia_toi_thieu", "number", "Giá thấp nhất khách muốn (đồng), 0 nếu không nói", None),
    ("gia_toi_da", "number", "Giá cao nhất khách muốn (đồng), 0 nếu không nói", None),
    ("bo_gia", "boolean", "Khách bỏ điều kiện giá", None),
    ("bo_khu_vuc", "boolean", "Khách bỏ khu vực đã nêu", None),
    ("co_so", "string", "Tên bệnh viện / phòng khám khách hỏi", None),
    ("tim_noi_kham", "boolean", "Khách muốn biết nơi khám / giá / gợi ý cơ sở", None),
    ("noi_khac", "boolean", "Khách hỏi còn nơi / bên / cơ sở khác ngoài các nơi trợ lý đã nêu", None),
    ("muon_dat_lich", "boolean", "Khách muốn đặt lịch khám ngay", None),
    ("hoi_thoi_gian", "boolean", "Khách hỏi khám mất bao lâu / bao lâu có kết quả", None),
    ("hoi_danh_muc", "boolean", "Khách hỏi gói khám gồm những mục gì", None),
    ("cau_hoi", "string", "Câu hỏi mới nhất viết lại cho đủ ý", None),
]


def code(id_, x, title, source, variables, outputs, y=280):
    n = node(id_, x, {"type": "code", "title": title, "desc": "", "code_language": "python3", "code": source,
                      "variables": [{"variable": k, "value_selector": v} for k, v in variables],
                      "outputs": {k: {"type": t, "children": None} for k, t in outputs}})
    return {**n, "position": {"x": x, "y": y}, "positionAbsolute": {"x": x, "y": y}}


def main():
    provider_id, provider_name = TOOL_PROVIDER_ID, TOOL_PROVIDER
    if NOI:
        env = open(os.path.join(BOT, f".env.{NOI}"), encoding="utf-8").read()
        m = re.search(r"^DIFY_TOOL_PROVIDER_ID=(\S+)", env, re.M)
        if not m:
            sys.exit(f"Chưa có DIFY_TOOL_PROVIDER_ID trong he_thong/bot_lai_xe/.env.{NOI}")
        provider_id = m.group(1)
        # another Catalog (e.g. laixe.bookingcare.vn) is another custom tool with its own name
        m = re.search(r"^DIFY_TOOL_PROVIDER_NAME=(\S+)", env, re.M)
        provider_name = m.group(1) if m else TOOL_PROVIDER
    nodes = [
        node("start", 30, {"type": "start", "title": "Bắt đầu", "desc": "", "variables": []}),
        node("phan_loai", 630, {
            "type": "if-else", "title": "Đúng chủ đề?", "desc": "Câu hỏi khác thì từ chối",
            # only an explicit "Khác" refuses: an empty topic (the model left it out) goes on to the lookup
            "cases": [{"case_id": "khac", "id": "khac", "logical_operator": "and", "conditions": [
                {"id": "chu_de_khac", "varType": "string", "variable_selector": ["hieu", "chu_de"],
                 "comparison_operator": "is", "value": "Khác"}]}]}),
        {**node("tu_choi", 930, {"type": "answer", "title": "Từ chối", "desc": "", "answer": TU_CHOI, "variables": []}),
         "position": {"x": 930, "y": 520}, "positionAbsolute": {"x": 930, "y": 520}},
        node("hieu", 330, {
            "type": "parameter-extractor", "title": "Hiểu nhu cầu", "desc": "Tỉnh, khu vực, hạng bằng, giá, cơ sở",
            "query": ["sys", "query"], "model": model(0, 2000, effort="low"), "memory": memory(window=6),
            "reasoning_mode": "function_call", "instruction": EXTRACTOR_INSTRUCTION, "vision": {"enabled": False},
            "parameters": [{"name": n, "type": t, "description": d, "required": False, **({"options": o} if o else {})}
                           for n, t, d, o in PARAMS]}),
        code("gop", 930, "Gộp nhu cầu", read("gop_nhu_cau.py") + "\n",
             [("truoc", ["conversation", "nhu_cau"]), ("query", ["sys", "query"]), ("da_neu", ["conversation", "da_neu"])]
             + [(n, ["hieu", n]) for n, *_ in PARAMS if n != "chu_de"],
             [("nhu_cau", "string"), ("yeu_cau", "string")]),
        node("tra_cuu", 1230, {
            "type": "tool", "title": "Tra cứu nơi khám", "desc": "Catalog POST /lai_xe: nơi khám, quy định, lưu ý",
            "provider_id": provider_id, "provider_type": "api", "provider_name": provider_name,
            "tool_name": "lai_xe", "tool_label": "lai_xe", "tool_configurations": {},
            # a template string, not a "variable" selector (a selector reached the package bot's tool empty)
            "tool_parameters": {"yeu_cau": {"type": "mixed", "value": "{{#gop.yeu_cau#}}"}}}),
        code("chon", 1530, "Tách kết quả", TACH_CODE,
             [("text", ["tra_cuu", "text"]), ("da_neu_truoc", ["conversation", "da_neu"])],
             [("noi_kham", "string"), ("quy_dinh", "string"), ("da_neu", "string"), ("form", "string")]),
        node("tra_loi", 1830, {
            "type": "llm", "title": "Trả lời", "desc": "", "model": model(0.1, 8000, effort="low"),
            # (a style reminder appended to the latest message leaked into the answer verbatim: keep rules in the system prompt)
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
             {**edge("phan_loai", "gop", "if-else", "code"), "sourceHandle": "false", "id": "phan_loai-false-gop"}]
    edges += [edge("gop", "tra_cuu", "code", "tool"), edge("tra_cuu", "chon", "tool", "code"),
              edge("chon", "tra_loi", "code", "llm"), edge("tra_loi", "answer", "llm", "answer"),
              edge("answer", "luu", "answer", "assigner")]
    dsl = {
        "version": "0.3.1", "kind": "app",
        "app": {"name": "Trợ lý khám sức khỏe lái xe", "mode": "advanced-chat", "icon": "🚗",
                "icon_background": "#E0F2FE", "use_icon_as_answer_icon": False,
                "description": "Tư vấn khám sức khỏe lái xe: nơi khám, giá, quy định từ Catalog API (POST /lai_xe)."},
        "dependencies": [],
        "workflow": {
            "conversation_variables": [{"id": "3f9c1a7e-5b2d-4e8f-9a6c-1d7e2b4f8a90", "name": "nhu_cau",
                                        "selector": ["conversation", "nhu_cau"], "value": "", "value_type": "string",
                                        "description": "Nhu cầu đã gộp qua các lượt (JSON), xem bot_lai_xe/gop_nhu_cau.py"},
                                       {"id": "7a2e4c91-0d3b-4f6a-8e1c-5b9d2f3a6c17", "name": "da_neu",
                                        "selector": ["conversation", "da_neu"], "value": "", "value_type": "string",
                                        "description": "Mã các nơi khám đã nêu cho khách (để trả lời \"còn bên khác\")"}],
            "environment_variables": [],
            "features": {
                # the choice panel (US5) right in the opening message
                "opening_statement": "Xin chào! Mình là trợ lý tư vấn khám sức khỏe lái xe của BookingCare. Chọn nhanh "
                                     "các tiêu chí bên dưới rồi bấm **Tìm gói**, hoặc hỏi mình về giấy tờ, "
                                     "quy định khám." + FORM,
                "suggested_questions": [],
                "suggested_questions_after_answer": {"enabled": False}, "retriever_resource": {"enabled": False},
                "sensitive_word_avoidance": {"enabled": False}, "speech_to_text": {"enabled": False},
                "text_to_speech": {"enabled": False, "language": "", "voice": ""}, "file_upload": {},
            },
            "graph": {"nodes": nodes, "edges": edges, "viewport": {"x": 0, "y": 0, "zoom": 0.6}},
        },
    }
    out = os.path.join(BOT, "chatflow_lai_xe" + (f".{NOI}" if NOI else "") + ".yml")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(dsl, f, ensure_ascii=False, indent=1)
    print("wrote", out, f"({PROVIDER} / {MODEL})")


if __name__ == "__main__":
    main()
