"""Work / school / visa check-up bot ("Trợ lý khám sức khỏe đi làm, đi học, visa"): its data and the lookup behind
POST /giay_kham. Built on the driving-licence bot (lai_xe.py, lai_xe_chon.py), whose helpers it reuses.

The bot's chatflow (he_thong/scripts/build_chatflow_giay_kham.py) sends what it understood of the customer (the JSON
of its "Gộp nhu cầu" step) and gets back the blocks its answer step reads. All data comes from du_lieu/:
  dat_lich    bookable packages (goi/goi.csv, muc_dich di_lam_di_hoc / visa / work_permit, hien_thi 1)
  tham_khao   reference packages (giay_kham/goi_tham_khao.csv, the same columns as lai_xe/goi_tham_khao.csv;
              chi_dung_cho says which document): no booking button
  quy_dinh    general notes per document (kien_thuc/giay_to/<loai>.md) and the exam list of Mẫu số 03
              (kien_thuc/doanh_nghiep/danh_muc_tt25.md), one item per section
  luu_y_chung the general "before you go" notes of the reference sheet (its "GIẤY TỜ:" notes), per document
Every package item starts with the header line lai_xe_chon.parse() reads:
  [DAT_LICH] ma=5499 | gia=500000 | tinh=Thành phố Hồ Chí Minh | dia_chi=...
Packages are filtered by document and province here, by age, country, price in giay_kham_chon.py (which orders them).
Standard library only.
"""
import json
import os
import re
import threading

import lai_xe
from giay_kham_chon import main as chon
from lai_xe import (DATA_DIR, GHI_CHU_NOI_BO, SEPARATOR, TIN_CAY, bo_nguon, danh_muc_goi, header, ma_sdt, money, norm,
                    nut_sdt, rows, section, tach_luu_y)

UTM_SOURCE = "AI_giaykham"  # every bookingcare.vn link this bot gives (tracking, separate from the other bots)
# the customer's document (giay_kham_chon.LOAI) -> muc_dich in goi.csv / chi_dung_cho in giay_kham/goi_tham_khao.csv
DU_LIEU = {"di_lam": "di_lam_di_hoc", "di_hoc": "di_lam_di_hoc", "visa": "visa", "work_permit": "work_permit"}
TEN_DU_LIEU = {"di_lam_di_hoc": "đi làm – đi học", "visa": "visa", "work_permit": "Work Permit (người nước ngoài làm việc tại Việt Nam)"}
THAM_KHAO = ("giay_kham", "goi_tham_khao.csv")
MD = {"di_lam_di_hoc": ("kien_thuc", "giay_to", "di_lam_di_hoc.md"), "visa": ("kien_thuc", "giay_to", "visa.md"),
      "work_permit": ("kien_thuc", "giay_to", "work_permit.md")}
DANH_MUC_TT25 = ("kien_thuc", "doanh_nghiep", "danh_muc_tt25.md")
SOURCES = [("goi", "goi.csv"), ("goi", "danh_muc.csv"), ("co_so", "co_so.csv"), THAM_KHAO, DANH_MUC_TT25, *MD.values()]
TOP_QUY_DINH = 6


def utm(url):
    if "bookingcare.vn" not in url or "utm_source=" in url:
        return url
    base, frag = (url.split("#", 1) + [""])[:2]
    return base + ("&" if "?" in base else "?") + f"utm_source={UTM_SOURCE}" + (f"#{frag}" if frag else "")


def read(*path):
    p = os.path.join(DATA_DIR, *path)
    return open(p, encoding="utf-8").read() if os.path.exists(p) else ""


def dat_lich():
    """Bookable packages of the three documents: one item each."""
    danh_muc = danh_muc_goi()
    fac = {r["ma_co_so"]: r for r in rows("co_so", "co_so.csv")}
    out = []
    for g in rows("goi", "goi.csv"):
        loai = [m for m in g["muc_dich"].split("|") if m in TEN_DU_LIEU]
        if not loai or g["hien_thi"] == "0" or g["ma_co_so"] not in fac:
            continue
        f = fac[g["ma_co_so"]]
        tinh = g["tinh"] or f["tinh"]
        md = read("goi", "noi_dung", f"{g['ma_goi']}.md")
        gia = int(g["gia_tu"] or 0)
        price = money(gia) + (f" – {money(g['gia_den'])}" if g["gia_den"] else "") if gia else "liên hệ"
        lead = f"https://bookingcare.vn/tu-van-nhanh?entityName=clinic&entityId={g['ma_goi']}"
        button = f'<button data-variant="primary" data-link="{utm(lead)}">Đặt lịch gói này</button>'
        lines = [header("DAT_LICH", ma=g["ma_goi"], gia=gia, tinh=tinh, dia_chi=f["dia_chi"]),
                 f"Gói khám sức khỏe {TEN_DU_LIEU[loai[0]]} ĐẶT LỊCH ĐƯỢC qua BookingCare",
                 f"Tên gói: {g['ten']}", f"Nơi khám: {f['ten']}", f"Địa chỉ: {f['dia_chi']}",
                 f"Tỉnh/thành: {tinh}", f"Giá: {price}"]
        if g.get("gioi_tinh") in ("nam", "nu"):
            lines.append(f"Dành cho: {'nam' if g['gioi_tinh'] == 'nam' else 'nữ'}")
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
        out.append({"loai": "dat_lich", "giay": set(loai), "tinh": tinh, "text": "\n".join(lines)})
    return out


def tham_khao(sdt):
    """Reference packages (facilities BookingCare does not partner with): one item each; their phone numbers go into
    sdt, the items get the button that reveals them. Also the sheet's shared notes per document."""
    out, chung = [], {}
    if not os.path.exists(os.path.join(DATA_DIR, *THAM_KHAO)):
        return out, {}
    for r in rows(*THAM_KHAO):
        giay = (r.get("chi_dung_cho") or "").strip()
        if giay not in TEN_DU_LIEU or not (r.get("ma") or "").strip():
            continue
        r = {k: bo_nguon(v) if k not in ("link_nguon", "nguon_gia") else (v or "") for k, v in r.items()}
        gia = int(r.get("gia_tu") or 0)
        if gia:
            price = money(gia) + (f" – {money(r['gia_den'])}" if r.get("gia_den") else "")
            ghi = (r.get("gia_ghi") or "").strip()
            price += f" ({ghi})" if ghi and len(ghi) <= 120 else f"\nChi tiết giá: {ghi}" if ghi else ""
        else:
            price = "chưa có giá (khách gọi cơ sở để hỏi)"
        rieng, ch = tach_luu_y(r.get("luu_y"))
        if ch:
            chung.setdefault(giay, []).append(ch)
        gio = r.get("gio_lam_viec") or ""
        gio = "" if "chưa có" in gio.lower() else gio
        tc = r.get("do_tin_cay") or "thap"
        theo_gt = {k: int(r[k]) for k in ("gia_nam", "gia_nu") if (r.get(k) or "").strip().isdigit()}
        lines = [header("THAM_KHAO", ma=r["ma"], gia=gia, tinh=r["tinh"], tin_cay=tc, **theo_gt,
                        dia_chi=" ".join((r.get("dia_chi") or "").split())),
                 f"Nơi khám sức khỏe {TEN_DU_LIEU[giay]} để THAM KHẢO (không có nút đặt lịch)",
                 f"Tên gói: {r.get('ten_goi', '')}", f"Nơi khám: {r.get('co_so', '')}", f"Địa chỉ: {r.get('dia_chi', '')}",
                 f"Tỉnh/thành: {r['tinh']}", f"Giá tham khảo: {price}",
                 f"Đối tượng: {r.get('doi_tuong', '')}", f"Danh mục khám: {r.get('danh_muc', '')}"]
        if rieng:
            lines.append(f"Lưu ý riêng của cơ sở: {rieng}")
        if r.get("thoi_gian_kham"):
            lines.append(f"Thời gian khám: {r['thoi_gian_kham']}")
        if gio:
            lines.append(f"Giờ làm việc: {gio}")
        if r.get("dien_thoai"):
            ma = ma_sdt("giay_kham:" + r["ma"])
            sdt[ma] = {"loai": "tham_khao", "co_so": r.get("co_so", ""), "ten_goi": r.get("ten_goi", ""),
                       "tinh": r["tinh"], "dien_thoai": r["dien_thoai"]}
            lines.append(f"Nút xem số điện thoại của cơ sở (chép NGUYÊN dòng này): {nut_sdt(ma)}")
        if r.get("ghi_chu") and not GHI_CHU_NOI_BO.search(r["ghi_chu"]):
            lines.append(f"Ghi chú: {r['ghi_chu']}")
        lines.append(f"Độ tin cậy của thông tin: {TIN_CAY.get(tc, TIN_CAY['thap'])}")
        out.append({"loai": "tham_khao", "giay": {giay}, "tinh": r["tinh"], "text": "\n".join(lines)})
    # the most common wording of the shared notes of each document
    return out, {g: max(set(v), key=v.count) for g, v in chung.items()}


def quy_dinh(chung):
    out = []
    for giay, path in MD.items():
        md = re.sub(r"(?s)^---.*?---\s*", "", read(*path))
        for part in re.split(r"(?m)^## ", md)[1:]:
            title, body = (part.split("\n", 1) + [""])[:2]
            if body.strip():
                out.append({"loai": "quy_dinh", "giay": {giay}, "tinh": "",
                            "text": f"[QUY_DINH] Khám sức khỏe {TEN_DU_LIEU[giay]} – {title.strip()}\n{body.strip()}"})
    tt25 = re.sub(r"(?s)^---.*?---\s*|<!--.*?-->", "", read(*DANH_MUC_TT25)).strip()
    if tt25:
        out.append({"loai": "quy_dinh", "giay": {"di_lam_di_hoc"}, "tinh": "",
                    "text": "[QUY_DINH] Khám sức khỏe đi làm – đi học – Danh mục khám bắt buộc cho người từ đủ 18 tuổi "
                            "(Mẫu số 03 Phụ lục XXIV, Thông tư 25/2026/TT-BYT)\n" + tt25})
    for giay, text in chung.items():
        out.append({"loai": "luu_y_chung", "giay": {giay}, "tinh": "",
                    "text": f"[LUU_Y_CHUNG] Khám sức khỏe {TEN_DU_LIEU[giay]} – Lưu ý chung khi đi khám\n{text}"})
    return out


class Items(lai_xe.Items):
    """Every item: {"loai", "giay" (set of documents), "tinh", "text"} plus a BM25 index over the regulation items."""

    def __init__(self):  # not super().__init__(), which builds the lái xe items: only bm25() is reused
        self.sdt = {}
        ref, chung = tham_khao(self.sdt)
        self.items = dat_lich() + ref + quy_dinh(chung)
        self.index([it for it in self.items if it["loai"] == "quy_dinh"])

    def index(self, qd):
        import math
        self.qd, self.toks = qd, [norm(it["text"]) for it in qd]
        self.avg = sum(map(len, self.toks)) / max(len(self.toks), 1)
        df = {}
        for t in self.toks:
            for w in set(t):
                df[w] = df.get(w, 0) + 1
        n = len(self.toks)
        self.idf = {w: math.log(1 + (n - c + 0.5) / (c + 0.5)) for w, c in df.items()}

    def where(self, loai, giay=None, tinh=None):
        return [{"content": it["text"]} for it in self.items if it["loai"] in loai and (giay is None or giay & it["giay"])
                and (tinh is None or tinh_key(it["tinh"]) == tinh_key(tinh))]

    def bm25_giay(self, query, giay):
        """The regulation items of the documents in giay (all when None) that best match query."""
        keep = [it["text"] for it in self.qd if giay is None or giay & it["giay"]]
        return [r for r in self.bm25(query, k=TOP_QUY_DINH * 3) if r["content"] in keep][:TOP_QUY_DINH]


def tinh_key(t):
    """Province name without "Thành phố" / "Tỉnh" and diacritics: "TP.HCM", "Sài Gòn" -> "ho chi minh"."""
    w = " ".join(norm(t))
    w = re.sub(r"^(thanh pho|tp|tinh) ", "", w)
    return "ho chi minh" if w in ("hcm", "tp hcm", "sai gon", "ho chi minh", "tphcm") else w


_state = {"sig": None, "items": None, "lock": threading.Lock()}


def items():
    sig = tuple(os.path.getmtime(p) if os.path.exists(p) else 0 for p in (os.path.join(DATA_DIR, *s) for s in SOURCES))
    with _state["lock"]:
        if sig != _state["sig"]:
            _state["items"], _state["sig"] = Items(), sig
        return _state["items"]


def tra_cuu(yeu_cau):
    """yeu_cau: the "Gộp nhu cầu" step's JSON (nhu_cau, tinh, loai_giay, q_co_so, q_quy_dinh, tim_noi_kham, noi_khac,
    da_neu, muon_dat_lich, hoi_thoi_gian, hoi_danh_muc, doi_nhu_cau). Returns {"noi_kham", "quy_dinh", "da_neu", "form"}."""
    y = json.loads(yeu_cau) if isinstance(yeu_cau, str) else (yeu_cau or {})
    db = items()
    tinh = y.get("tinh") or ""
    loai = y.get("loai_giay") or "di_lam"  # the panel no longer asks: đi làm / đi học share one list
    giay = {DU_LIEU[loai]} if loai in DU_LIEU else None
    q_co_so = (y.get("q_co_so") or "").strip()
    dat, tg, dm = (str(y.get(k, "false")).lower() == "true" for k in ("muon_dat_lich", "hoi_thoi_gian", "hoi_danh_muc"))
    o_tinh = (lambda loai_: db.where({loai_}, giay, tinh)) if tinh and tinh != "khác" else (lambda loai_: [])
    return chon(
        nhu_cau=y.get("nhu_cau") or "{}", tim_noi_kham=str(y.get("tim_noi_kham", "false")),
        dat_lich=o_tinh("dat_lich") if giay else [], tham_khao=o_tinh("tham_khao") if giay else [],
        theo_ten=db.where({"dat_lich", "tham_khao"}, giay) if q_co_so else [],
        quy_dinh=db.bm25_giay(y.get("q_quy_dinh") or "", giay),
        luu_y_chung=db.where({"luu_y_chung"}, giay) if giay else [],
        da_neu_truoc=y.get("da_neu") or "", noi_khac=str(y.get("noi_khac", "false")),
        muon_dat_lich=dat, hoi_thoi_gian=tg, hoi_danh_muc=dm,
        doi_nhu_cau=str(y.get("doi_nhu_cau", "false")).lower() == "true",
        tat_ca=db.where({"dat_lich", "tham_khao"}) if dat or tg or dm else [],
        co_du_lieu=bool(db.qd))
