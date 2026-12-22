"""Driving-licence check-up bot ("Trợ lý khám sức khỏe lái xe"): its data and the lookup behind POST /lai_xe.

The bot's chatflow (he_thong/scripts/build_chatflow_lai_xe.py) sends what it understood of the customer (the JSON
of its "Gộp nhu cầu" step) and gets back the two blocks its answer step reads. All data comes from du_lieu/:
  dat_lich    bookable packages (goi/goi.csv, muc_dich lai_xe, hien_thi 1): booking button
  tham_khao   reference packages (lai_xe/goi_tham_khao.csv): no booking button
  danh_sach   facilities the Department of Health lists (lai_xe/co_so_duoc_kham.csv), one item per facility
  quy_dinh    general notes and Thông tư 36 Q&A (kien_thuc/giay_to/lai_xe.md), one item per section / question
  luu_y_chung the general "before you go" notes shared by the reference sheet
Every package item starts with a header line lai_xe_chon.py reads:
  [DAT_LICH] ma=4484 | gia=350000 | tinh=Hà Nội | dia_chi=...
Packages are filtered by province here, by licence class and price in lai_xe_chon.py (which orders them); regulations
are ranked by BM25 on words without diacritics. Data is read again whenever a file it comes from changes.
Standard library only.
"""
import csv
import hashlib
import json
import math
import os
import re
import threading
import unicodedata
from html import escape
from urllib.parse import quote

from lai_xe_chon import main as chon

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
DATA_DIR = os.environ.get("DATA_DIR", os.path.join(ROOT, "du_lieu"))
UTM_SOURCE = "AI_laixe"  # every bookingcare.vn link this bot gives (tracking, separate from the package bot)
SEPARATOR = "\n#####\n"  # item boundary inside a document (one facility, one section or one question)
SOURCES = [("goi", "goi.csv"), ("goi", "danh_muc.csv"), ("co_so", "co_so.csv"), ("lai_xe", "goi_tham_khao.csv"),
           ("lai_xe", "co_so_duoc_kham.csv"), ("kien_thuc", "giay_to", "lai_xe.md")]
TOP_QUY_DINH = 6  # regulation items passed to the answer step
# Phone numbers of places that cannot be booked through BookingCare are not given to the bot: it shows a
# "Xem số điện thoại" button instead, linking GET <PUBLIC_URL>/sdt?ma=...: the lái xe page's script takes the link off
# the button, and a click fetches the number (app.py logs it) and shows it in place; opened without the script, the
# link logs the click and redirects to tel:. PUBLIC_URL is where browsers reach this API.
PUBLIC_URL = os.environ.get("PUBLIC_URL", "https://goikham-catalog.dev.bookingcare.vn").rstrip("/")


def ma_sdt(key):
    """Short stable id for a place's phone: no internal code (TK001) in the link the customer sees."""
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:10]


def nut_sdt(ma):
    return (f'<button data-variant="secondary" data-link="{escape(PUBLIC_URL + "/sdt?ma=" + quote(ma), quote=True)}">'
            "Xem số điện thoại</button>")


def rows(*path):
    return list(csv.DictReader(open(os.path.join(DATA_DIR, *path), encoding="utf-8-sig")))


def money(v):
    return f"{int(v):,}".replace(",", ".") + "đ"


def utm(url):
    if "bookingcare.vn" not in url or "utm_source=" in url:
        return url
    base, frag = (url.split("#", 1) + [""])[:2]
    return base + ("&" if "?" in base else "?") + f"utm_source={UTM_SOURCE}" + (f"#{frag}" if frag else "")


def section(md, title):
    m = re.search(rf"(?ms)^## {re.escape(title)}\s*\n(.*?)(?=^## |\Z)", md)
    return re.sub(r"\n{3,}", "\n\n", m.group(1)).strip() if m else ""


def header(kind, **fields):
    return f"[{kind}] " + " | ".join(f"{k}={v}" for k, v in fields.items())


def danh_muc_goi():
    """ma_goi -> its exam items on one line, by group: "Khám lâm sàng: Khám mắt; ... | Xét nghiệm: ..."."""
    goi = {}
    for r in sorted(rows("goi", "danh_muc.csv"), key=lambda r: int(r["thu_tu"] or 0)):
        goi.setdefault(r["ma_goi"], {}).setdefault(r["nhom"], []).append(r["hang_muc"].strip())
    return {ma: " | ".join(f"{nhom}: {'; '.join(muc)}" for nhom, muc in nhoms.items()) for ma, nhoms in goi.items()}


def dat_lich():
    """Bookable packages: one document each."""
    danh_muc = danh_muc_goi()
    fac = {r["ma_co_so"]: r for r in rows("co_so", "co_so.csv")}
    docs = []
    for g in rows("goi", "goi.csv"):
        if g["muc_dich"] != "lai_xe" or g["hien_thi"] == "0" or g["ma_co_so"] not in fac:
            continue
        f = fac[g["ma_co_so"]]
        tinh = g["tinh"] or f["tinh"]
        md_path = os.path.join(DATA_DIR, "goi", "noi_dung", f"{g['ma_goi']}.md")
        md = open(md_path, encoding="utf-8").read() if os.path.exists(md_path) else ""
        gia = int(g["gia_tu"] or 0)
        price = money(gia) + (f" – {money(g['gia_den'])}" if g["gia_den"] else "") if gia else "liên hệ"
        # the same lead form as the package bot (app.py LEAD_LINK), not the package's detail page
        lead = f"https://bookingcare.vn/tu-van-nhanh?entityName=clinic&entityId={g['ma_goi']}"
        button = f'<button data-variant="primary" data-link="{utm(lead)}">Đặt lịch gói này</button>'
        lines = [header("DAT_LICH", ma=g["ma_goi"], gia=gia, tinh=tinh, dia_chi=f["dia_chi"]),
                 "Gói khám sức khỏe lái xe ĐẶT LỊCH ĐƯỢC qua BookingCare",
                 f"Tên gói: {g['ten']}", f"Nơi khám: {f['ten']}", f"Địa chỉ: {f['dia_chi']}",
                 f"Tỉnh/thành: {tinh}", f"Giá: {price}"]
        if danh_muc.get(g["ma_goi"]):
            lines.append(f"Danh mục khám: {danh_muc[g['ma_goi']]}")
        if g.get("thoi_gian_tra_ket_qua"):
            lines.append(f"Thời gian khám: {g['thoi_gian_tra_ket_qua']}")
        for title, label in (("Giới thiệu", "Giới thiệu"), ("Chuẩn bị trước khi khám", "Chuẩn bị trước khi khám"),
                             ("Lưu ý giấy tờ", "Lưu ý giấy tờ của gói")):
            text = section(md, title)
            if text:
                lines.append(f"{label}:\n{text}")
        lines.append(f"Nút đặt lịch (chép NGUYÊN dòng này): {button}")
        docs.append({"name": f"dat_lich__{g['ma_goi']}", "text": "\n".join(lines),
                     "meta": {"loai": "dat_lich", "tinh": tinh, "gia": gia}})
    return docs


def bo_nguon(text):
    """Drop the sheet's source remarks such as "(theo Medpro)", "(nguồn: web cơ sở)": customers never see them."""
    return re.sub(r"\s*\((?:theo|nguồn)\b[^)]*\)", "", text or "", flags=re.I).strip()


def tach_luu_y(luu_y):
    """The sheet's notes: 'RIÊNG CƠ SỞ: ...' (this place) and 'GIẤY TỜ: ... TRƯỚC KHI KHÁM: ...' (same everywhere)."""
    luu_y = luu_y or ""
    m = re.search(r"RIÊNG CƠ SỞ:\s*(.*?)(?=GIẤY TỜ:|$)", luu_y, re.S)
    # rows written by the facility itself have no "RIÊNG CƠ SỞ:" label: everything before "GIẤY TỜ:" is theirs
    rieng = m.group(1) if m else luu_y.split("GIẤY TỜ:", 1)[0]
    rieng = re.sub(r"\s*Nguồn:.*$", "", rieng.strip(), flags=re.S).strip(" .")
    chung = luu_y[luu_y.find("GIẤY TỜ:"):].strip() if "GIẤY TỜ:" in (luu_y or "") else ""
    return rieng, chung


TIN_CAY = {"cao": "đã xác nhận", "tb": "trung bình",
           "thap": "THẤP – thông tin CHƯA ĐƯỢC XÁC NHẬN với cơ sở, khách nên gọi cơ sở kiểm tra trước khi đi"}
# remarks of the sheet's editors about how a row was checked: not for customers (the level above says it)
GHI_CHU_NOI_BO = re.compile(r"xác (thực|nhận|minh)|\bweb\b|fanpage|facebook|nguồn|lấy thông tin|tổng hợp|cần gọi", re.I)


def tham_khao(sdt):
    """Reference packages (facilities BookingCare does not partner with): one document each. Their phone numbers go
    into sdt (ma -> place), the documents get the button that reveals them."""
    docs, chung_all = [], []
    for r in rows("lai_xe", "goi_tham_khao.csv"):
        if r.get("chi_dung_cho") != "lai_xe":
            continue
        r = {k: bo_nguon(v) if k not in ("link_nguon", "nguon_gia") else v for k, v in r.items()}
        gia = int(r["gia_tu"] or 0)
        if gia:
            price = money(gia) + (f" – {money(r['gia_den'])}" if r["gia_den"] else "")
            ghi = (r.get("gia_ghi") or "").strip()
            if ghi and len(ghi) <= 120:
                price += f" ({ghi})"
            elif ghi:
                price += f"\nChi tiết giá: {ghi}"
        else:
            price = "chưa có giá (khách gọi cơ sở để hỏi)"
        rieng, chung = tach_luu_y(r["luu_y"])
        if chung:
            chung_all.append(chung)
        gio = r["gio_lam_viec"] if r["gio_lam_viec"] and "chưa có" not in r["gio_lam_viec"].lower() else ""
        tc = r.get("do_tin_cay") or "thap"
        lines = [header("THAM_KHAO", ma=r["ma"], gia=gia, tinh=r["tinh"], tin_cay=tc, dia_chi=r["dia_chi"]),
                 "Nơi khám sức khỏe lái xe để THAM KHẢO (không có nút đặt lịch)",
                 f"Tên gói: {r['ten_goi']}", f"Nơi khám: {r['co_so']}", f"Địa chỉ: {r['dia_chi']}",
                 f"Tỉnh/thành: {r['tinh']}", f"Giá tham khảo: {price}",
                 f"Đối tượng / hạng bằng: {r['doi_tuong']}", f"Danh mục khám: {r['danh_muc']}"]
        if rieng:
            lines.append(f"Lưu ý riêng của cơ sở: {rieng}")
        if r.get("thoi_gian_kham"):
            lines.append(f"Thời gian khám: {r['thoi_gian_kham']}")
        if gio:
            lines.append(f"Giờ làm việc: {gio}")
        if r["dien_thoai"]:
            ma = ma_sdt("tham_khao:" + r["ma"])
            sdt[ma] = {"loai": "tham_khao", "co_so": r["co_so"], "ten_goi": r["ten_goi"], "tinh": r["tinh"],
                       "dien_thoai": r["dien_thoai"]}
            lines.append(f"Nút xem số điện thoại của cơ sở (chép NGUYÊN dòng này): {nut_sdt(ma)}")
        if r["ghi_chu"] and not GHI_CHU_NOI_BO.search(r["ghi_chu"]):
            lines.append(f"Ghi chú: {r['ghi_chu']}")
        lines.append(f"Độ tin cậy của thông tin: {TIN_CAY.get(tc, TIN_CAY['thap'])}")
        docs.append({"name": f"tham_khao__{r['ma']}", "text": "\n".join(lines),
                     "meta": {"loai": "tham_khao", "tinh": r["tinh"], "gia": gia}})
    # the most common wording of the shared notes, for the quy_dinh document
    chung = max(set(chung_all), key=chung_all.count) if chung_all else ""
    return docs, chung


_GENERIC_CS = {"benh", "vien", "phong", "kham", "da", "khoa", "bv", "pk"}


def _find_co_so_info(ten, tinh, co_so_rows):
    words = set(norm(ten)) - _GENERIC_CS
    if not words:
        return None
    best = None
    best_score = 0
    for c in co_so_rows:
        if c.get("tinh") != tinh:
            continue
        names = [c.get("ten", "")] + [x for x in (c.get("ten_goi_khac") or "").split("|") if x]
        for nm in names:
            c_words = set(norm(nm)) - _GENERIC_CS
            if c_words and (words <= c_words or c_words <= words):
                score = len(words & c_words)
                if score > best_score:
                    best, best_score = c, score
    return best


def danh_sach(sdt):
    co_so_rows = rows("co_so", "co_so.csv")
    by_tinh = {}
    for r in rows("lai_xe", "co_so_duoc_kham.csv"):
        if r.get("chi_dung_cho") != "lai_xe":
            continue
        info = _find_co_so_info(r["ten"], r["tinh"], co_so_rows)
        dia_chi = r["dia_chi"] or (info.get("dia_chi") if info else "")
        dien_thoai = info.get("dien_thoai") if info else ""
        website = info.get("website") if info else ""
        lines = [
            header("DANH_SACH", tinh=r["tinh"]),
            f"{r['ten']} có tên trong danh sách cơ sở đủ điều kiện khám sức khỏe lái xe do Sở Y tế {r['tinh']} công bố.",
        ]
        if dia_chi:
            lines.append(f"Địa chỉ: {dia_chi}")
        if dien_thoai:
            ma = ma_sdt("danh_sach:" + norm_key(r["tinh"] + " " + r["ten"]))
            sdt[ma] = {"loai": "danh_sach", "co_so": r["ten"], "ten_goi": "", "tinh": r["tinh"], "dien_thoai": dien_thoai}
            lines.append(f"Nút xem số điện thoại (chép NGUYÊN dòng này): {nut_sdt(ma)}")
        if website:
            lines.append(f"Website: {website}")
        if r["ghi_chu"]:
            lines.append(f"Ghi chú: {r['ghi_chu']}")
        by_tinh.setdefault(r["tinh"], []).append("\n".join(lines))
    return [{"name": "danh_sach__" + re.sub(r"\W+", "_", t), "text": SEPARATOR.join(items),
             "meta": {"loai": "danh_sach", "tinh": t, "gia": 0}} for t, items in by_tinh.items()]


def quy_dinh(chung):
    md = open(os.path.join(DATA_DIR, "kien_thuc", "giay_to", "lai_xe.md"), encoding="utf-8").read()
    chunks = []
    for part in re.split(r"(?m)^## ", md)[1:]:
        title, body = part.split("\n", 1)
        body = body.strip()
        if not body:
            continue
        if title.startswith("Hỏi đáp"):  # one chunk per question
            for qa in re.split(r"\n(?=Hỏi:)", body):
                if qa.startswith("Hỏi:"):
                    chunks.append(f"[QUY_DINH] Khám sức khỏe lái xe – hỏi đáp theo Thông tư 36/2024/TT-BYT\n{qa.strip()}")
        else:
            chunks.append(f"[QUY_DINH] Khám sức khỏe lái xe – {title.strip()}\n{body}")
    docs = [{"name": "quy_dinh", "text": SEPARATOR.join(chunks), "meta": {"loai": "quy_dinh", "tinh": "", "gia": 0}}]
    if chung:  # its own document: the chatflow fetches it whenever places are listed
        docs.append({"name": "luu_y_chung", "meta": {"loai": "luu_y_chung", "tinh": "", "gia": 0},
                     "text": "[LUU_Y_CHUNG] Khám sức khỏe lái xe – Lưu ý chung khi đi khám (giấy tờ, chuẩn bị, sau khi khám)\n"
                             + chung})
    return docs


def build_all(sdt):
    ref, chung = tham_khao(sdt)
    return dat_lich() + ref + danh_sach(sdt) + quy_dinh(chung)


def norm_key(s):
    return "_".join(norm(s))


def norm(s):
    s = unicodedata.normalize("NFD", str(s or "").lower()).replace("đ", "d")
    return re.findall(r"\w+", "".join(c for c in s if unicodedata.category(c) != "Mn"))


class Items:
    """Every item of every document: {"loai", "tinh", "gia", "text"} plus a BM25 index over the regulation items."""

    def __init__(self):
        self.items = []
        self.sdt = {}  # places without booking: ma -> {"loai", "co_so", "ten_goi", "tinh", "dien_thoai"}
        for d in build_all(self.sdt):
            for part in d["text"].split(SEPARATOR):
                self.items.append({**d["meta"], "text": part.strip()})
        self.qd = [it for it in self.items if it["loai"] in ("quy_dinh", "danh_sach")]
        self.toks = [norm(it["text"]) for it in self.qd]
        self.avg = sum(map(len, self.toks)) / max(len(self.toks), 1)
        df = {}
        for t in self.toks:
            for w in set(t):
                df[w] = df.get(w, 0) + 1
        n = len(self.toks)
        self.idf = {w: math.log(1 + (n - c + 0.5) / (c + 0.5)) for w, c in df.items()}

    def where(self, loai, tinh=None):
        return [{"content": it["text"]} for it in self.items if it["loai"] in loai and (tinh is None or it["tinh"] == tinh)]

    def bm25(self, query, k=TOP_QUY_DINH, k1=1.2, b=0.75):
        q = set(norm(query))
        scored = []
        for it, t in zip(self.qd, self.toks):
            tf = {}
            for w in t:
                if w in q:
                    tf[w] = tf.get(w, 0) + 1
            s = sum(self.idf[w] * f * (k1 + 1) / (f + k1 * (1 - b + b * len(t) / self.avg)) for w, f in tf.items())
            if s > 0:
                scored.append((s, it))
        scored.sort(key=lambda x: -x[0])
        return [{"content": it["text"]} for _, it in scored[:k]]


_state = {"sig": None, "items": None, "lock": threading.Lock()}


def items():
    sig = tuple(os.path.getmtime(p) if os.path.exists(p) else 0
                for p in (os.path.join(DATA_DIR, *s) for s in SOURCES))
    with _state["lock"]:
        if sig != _state["sig"]:
            _state["items"], _state["sig"] = Items(), sig
        return _state["items"]


def _match_co_so(q_co_so, text):
    words = set(norm(q_co_so)) - {"benh", "vien", "phong", "kham", "da", "khoa", "bv", "pk"}
    return bool(words) and words <= set(norm(text))


def tra_cuu(yeu_cau):
    """yeu_cau: the "Gộp nhu cầu" step's JSON (nhu_cau, tinh, q_co_so, q_quy_dinh, tim_noi_kham,
    noi_khac, da_neu, muon_dat_lich, hoi_thoi_gian, hoi_danh_muc, doi_nhu_cau). Returns {"noi_kham", "quy_dinh", "da_neu", "form"} for the answer step ("form": the choice
    panel shown after the answer, or "")."""
    y = json.loads(yeu_cau) if isinstance(yeu_cau, str) else (yeu_cau or {})
    db = items()
    tinh = y.get("tinh") or ""
    q_co_so = (y.get("q_co_so") or "").strip()
    if not tinh and q_co_so:
        for it in db.items:
            if it["loai"] == "danh_sach" and _match_co_so(q_co_so, it["text"].split(" có tên trong danh sách")[0]):
                tinh = it["tinh"]
                break
    dat, tg, dm = (str(y.get(k, "false")).lower() == "true" for k in ("muon_dat_lich", "hoi_thoi_gian", "hoi_danh_muc"))
    return chon(  # every package of the province: lai_xe_chon.py filters by class and price, and says which fails
        nhu_cau=y.get("nhu_cau") or "{}", tim_noi_kham=str(y.get("tim_noi_kham", "false")),
        dat_lich=db.where({"dat_lich"}, tinh), tham_khao=db.where({"tham_khao"}, tinh),
        # a facility named: every package + Sở Y tế list, lai_xe_chon.py keeps the ones whose facility name matches
        theo_ten=db.where({"dat_lich", "tham_khao", "danh_sach"}) if q_co_so else [],
        quy_dinh=db.bm25(y.get("q_quy_dinh") or ""), luu_y_chung=db.where({"luu_y_chung"}),
        da_neu_truoc=y.get("da_neu") or "", noi_khac=str(y.get("noi_khac", "false")),
        muon_dat_lich=dat, hoi_thoi_gian=tg, hoi_danh_muc=dm,
        doi_nhu_cau=str(y.get("doi_nhu_cau", "false")).lower() == "true",
        # booking / "how long does it take" / "what is examined": about the places shown before, whatever the province
        tat_ca=db.where({"dat_lich", "tham_khao"}) if dat or tg or dm else [])
