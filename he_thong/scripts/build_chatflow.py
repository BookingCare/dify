"""Build the Dify Chatflow DSL (JSON is valid YAML) for the BookingCare package chatbot.

Flow: Start -> LLM "hiểu nhu cầu" (JSON of what the latest question adds / changes / drops; names copied
      verbatim, no package list in the prompt) -> Code "gộp nhu cầu" (bot/gop_nhu_cau.py: + the needs kept in
      conversation.nhu_cau) -> Tool catalog tra_cuu (name matching + filter + full data by id) -> LLM "trả lời"
      -> Answer
      LLM "hiểu nhu cầu" -> Code (self-contained question) -> Knowledge "văn bản quy định" (luu_tru/tai_lieu/ synced
      by dong_bo_tai_lieu.py) -> Code (chunk texts) -> LLM "trả lời"
      and after the answer: Code (ids from the answer's booking links) -> save to conversation.ma_goi_truoc, and
      the merged needs to conversation.nhu_cau
Start input "trang" (hidden): the id of the facility whose page the chat is on; the page passes it in the chat URL
(?trang=<gzip + base64 of the id>, which Dify's embed script does for its `inputs` option).

All package/facility data comes from the Catalog API (catalog/app.py reading du_lieu/), so editing
du_lieu/ needs no change here. Re-run this only when prompts or the flow change.
The previous Knowledge-based version is in git history (luu_tru/scripts-cu/build_chatflow_knowledge.py, commit bf49acf).

Usage: python3 build_chatflow.py   -> he_thong/bot/chatflow.yml
"""
import json
import os

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "bot")
CATALOG = "http://catalog:8000"
# Provider + model must be set up in Dify (Settings → Model Provider). Previous choices:
#   "langgenius/openrouter/openrouter" with "deepseek/deepseek-v4-flash" or free custom models ("openrouter/free"...)
#   "langgenius/gemini/google" with "gemini-3.5-flash-lite" (free tier: 500 requests a day per project)
PROVIDER = "langgenius/anthropic/anthropic"
MODEL = "claude-haiku-5-5"


def env_value(path, key):
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            if line.startswith(key + "="):
                return line.split("=", 1)[1].strip()
    return ""


# Knowledge base of regulations (Thông tư 32/2023, 25/2026...); its id is written by dong_bo_tai_lieu.py
REGULATIONS = env_value(os.path.join(DATA, "..", "..", "luu_tru", "tai_lieu", ".env"), "DIFY_DATASET_ID")
EMBEDDING_PROVIDER, EMBEDDING = "langgenius/gemini/google", "gemini-embedding-001"


def read(name):
    with open(os.path.join(DATA, name), encoding="utf-8") as f:
        return f.read().strip()


def model(temperature, max_tokens, effort=None, thinking=None):
    """effort (Anthropic only): how hard the model thinks before answering; None keeps the plugin default (medium).
    thinking=False (Anthropic only) turns thinking off: the first word comes seconds sooner."""
    params = {"temperature": temperature, "max_tokens": max_tokens}
    if effort and "anthropic" in PROVIDER:
        params["effort"] = effort
    if thinking is not None and "anthropic" in PROVIDER:
        params["thinking"] = thinking
    if "openrouter" in PROVIDER:  # OpenRouter plugin: hide / turn off the reasoning of thinking models
        params.update({"exclude_reasoning_tokens": True, "enable_thinking": False})
    if "gemini" in PROVIDER:  # Gemini plugin names the limit max_output_tokens; least thinking (costs tokens)
        params = {"temperature": temperature, "max_output_tokens": max_tokens,
                  "thinking_level": "Minimal", "include_thoughts": False}
    return {"provider": PROVIDER, "name": MODEL, "mode": "chat", "completion_params": params}


def memory(window=10, query="{{#sys.query#}}"):
    return {"query_prompt_template": query, "window": {"enabled": True, "size": window}}


# With the conversation history in memory, the extractor tends to imitate the assistant's prose; restating
# the output contract next to the latest message keeps it returning JSON.
PICK_QUERY = ("NHU CẦU ĐÃ BIẾT từ các lượt trước (hệ thống tự giữ; trống là chưa biết gì): {{#conversation.nhu_cau#}}\n\n"
              "Câu hỏi mới nhất của khách: {{#sys.query#}}\n\n"
              "Trả về NGAY MỘT dòng JSON theo mẫu trong hướng dẫn. Không phân tích, không giải thích, "
              "không viết câu trả lời cho khách. Bắt đầu câu trả lời bằng ký tự {")


def node(id_, x, data):
    return {"id": id_, "type": "custom", "position": {"x": x, "y": 280}, "positionAbsolute": {"x": x, "y": 280},
            "sourcePosition": "right", "targetPosition": "left", "width": 244, "height": 90, "data": data}


def edge(src, dst, src_type, dst_type):
    return {"id": f"{src}-{dst}", "source": src, "sourceHandle": "source", "target": dst, "targetHandle": "target",
            "type": "custom", "data": {"sourceType": src_type, "targetType": dst_type, "isInIteration": False}}


PICK_PROMPT = (
    "Bạn trích xuất nhu cầu khám trong câu hỏi mới nhất của khách; đọc các lượt trước để hiểu khách đang nói tới gì "
    "(\"gói đó\", \"bên đó\", câu trả lời cho câu trợ lý vừa hỏi). Những gì khách nêu ở các lượt trước đã nằm trong "
    "NHU CẦU ĐÃ BIẾT và hệ thống tự giữ: các trường tinh, phuong_xa, gioi_tinh, tuoi, ngan_sach, muc_dich, "
    "cac_loai_giay, bv_cong, co_so_nhac_toi, ngan_sach_tu, hang_bang chỉ điền khi câu mới nhất nêu mới hoặc đổi, còn lại để trống. Khách bỏ "
    "điều đã nói thì ghi tên trường vào bo: muốn tìm nơi khác, cơ sở khác, hỏi gợi ý chung (\"các trung tâm y tế\", "
    "\"bệnh viện nào\") hoặc nêu khu vực mới sau khi đã hỏi về một cơ sở -> [\"co_so_nhac_toi\"]; \"giá nào cũng được\" "
    "-> [\"ngan_sach\", \"ngan_sach_tu\"]; muốn khám cơ sở tư -> [\"bv_cong\"]. Chỉ trả về MỘT dòng JSON, không giải thích, theo mẫu:\n"
    '{"goi_nhac_toi": [], "thu_tu": [], "cac_goi_truoc": false, "co_so_nhac_toi": [], "hoi_co_so": false, '
    '"can": [], "gioi_tinh": "", "tinh": "", "phuong_xa": "", "tuoi": 0, "ngan_sach": 0, "ngan_sach_tu": 0, "hang_bang": "", "muc_dich": "", "tu_khoa": [], "trieu_chung": [], "ca_nhan": false, "bv_cong": false, "cac_loai_giay": [], "cau_hoi_quy_dinh": "", "bo": []}\n'
    "- goi_nhac_toi: CHÉP NGUYÊN VĂN cách khách gọi gói cụ thể trong câu mới nhất (tên, ký hiệu như \"EC1\", "
    "\"HN3 VVIP Phúc Trường Minh\", \"gói Bác sĩ khuyến cáo\"). [] nếu khách không gọi tên gói nào. "
    "Tên văn bản quy định (\"TT32\", \"Thông tư 25\", \"Mẫu số 03\", \"Công văn 3401\") không phải gói.\n"
    "- thu_tu: khi khách chỉ gói theo thứ tự trong câu trả lời GẦN NHẤT của trợ lý: \"gói thứ hai\" -> [2], "
    "\"gói đầu tiên\" -> [1], \"gói đó\" (khi trợ lý vừa nêu 1 gói) -> [1]. [] nếu không.\n"
    "- cac_goi_truoc: true khi khách nói \"từng gói\", \"các gói trên\", \"cả hai gói\", \"so sánh các gói\" "
    "(các gói trợ lý vừa nêu); cũng true khi khách nói sẽ / muốn đặt lịch, xin link mà không nêu gói khác.\n"
    "- co_so_nhac_toi: CHÉP NGUYÊN VĂN tên bệnh viện / phòng khám / cơ sở khách nhắc. [] nếu không. "
    "Khách hỏi \"các gói ở An Việt\" -> co_so_nhac_toi [\"An Việt\"], hoi_co_so false. "
    "Câu mới nhất chỉ trả lời / bổ sung nhu cầu (\"Xin việc\", \"nam 35 tuổi\", \"gói cơ bản\") -> co_so_nhac_toi [] "
    "(hệ thống giữ cơ sở đang bàn).\n"
    "- hoi_co_so: true khi khách hỏi về CƠ SỞ: địa chỉ, số điện thoại, giờ / ngày làm việc (\"chủ nhật có làm không\"), "
    "đường đi, gửi xe, thủ tục, bảo hiểm, thanh toán, bảng giá khám, giá khám lẻ một chuyên khoa (\"giá khám mắt\"), "
    "khám riêng / khám lẻ không mua gói, cách đặt lịch, giới thiệu/thế mạnh của cơ sở; ngược lại false. Khách nói "
    "\"bên mình\", \"ở đó\", \"phòng khám này\" mà không nêu tên -> co_so_nhac_toi [] (hệ thống tự lấy cơ sở đang bàn).\n"
    '- can: mục về gói khách cần, chọn trong "gioi_thieu", "danh_muc", "chuan_bi", "luu_y_giay". Hỏi gồm những gì -> '
    '["danh_muc"]; hỏi cần chuẩn bị gì -> ["chuan_bi"]; hỏi giấy tờ / ảnh cần mang, hạng bằng, thời hạn giấy, '
    'có lấy máu không cho giấy khám -> ["luu_y_giay", "danh_muc"]; xin gợi ý gói -> ["danh_muc"]; không rõ -> [].\n'
    "- gioi_tinh (\"nam\" | \"nu\" | \"\"), tinh (tỉnh/thành khách nêu, ví dụ \"Hà Nội\", \"Thành phố Hồ Chí Minh\", \"Đà Nẵng\"; \"\" nếu chưa nói), ngan_sach (đồng, "
    "\"dưới 3 triệu\" -> 3000000; 0 nếu chưa nói), ngan_sach_tu (giá thấp nhất khách muốn, đồng: \"trên 3 triệu\" / \"từ 3 "
    "triệu trở lên\" -> ngan_sach_tu 3000000, ngan_sach 0; \"từ 1 đến 2 triệu\" / \"1-2 triệu\" -> ngan_sach_tu 1000000, "
    "ngan_sach 2000000; \"khoảng 2 triệu\" -> ngan_sach_tu 1600000, ngan_sach 2400000; 0 nếu chưa nói), hang_bang (hạng "
    "bằng lái khách thi / đổi, viết hoa như khách nói: \"bằng B2\" -> \"B2\", \"bằng xe máy\" -> \"A1\"; \"\" nếu chưa nói), "
    "muc_dich (\"tong_quat\" | \"ung_thu\" | \"tien_hon_nhan\" | "
    "\"tre_em\" | \"doanh_nghiep\" | \"chuyen_khoa\" | \"chua_ro_doi_tuong\" | loại giấy khám | \"\"): CHỈ lấy từ lời của "
    "KHÁCH; không suy ra từ thông tin gói.\n"
    "- Loại giấy khám (khách cần giấy khám sức khỏe để làm thủ tục): \"lai_xe\" (thi / đổi / cấp bằng lái), "
    "\"di_lam_di_hoc\" (xin việc, đi làm, nhập học, đi học), \"work_permit\" (giấy phép lao động cho người nước "
    "ngoài), \"visa\" (xin visa, định cư), \"du_hoc\", \"di_nhat\" (đi Nhật, JPETS, xuất khẩu lao động). "
    "Khách cần giấy khám mà CHƯA nói để làm gì (\"khám sức khỏe làm hồ sơ\", \"cần giấy khám sức khỏe\") -> "
    "\"giay_to\". Khách nêu từ 2 loại giấy trở lên mà chưa chọn (\"khám lấy giấy phép lái xe, đi làm\") -> \"giay_to\". "
    "- cac_loai_giay: các loại giấy khám câu mới nhất nêu (\"khám lấy giấy phép lái xe, đi làm\" -> [\"lai_xe\", "
    "\"di_lam_di_hoc\"]). [] nếu câu mới nhất không nêu loại giấy nào.\n"
    "    Một người đi xuất khẩu lao động / JPETS là \"di_nhat\" (nếu đi Nhật), KHÔNG phải doanh_nghiep dù có chữ \"lao động\". "
    "Khách khám để chữa bệnh / kiểm tra sức khỏe thì KHÔNG dùng loại giấy.\n"
    "- \"doanh_nghiep\": khách hỏi khám cho công ty / doanh nghiệp / nhiều nhân viên (\"khám định kỳ cho công ty\", "
    "\"gói khám cho nhân viên\", \"CBCNV\", \"người lao động\", \"công ty muốn tổ chức khám\", \"khám theo Thông tư 25 "
    "cho công ty\"), kể cả khi đang hỏi về một bệnh viện hay một gói cá nhân; goi_nhac_toi, co_so_nhac_toi vẫn điền như "
    "bình thường (khách nêu tên gói, kể cả gói doanh nghiệp, thì chép tên gói vào goi_nhac_toi). Hỏi quy định / Thông tư mà không nói "
    "khám cho công ty, nhân viên thì KHÔNG phải doanh_nghiep. Một lượt có nhiều nhu cầu: doanh_nghiep > loại giấy "
    "khám > các mục đích khác. NHU CẦU ĐÃ BIẾT là doanh_nghiep thì lượt sau khách hỏi giá, nơi khám, cách liên "
    "hệ, gửi số điện thoại -> muc_dich \"\" (hệ thống giữ doanh_nghiep); chỉ đổi khi khách nói rõ hỏi cho cá nhân.\n"
    "- \"chua_ro_doi_tuong\": khách hỏi khám sức khỏe định kỳ / khám cho nhiều người / theo đoàn / báo giá khám mà CHƯA "
    "rõ khám cho cá nhân (bản thân, gia đình) hay cho công ty (\"tư vấn gói khám sức khỏe định kỳ\", \"báo giá khám sức "
    "khỏe định kỳ\", \"khám cho nhóm 10 người\", \"khám theo đoàn\", \"có xuất hóa đơn khám định kỳ không\"). Câu có dấu "
    "hiệu cá nhân (giới tính, tuổi, cho bản thân / bố mẹ / vợ / chồng / con, ngân sách cho một người, tên một gói) hoặc "
    "dấu hiệu công ty (công ty, nhân viên, CBCNV, người lao động) thì KHÔNG dùng nhãn này. Lượt trước trợ lý vừa hỏi \"khám "
    "cho cá nhân hay cho công ty\": khách trả lời công ty / cho nhân viên -> \"doanh_nghiep\"; cá nhân / cho mình / gia "
    "đình -> \"tong_quat\".\n"
    "- bv_cong: true khi khách muốn khám ở bệnh viện công / bệnh viện nhà nước mà CHƯA nêu tên bệnh viện nào (\"tôi muốn "
    "khám bệnh viện công\", \"có bệnh viện công nào khám tổng quát không\", \"khám ở viện nhà nước\"). "
    "false nếu câu mới nhất không nói vậy (hệ thống giữ true cho tới khi khách nêu tên một bệnh viện hoặc bỏ).\n"
    "- ca_nhan: true khi khách đang hỏi cho doanh nghiệp (muc_dich lượt này hoặc NHU CẦU ĐÃ BIẾT) mà câu mới nhất hỏi THÊM cho bản thân / gia đình (\"còn mình thì "
    "khám gói nào\", \"cho cả vợ mình nữa\", \"bản thân tôi muốn khám tổng quát\"); gioi_tinh, ngan_sach, tu_khoa lúc đó "
    "là của người khám cá nhân. Ngược lại false.\n"
    "- tuoi: tuổi người khám khách nêu (\"35 tuổi\" -> 35, \"ngoài 40\" -> 40); 0 nếu câu mới nhất không nói.\n"
    "- phuong_xa: phường/xã, hoặc quận/huyện cũ khách nêu (\"gần phường Cầu Giấy\" -> \"Cầu Giấy\"; \"khu vực Hà Đông, "
    "Thanh Xuân\" -> \"Hà Đông, Thanh Xuân\"; \"quận Tân Phú cũ\" -> \"Tân Phú\"; \"Q9\" -> \"Quận 9\"); \"\" "
    "nếu câu mới nhất không nói.\n"
    "- tu_khoa: hạng mục / bộ phận khách muốn gói CÓ, ví dụ [\"nội soi dạ dày\"], [\"HbA1c\"], [\"tuyến giáp\"]. [] nếu không. "
    "Hỏi giá khám lẻ một chuyên khoa (\"giá khám mắt\") là hoi_co_so, không phải tu_khoa.\n"
    "- trieu_chung: triệu chứng / tình trạng khách kể về người bệnh (\"bé ho lâu\", \"tiểu nhiều lần\", \"đau bụng\"). "
    "KHÔNG đưa triệu chứng vào tu_khoa. [] nếu không.\n"
    "- Đang hỏi cho bé (NHU CẦU ĐÃ BIẾT có muc_dich \"tre_em\"), lượt sau hỏi \"khám riêng từng bệnh được không\" -> "
    "muc_dich \"\" (hệ thống giữ \"tre_em\"), hoi_co_so true.\n"
    "- cau_hoi_quy_dinh: khi câu mới nhất hỏi về quy định / thông tư / mẫu giấy khám / nội dung khám theo quy định, "
    "viết lại câu đó thành câu hỏi đầy đủ, tự hiểu được: thay \"này\", \"đó\", \"2 thông tư này\" bằng tên văn bản "
    "trong hội thoại, ví dụ \"nội dung chi tiết của 2 thông tư này\" -> \"nội dung chi tiết Thông tư 32/2023/TT-BYT "
    "và Thông tư 25/2026/TT-BYT\". \"\" nếu không hỏi về quy định.\n"
    "- Khách chỉ nhờ tư vấn chung, chưa nêu nhu cầu nào (\"tư vấn giúp tôi gói khám\", \"có gói nào không\") -> "
    "để TẤT CẢ các trường rỗng / 0 / false; không tự điền muc_dich, tinh, gioi_tinh."
)

# Question sent to the regulations search: the pick step's self-contained rewrite ("2 thông tư này" ->
# the circulars named earlier in the conversation), else the customer's own words.
QUERY_CODE = (
    "import json\nimport re\n\n"
    "def main(text: str, query: str) -> dict:\n"
    "    m = re.search(r\"\\{.*\\}\", text or \"\", re.S)\n"
    "    try:\n"
    "        q = str(json.loads(m.group(0)).get(\"cau_hoi_quy_dinh\") or \"\") if m else \"\"\n"
    "    except (ValueError, AttributeError):\n"
    "        q = \"\"\n"
    "    return {\"query\": q.strip() or query}\n"
)


# The regulation chunks found, as plain text for the answer prompt.
KB_TEXT_CODE = (
    "def main(kb: list) -> dict:\n"
    "    parts = [str((k or {}).get(\"content\", \"\")).strip() for k in (kb or [])]\n"
    "    return {\"text\": \"\\n\\n\".join(p for p in parts if p) or \"(không tìm thấy đoạn nào)\"}\n"
)


# Remembers which packages the last answer showed (ids from its booking links, in order) so that
# "gói thứ hai" / "từng gói" can be resolved by the Catalog API on the next turn.
REMEMBER_CODE = (
    "import re\n\n"
    "def main(text: str, previous: str, lookup: str) -> dict:\n"
    "    ids = list(dict.fromkeys(re.findall(r\"(?:-i|entityName=clinic&entityId=)(\\d+)\", text or \"\")))\n"
    "    looked = re.findall(r\"\\d+\", (lookup or \"\").split(\"|\")[0])\n"
    "    kept = ids or looked or re.findall(r\"\\d+\", (previous or \"\").split(\"#\")[0])\n"
    "    m = re.search(r\"TÌNH HUỐNG: ([a-z_]+)\", lookup or \"\")\n"
    "    # the situation of this turn rides along, so the next lookup knows what was just asked\n"
    "    return {\"ids\": \",\".join(kept) + (\" #\" + m.group(1) if m else \"\")}\n"
)


# The Catalog API registered in Dify as the custom tool "catalog_bookingcare" (schema: catalog/openapi.json,
# also served at http://localhost:8100/openapi.json). A Tool node keeps its inputs when the editor saves the
# draft, unlike the HTTP Request node whose body the Dify 1.18 editor empties.
# Merges this turn's needs into the needs kept from earlier turns (the whole file is the node's code).
MERGE_CODE = read("gop_nhu_cau.py") + "\n"

TOOL_PROVIDER = "catalog_bookingcare"
TOOL_PROVIDER_ID = "ed107522-3a39-4462-b2d0-3b6506966eb4"  # id Dify gave the provider in this workspace


def main():
    if not REGULATIONS:
        print("WARNING: luu_tru/tai_lieu/.env has no DIFY_DATASET_ID (run dong_bo_tai_lieu.py first): no regulations node")
    answer_prompt = (read("prompt_answer.txt") + "\n\n## VĂN BẢN QUY ĐỊNH\n"
                     + ("{{#van_ban.text#}}" if REGULATIONS else "(chưa có)") + "\n\n## THÔNG TIN TRA CỨU\n{{#tra_cuu.text#}}")
    nodes = [
        node("start", 30, {"type": "start", "title": "Bắt đầu", "desc": "", "variables": [
            # hidden: the page the chat is embedded in passes it; the customer never sees a form
            {"variable": "trang", "label": "Mã cơ sở của trang đang xem", "type": "text-input", "max_length": 12,
             "required": False, "options": [], "hide": True}]}),
        node("pick", 330, {
            "type": "llm", "title": "Hiểu nhu cầu", "desc": "Trích xuất mã gói/cơ sở và nhu cầu của khách (JSON)",
            "model": model(0, 10000), "memory": memory(query=PICK_QUERY),  # room for models that reason first (must not exceed the model's cap in Dify)
            "prompt_template": [{"role": "system", "text": PICK_PROMPT}],
            "context": {"enabled": False, "variable_selector": []}, "variables": [], "vision": {"enabled": False},
        }),
        node("gop", 630, {
            "type": "code", "title": "Gộp nhu cầu", "desc": "Nhu cầu lượt này + nhu cầu giữ từ các lượt trước",
            "code_language": "python3", "code": MERGE_CODE,
            "variables": [{"variable": "text", "value_selector": ["pick", "text"]},
                          {"variable": "truoc", "value_selector": ["conversation", "nhu_cau"]},
                          {"variable": "trang", "value_selector": ["start", "trang"]}],
            "outputs": {"text": {"type": "string", "children": None}, "nhu_cau": {"type": "string", "children": None}},
        }),
        node("tra_cuu", 930, {
            "type": "tool", "title": "Tra cứu theo mã", "desc": "Gửi nhu cầu (JSON) tới Catalog API, nhận dữ liệu gói / cơ sở",
            "provider_id": TOOL_PROVIDER_ID, "provider_type": "api", "provider_name": TOOL_PROVIDER,
            "tool_name": "tra_cuu", "tool_label": "tra_cuu", "tool_configurations": {},
            "tool_parameters": {
                "nhu_cau": {"type": "variable", "value": ["gop", "text"]},
                "truoc": {"type": "variable", "value": ["conversation", "ma_goi_truoc"]},
                # a "variable" selector on sys.query reaches the tool empty; a template string carries it
                # "[user|conversation] question": the catalog keeps the test runner's questions out of the real logs
                # and writes the conversation next to a phone number the customer sends (nhat_ky/lien_he_khach.csv)
                "cau_hoi": {"type": "mixed", "value": "[{{#sys.user_id#}}|{{#sys.conversation_id#}}] {{#sys.query#}}"},
            },
        }),
        node("answer_llm", 1230, {
            "type": "llm", "title": "Trả lời", "desc": "",
            "model": model(0.1, 10000), "memory": memory(),  # low temperature: fewer creative additions
            "prompt_template": [{"role": "system", "text": answer_prompt}],
            # no LLM "context": it would attach the chunks as citations, shown to the customer as
            # "Tham khảo: <file>.md"; the text comes in through the van_ban node instead
            "context": {"enabled": False, "variable_selector": []},
            "variables": [], "vision": {"enabled": False},
        }),
        # streamed straight from the answer LLM; keeping invented facts out is the answer prompt's job
        node("answer", 1530, {"type": "answer", "title": "Trả lời khách", "desc": "Chữ hiện dần (streaming)",
                              "answer": "{{#answer_llm.text#}}", "variables": []}),
        node("ghi_nho", 1830, {
            "type": "code", "title": "Ghi nhớ mã gói vừa nêu", "desc": "Lấy mã gói từ các link trong câu trả lời",
            "code_language": "python3", "code": REMEMBER_CODE,
            "variables": [{"variable": "text", "value_selector": ["answer_llm", "text"]},
                          {"variable": "previous", "value_selector": ["conversation", "ma_goi_truoc"]},
                          {"variable": "lookup", "value_selector": ["tra_cuu", "text"]}],
            "outputs": {"ids": {"type": "string", "children": None}},
        }),
        node("luu", 2130, {
            "type": "assigner", "version": "2", "title": "Lưu vào hội thoại", "desc": "",
            "items": [{"variable_selector": ["conversation", "ma_goi_truoc"], "input_type": "variable",
                       "operation": "over-write", "write_mode": "over-write", "value": ["ghi_nho", "ids"]},
                      {"variable_selector": ["conversation", "nhu_cau"], "input_type": "variable",
                       "operation": "over-write", "write_mode": "over-write", "value": ["gop", "nhu_cau"]}],
        }),
    ]
    edges = [edge("start", "pick", "start", "llm"), edge("pick", "gop", "llm", "code"),
             edge("gop", "tra_cuu", "code", "tool"),
             edge("tra_cuu", "answer_llm", "tool", "llm"), edge("answer_llm", "answer", "llm", "answer"),
             edge("answer", "ghi_nho", "answer", "code"),
             edge("ghi_nho", "luu", "code", "assigner")]
    if REGULATIONS:  # runs alongside the package lookup (after the pick step); the answer LLM waits for both
        nodes.append({**node("quy_dinh", 930, {
            "type": "knowledge-retrieval", "title": "Tìm văn bản quy định",
            "desc": "Thông tư / quy định khám sức khỏe (thư mục luu_tru/tai_lieu/)",
            "query_variable_selector": ["cau_hoi_qd", "query"], "dataset_ids": [REGULATIONS],
            "retrieval_mode": "multiple",
            "multiple_retrieval_config": {
                "top_k": 8, "score_threshold": None, "reranking_enable": False, "reranking_mode": "weighted_score",
                "weights": {"weight_type": "customized",
                            "vector_setting": {"vector_weight": 0.7, "embedding_provider_name": EMBEDDING_PROVIDER,
                                               "embedding_model_name": EMBEDDING},
                            "keyword_setting": {"keyword_weight": 0.3}},
            },
            "metadata_filtering_mode": "disabled",
        }), "position": {"x": 930, "y": 460}, "positionAbsolute": {"x": 930, "y": 460}})
        nodes.append({**node("cau_hoi_qd", 630, {
            "type": "code", "title": "Câu hỏi tìm văn bản", "desc": "Câu hỏi về quy định, viết đủ ý theo hội thoại",
            "code_language": "python3", "code": QUERY_CODE,
            "variables": [{"variable": "text", "value_selector": ["pick", "text"]},
                          {"variable": "query", "value_selector": ["sys", "query"]}],
            "outputs": {"query": {"type": "string", "children": None}},
        }), "position": {"x": 630, "y": 460}, "positionAbsolute": {"x": 630, "y": 460}})
        nodes.append({**node("van_ban", 1080, {
            "type": "code", "title": "Ghép văn bản quy định", "desc": "Nội dung các đoạn tìm được, đưa vào câu lệnh trả lời",
            "code_language": "python3", "code": KB_TEXT_CODE,
            "variables": [{"variable": "kb", "value_selector": ["quy_dinh", "result"]}],
            "outputs": {"text": {"type": "string", "children": None}},
        }), "position": {"x": 1080, "y": 640}, "positionAbsolute": {"x": 1080, "y": 640}})
        edges += [edge("pick", "cau_hoi_qd", "llm", "code"), edge("cau_hoi_qd", "quy_dinh", "code", "knowledge-retrieval"),
                  edge("quy_dinh", "van_ban", "knowledge-retrieval", "code"), edge("van_ban", "answer_llm", "code", "llm")]
    dsl = {
        "version": "0.3.1", "kind": "app",
        "app": {"name": "Tư vấn gói khám BookingCare (Chatflow)", "mode": "advanced-chat", "icon": "🩺",
                "icon_background": "#E0F2FE", "use_icon_as_answer_icon": False,
                "description": "Hiểu nhu cầu, tra dữ liệu gói/cơ sở theo mã qua Catalog API rồi trả lời."},
        "dependencies": [],
        "workflow": {
            "conversation_variables": [{"id": "6d1f8a52-3c1e-4b7e-9d0a-5f2b8c4e1a01", "name": "ma_goi_truoc",
                                        "selector": ["conversation", "ma_goi_truoc"], "value": "",
                                        "value_type": "string",
                                        "description": "Mã các gói trong câu trả lời gần nhất, theo thứ tự"},
                                       {"id": "0b7c4d2e-8f1a-4c6b-a3e5-9d2f7b1c6e48", "name": "nhu_cau",
                                        "selector": ["conversation", "nhu_cau"], "value": "",
                                        "value_type": "string",
                                        "description": "Nhu cầu đã gộp qua các lượt (JSON), xem bot/gop_nhu_cau.py"}],
            "environment_variables": [],
            "features": {
                "opening_statement": "Xin chào! Mình có thể giúp bạn tìm gói khám sức khỏe phù hợp tại BookingCare. "
                                     "Bạn quan tâm gói nào?",
                # "Khám sức khỏe lái xe" and "Khám sức khỏe đi làm" open their own bots
                # (chat_frontend/chat.html, CHUYEN_BOT); keep these two labels in step with it.
                "suggested_questions": ["Khám sức khỏe lái xe", "Khám sức khỏe đi làm",
                                        "Khám lấy giấy đi học, visa,...", "Khám tổng quát",
                                        "Khám sức khỏe doanh nghiệp"],
                "suggested_questions_after_answer": {"enabled": False}, "retriever_resource": {"enabled": False},
                "sensitive_word_avoidance": {"enabled": False}, "speech_to_text": {"enabled": False},
                "text_to_speech": {"enabled": False, "language": "", "voice": ""}, "file_upload": {},
            },
            "graph": {"nodes": nodes, "edges": edges, "viewport": {"x": 0, "y": 0, "zoom": 0.8}},
        },
    }
    out = os.path.join(DATA, "chatflow.yml")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(dsl, f, ensure_ascii=False, indent=1)
    print("wrote", out)


if __name__ == "__main__":
    main()
