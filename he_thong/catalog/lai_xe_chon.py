"""Choosing the places of the driving-licence bot's answer (called by lai_xe.py for POST /lai_xe).

Takes the items lai_xe.py found ({"content": text}, as Dify Knowledge returned chunks) and writes the two blocks the answer step reads:
  noi_kham: the places that meet every condition chosen (province, licence class, price range; US5), bookable
            packages first, then reference places, each group sorted by (in the customer's area, how reliable the
            information is: "Cao" in the sheet first, a known price before none), otherwise in the sheet's order (not
            by price), one package per facility, at most MAX_NOI places, after the exact first sentence of the answer
            (which conditions, in which order); when nothing fits, which condition cannot be met; a reference
            place whose information is not confirmed (tin_cay=thap) carries a line telling the answer step to say so; or a line telling the answer step to ask for
            the province / to say nothing fits.
            Three questions get a block of their own instead of a list of places: the customer wants to book (only bookable
            packages, first the ones just shown), how long the check-up takes and what it includes (the "Thời gian khám" /
            "Danh mục khám" of the places just shown or named).
  quy_dinh: the regulation / notes / Department of Health list chunks.
When the general-notes item is missing (data not loaded) both blocks say LỖI TRA CỨU.
Every package item starts with a header line written by lai_xe.py:
  [DAT_LICH] ma=4484 | gia=350000 | tinh=Hà Nội | dia_chi=...
"""
import json
import re
import unicodedata

MAX_NOI = 5  # at most 5 places (US5 said 3; raised to 5 on 2026-12-29)
NHOM_TAT_CA = {1, 2, 3}
# licence classes of Thông tư 36's three groups (old classes B2, C, E... map to the group of the new ones)
HANG_NHOM = {"a1": 1, "b1": 1, "a": 2, "b": 2, "b2": 2, "c1": 3, "c": 3, "d1": 3, "d2": 3, "d": 3, "e": 3, "f": 3,
             "be": 3, "c1e": 3, "ce": 3, "d1e": 3, "d2e": 3, "de": 3, "fc": 3}
TIN_CAY = {"cao": 0, "tb": 1, "thap": 2}  # sort rank; booked packages and old chunks without the field count as "cao"


def norm(s):
    s = unicodedata.normalize("NFD", str(s or "").lower()).replace("đ", "d")
    return " ".join(re.findall(r"\w+", "".join(c for c in s if unicodedata.category(c) != "Mn")))


def parse(records):
    out = []
    for r in records or []:
        text = str((r or {}).get("content", "")).strip()
        m = re.match(r"\[(\w+)\] (.*)", text)
        if not m:
            continue
        head = dict(kv.split("=", 1) for kv in m.group(2).split(" | ") if "=" in kv)
        out.append({"loai": m.group(1), "ma": head.get("ma", ""), "gia": int(head.get("gia") or 0),
                    "tinh": head.get("tinh", ""), "dia_chi": head.get("dia_chi", ""),
                    "tin_cay": head.get("tin_cay", "cao"), "head": head,
                    "text": text.split("\n", 1)[1] if "\n" in text else ""})
    return out


def ten_noi(it):
    """The facility of a package (normalized "Nơi khám"), so one facility takes one of the MAX_NOI places."""
    m = re.search(r"Nơi khám: (.*)", it["text"])
    return norm(m.group(1)) if m else it["ma"]


def mot_goi_moi_noi(items, bo_noi=()):
    """The first package of each facility, leaving out the facilities in bo_noi."""
    seen, out = set(bo_noi), []
    for it in items:
        if ten_noi(it) not in seen:
            seen.add(ten_noi(it))
            out.append(it)
    return out


def unique(items):
    seen, out = set(), []
    for it in items:
        if it["ma"] not in seen:
            seen.add(it["ma"])
            out.append(it)
    return out


def money(v):
    return f"{int(v):,}".replace(",", ".") + "đ"


def nhom_goi(text):
    """The groups (1, 2, 3 of Thông tư 36) a reference package states in its "Đối tượng / hạng bằng" line; empty when
    it does not say (such packages are left out when the customer chose a licence class)."""
    m = re.search(r"Đối tượng / hạng bằng: (.*?)(?=\nDanh mục khám:|$)", text, re.S)
    t = " " + " ".join(norm(m.group(1) if m else "").split()) + " "
    if re.search(r" (ca 3 nhom|cac hang|tat ca (cac )?hang|moi hang) ", t):
        return set(NHOM_TAT_CA)
    khong = {int(n) for n in re.findall(r"khong kham nhom (\d)", t)}
    nhom = {int(n) for n in re.findall(r"nhom (\d)", t) if n in "123"} - khong
    if not nhom:  # only classes named ("hạng A, B", "xe máy (A1, A)")
        nhom = {HANG_NHOM[w] for w in t.split() if w in HANG_NHOM}
    return nhom


def nhom_can(hang):
    """The groups that serve the licence class the customer asked for ("B", "xe máy", "hành nghề"); empty: no condition."""
    t = norm(hang)
    if not t:
        return set()
    if "hanh nghe" in t or "xe tai" in t or "xe khach" in t:
        return {3}
    if "xe may" in t or "mo to" in t:
        return {1, 2}
    if "o to" in t:
        return {2}
    return {HANG_NHOM[w] for w in t.replace("bang", " ").replace("hang", " ").split() if w in HANG_NHOM}


def ten_hang(hang):
    t = norm(hang)
    if "hanh nghe" in t:
        return "lái xe hành nghề"
    if "xe may" in t:
        return "bằng xe máy"
    if "o to" in t and not re.search(r"\b[a-f]\d?\b", t):
        return "bằng B"
    return "bằng " + hang.upper().replace("BẰNG ", "").replace("HẠNG ", "").strip()


def khoang_gia(lo, hi):
    if lo and hi:
        return f"từ {money(lo)} đến {money(hi)}"
    return f"từ {money(lo)} trở lên" if lo else f"dưới {money(hi)}" if hi else ""


def dong(it, nhan):
    """The value of an item's "<nhan>: ..." line, or ""."""
    m = re.search(rf"^{nhan}: (.*)", it["text"], re.M)
    return m.group(1).strip() if m else ""


def nut(it):
    m = re.search(r"<button.*?</button>", it["text"])
    return m.group(0) if m else ""


def khoi_dat_lich(goi, ghi_chu):
    """NƠI KHÁM when the customer wants to book: the packages with their booking buttons and nothing else."""
    if not goi:
        return ghi_chu + "ĐẶT LỊCH – KHÔNG CÓ GÓI ĐẶT LỊCH ĐƯỢC: theo mục 7."
    return (ghi_chu + f"ĐẶT LỊCH: khách muốn đặt lịch. Đưa đúng {len(goi)} gói dưới đây theo mục 7.\n\n" + "\n\n".join(
        f"--- {i}.\nTên gói: {dong(x, 'Tên gói')}\nNơi khám: {dong(x, 'Nơi khám')}\nĐịa chỉ: {x['dia_chi']}\n"
        f"Giá: {dong(x, 'Giá')}\nNút đặt lịch (chép NGUYÊN dòng này): {nut(x)}" for i, x in enumerate(goi, 1)))


def khoi_thoi_gian(hoi, them):
    """NƠI KHÁM when the customer asks how long it takes. hoi: the places asked about; them: other places with a known
    time, given when none of the first has one."""
    def dong_noi(x):
        chua_xn = " (THÔNG TIN CHƯA ĐƯỢC XÁC NHẬN)" if x["tin_cay"] == "thap" else ""
        return f"- {dong(x, 'Nơi khám')} ({x['tinh']}): {dong(x, 'Thời gian khám') or 'CHƯA CÓ thông tin thời gian khám'}{chua_xn}"
    out = ["THỜI GIAN KHÁM: khách hỏi khám mất bao lâu. Trả lời theo mục 9."]
    if hoi:
        out += ["Nơi khách đang hỏi:"] + [dong_noi(x) for x in hoi]
    if them:
        out += ["Nơi khác đã có thông tin thời gian khám:"] + [dong_noi(x) for x in them]
    return "\n".join(out)


def khoi_danh_muc(hoi):
    """NƠI KHÁM when the customer asks what the check-up includes: the exam items of the places asked about."""
    out = ["DANH MỤC KHÁM: khách hỏi gói khám gồm những gì. Trả lời theo mục 10."]
    for i, x in enumerate(hoi, 1):
        m = re.search(r"^Danh mục khám: (.*?)(?=\n(?:Lưu ý riêng của cơ sở|Thời gian khám|Giờ làm việc|Giới thiệu|Chuẩn bị "
                      r"trước khi khám|Lưu ý giấy tờ của gói|Nút |Ghi chú|Độ tin cậy)|\Z)", x["text"], re.M | re.S)
        out.append(f"--- {i}. {dong(x, 'Tên gói')} – {dong(x, 'Nơi khám')}"
                   + (" (THÔNG TIN CHƯA ĐƯỢC XÁC NHẬN)" if x["tin_cay"] == "thap" else "")
                   + f"\n{m.group(1).strip() if m and m.group(1).strip() else 'CHƯA CÓ danh mục khám'}")
    return "\n".join(out)


def main(nhu_cau: str, tim_noi_kham: str, dat_lich: list, tham_khao: list, theo_ten: list, quy_dinh: list,
         luu_y_chung: list, da_neu_truoc: str = "", noi_khac: str = "false",
         muon_dat_lich: bool = False, hoi_thoi_gian: bool = False, hoi_danh_muc: bool = False,
         doi_nhu_cau: bool = False, tat_ca: list = ()) -> dict:
    """dat_lich / tham_khao: every package of the province (any price); theo_ten: every package (a facility named);
    tat_ca: every package, to look up the ones shown before (da_neu_truoc) when booking or asking how long it takes / what is examined."""
    if not luu_y_chung:
        # the general-notes item is always there, so its absence means the data did not load: say so instead of
        # telling the customer we have no information
        return {"noi_kham": "LỖI TRA CỨU: theo mục 0.", "quy_dinh": "LỖI TRA CỨU: theo mục 0.", "da_neu": da_neu_truoc or "",
                "form": ""}
    nhu = json.loads(nhu_cau or "{}")
    tinh, kv, co_so, hang = nhu.get("tinh", ""), nhu.get("khu_vuc", ""), nhu.get("co_so", ""), nhu.get("hang_bang", "")
    lo, hi = nhu.get("gia_toi_thieu") or 0, nhu.get("gia_toi_da") or 0
    kv_n, can = norm(kv), nhom_can(hang)

    def o_khu_vuc(it):
        return bool(kv_n) and f" {kv_n} " in f" {norm(it['dia_chi'])} "

    def hop_hang(it):  # bookable packages are general driving check-ups: every class
        return not can or it["loai"] == "DAT_LICH" or bool(nhom_goi(it["text"]) & can)

    def hop_gia(it):  # a price range chosen: only packages with a known price inside it
        return not (lo or hi) or (it["gia"] and it["gia"] >= lo and (not hi or it["gia"] <= hi))

    def key(it):  # in the customer's area first (a reference place there before a bookable package elsewhere), then
        # (asked for a quick place) a known duration, bookable before reference, how reliable, a known price before none; not by price (sorted() keeps the sheet's order)
        return (not o_khu_vuc(it), hoi_thoi_gian and not dong(it, "Thời gian khám"), it["loai"] != "DAT_LICH",
                TIN_CAY.get(it["tin_cay"], 2), it["gia"] == 0)

    # a facility the customer named: the packages or Sở Y tế list whose facility name contains every word given
    named, named_ds = [], []
    if co_so:
        words = set(norm(co_so).split()) - {"benh", "vien", "phong", "kham", "da", "khoa", "bv", "pk"}
        for it in parse(theo_ten):
            if it["loai"] == "DANH_SACH":
                ten_cs = it["text"].split(" có tên trong danh sách", 1)[0]
                if words and words <= set(norm(ten_cs).split()):
                    named_ds.append(it)
            else:
                m = re.search(r"Nơi khám: (.*)", it["text"])
                if m and words and words <= set(norm(m.group(1)).split()):
                    named.append(it)

    notes, lines, chosen, form = [], [], [], ""
    shown_before = [m for m in (da_neu_truoc or "").split(",") if m]
    khac = str(noi_khac).lower() == "true"
    tat_ca = unique(parse(tat_ca))
    # the places the customer is talking about: the ones just shown, unless the conditions changed or another was named
    vua_xem = [] if co_so or doi_nhu_cau or khac else [x for m in shown_before for x in tat_ca if x["ma"] == m]
    co_tg = [x for x in tat_ca if dong(x, "Thời gian khám") and (not tinh or x["tinh"] == tinh)]
    hoi_tg = mot_goi_moi_noi(named or vua_xem)
    tim = str(tim_noi_kham).lower() == "true"
    rieng = ""  # the block of a booking / duration question, in place of the list of places
    if muon_dat_lich and not khac:
        chosen = [x for x in unique(named) or vua_xem if x["loai"] == "DAT_LICH"][:MAX_NOI]
        ghi = ""
        if not chosen and (tinh or named or named_ds):
            o_day = tinh or (named or named_ds)[0]["tinh"]
            goi = sorted((x for x in tat_ca if x["loai"] == "DAT_LICH" and x["tinh"] == o_day), key=key)
            chosen = mot_goi_moi_noi([x for x in goi if hop_gia(x)] or goi)[:MAX_NOI]
            if chosen and co_so:
                ghi += f"Khách nêu nơi khám: {co_so}. Các gói dưới đây là ở NƠI KHÁC: nói rõ điều này.\n"
            if chosen and not hop_gia(chosen[0]):
                ghi += f"Các gói dưới đây KHÔNG có giá {khoang_gia(lo, hi)} như khách muốn: nói rõ điều này.\n"
            if chosen and kv and not any(o_khu_vuc(x) for x in chosen):
                ghi += f"Các gói dưới đây KHÔNG ở {kv} mà ở khu vực khác cùng tỉnh/thành: nói rõ điều này.\n"
        if chosen or tinh or named or named_ds:
            rieng = khoi_dat_lich(chosen, ghi)
    elif hoi_thoi_gian and not khac and (named or not named_ds) and (hoi_tg or not tim):
        chosen = hoi_tg
        them = [] if any(dong(x, "Thời gian khám") for x in hoi_tg) else mot_goi_moi_noi(
            sorted(co_tg, key=key), {ten_noi(x) for x in hoi_tg})[:MAX_NOI]
        rieng = khoi_thoi_gian(hoi_tg, them)
    elif hoi_danh_muc and not khac and (named or vua_xem):  # none: the regulation says what every check-up includes
        chosen = (unique(named) or vua_xem)[:MAX_NOI]
        rieng = khoi_danh_muc(chosen)
    if rieng:
        qd = [str((r or {}).get("content", "")).strip() for r in list(quy_dinh or [])]
        codes = [x["ma"] for x in chosen]  # places not shown before replace the old list (another province, ...)
        return {"noi_kham": rieng, "quy_dinh": "\n\n".join(q for q in qd if q) or "(không tìm thấy)", "form": "",
                "da_neu": ",".join(shown_before if set(codes) <= set(shown_before) else codes)}
    if named:
        notes.append(f"Khách hỏi về cơ sở: {co_so}. Các gói của cơ sở này đứng đầu danh sách.")
    elif named_ds:
        notes.append(f"Khách hỏi về cơ sở: {co_so}. Cơ sở chỉ có trong danh sách Sở Y tế (xem [DANH_SACH] trong QUY ĐỊNH VÀ LƯU Ý), chưa có giá và gói cụ thể. Theo mục 5.")
    if not tinh and not named and not named_ds:
        noi = "CHƯA BIẾT TỈNH/THÀNH: theo mục 2 (bảng lựa chọn được thêm tự động sau câu trả lời)."
        form = FORM
    elif not tim and not named and not named_ds:
        noi = "(Lượt này khách không hỏi nơi khám: không liệt kê nơi khám.)"
    else:
        all_ = unique(parse(dat_lich) + parse(tham_khao))
        places = sorted([x for x in all_ if x["loai"] in ("DAT_LICH", "THAM_KHAO") and hop_hang(x) and hop_gia(x)], key=key)
        # a facility named and found: only its packages, not padded with other places of the province (the
        # customer asked about that one; other bookable packages would push it down and add booking buttons)
        pool = unique(named) if named and not khac else unique(named + places)
        if not (named and not khac):  # a list of places: one package per facility (a facility named: all of its own)
            pool = mot_goi_moi_noi(pool)
        if khac:  # "còn bên khác không": only facilities not shown in earlier turns
            da_thay = {ten_noi(x) for x in all_ + named if x["ma"] in shown_before}
            pool = [x for x in pool if x["ma"] not in shown_before and ten_noi(x) not in da_thay]
            notes.append("Khách hỏi nơi khác: các nơi dưới đây là nơi CHƯA nêu ở lượt trước. Các nơi đã nêu trước vẫn đúng; "
                         "không nhắc lại, không đính chính." if pool else
                         "Khách hỏi nơi khác: không còn nơi nào khác thỏa điều kiện ngoài các nơi đã nêu ở lượt trước "
                         "(theo mục 4: gợi ý khách nới điều kiện).")
        chosen = pool[:MAX_NOI]
        noi_o = "TP.HCM" if tinh == "Thành phố Hồ Chí Minh" else tinh
        dk_hang, dk_gia = (ten_hang(hang) if can else ""), khoang_gia(lo, hi)
        if kv and all_:
            notes.append(f"Khu vực khách muốn: {kv}. "
                         + ("Có nơi ngay tại khu vực này (đứng đầu)." if any(o_khu_vuc(x) for x in chosen)
                            else f"Không có nơi nào ngay tại {kv}: các nơi dưới đây cùng tỉnh/thành, nêu rõ địa chỉ."))
        if hang and not can:
            notes.append(f"Hạng bằng khách nêu: {hang}.")
        if not all_ and not named and tinh == "khác":
            # "Tỉnh khác" (choice panel or another province named): only Hà Nội and TP.HCM have places
            noi = ("TỈNH KHÁC: mình mới có thông tin nơi khám sức khỏe lái xe ở Hà Nội và TP.HCM. Nếu khách CHƯA nêu tên "
                   "tỉnh/thành cụ thể (ví dụ chỉ chọn \"Khu vực: Tỉnh khác\"): nói rõ hiện mình hỗ trợ tìm nơi khám ở Hà Nội "
                   "và TP.HCM, rồi hỏi khách đang ở tỉnh/thành nào; không đưa KHỐI LIÊN HỆ, không liệt kê nơi khám. Nếu khách "
                   "đã nêu tên tỉnh/thành" + (f" ({kv})" if kv else "") + ": nói mình chưa có thông tin nơi khám ở đó (hiện "
                   "mới có Hà Nội và TP.HCM), rồi kết thúc bằng KHỐI LIÊN HỆ.")
        elif not all_ and not named:
            noi = (f"KHÔNG CÓ NƠI KHÁM PHÙ HỢP ở {noi_o}" + (f", khu vực {kv}" if kv else "") + ". Theo mục 4.")
        elif not chosen and not khac:
            noi = "KHÔNG CÓ GÓI THỎA ĐIỀU KIỆN: " + khong_dat(all_, hop_hang, hop_gia, noi_o, dk_hang, dk_gia) + " Theo mục 4."
        elif chosen:
            for i, it in enumerate(chosen, 1):
                kind = "GÓI ĐẶT LỊCH ĐƯỢC (có nút đặt lịch)" if it["loai"] == "DAT_LICH" else "NƠI THAM KHẢO (không có nút)"
                where = ("" if not kv else " – ngay tại khu vực khách muốn" if o_khu_vuc(it)
                         else f" – KHÔNG ở {kv}, ở khu vực khác cùng tỉnh/thành (nói rõ khi giới thiệu)")
                chua_xn = (" – THÔNG TIN CHƯA ĐƯỢC XÁC NHẬN (thêm dòng lưu ý theo mục 3)"
                           if it["loai"] == "THAM_KHAO" and it["tin_cay"] == "thap" else "")
                lines.append(f"--- {i}. {kind}{where}{chua_xn}\n{it['text']}")
            # US5 criterion 5: the first sentence says the conditions ("Gói bằng B ở Hà Nội:"); bookable packages come
            # first (product decision), said only when both kinds are listed
            mo_dau = ("Gói " + (dk_hang or "khám sức khỏe lái xe") + (f" ở {noi_o}" if not named else "")
                      + (f", {dk_gia}" if dk_gia else "")
                      + (f", ưu tiên nơi ở {kv}" if kv and any(o_khu_vuc(x) for x in chosen) else "")
                      + (" (gói đặt lịch được qua BookingCare trước)" if len({x["loai"] for x in chosen}) == 2
                         and chosen[0]["loai"] == "DAT_LICH" else "")
                      + ":")
            noi = ("Các nơi dưới đây là kết quả tìm của lượt này; nơi đã nêu ở lượt trước mà không có ở đây vẫn đúng, "
                   "KHÔNG đính chính hay bảo khách bỏ qua câu trả lời trước.\n"
                   f"CÂU MỞ ĐẦU (chép NGUYÊN VĂN làm câu đầu tiên của câu trả lời): {mo_dau}\n"
                   f"Có {len(chosen)} nơi dưới đây: trình bày ĐỦ cả {len(chosen)} nơi, đúng thứ tự, không bỏ nơi nào.\n\n"
                   + "\n\n".join(lines))
        else:
            noi = "(Không còn nơi nào khác để liệt kê.)"
    # the general "before you go" notes come first, then matched Sở Y tế facility (if any), then what the question found
    ds_chunks = [f"[DANH_SACH] {x['text']}" for x in named_ds]
    qd = [str((r or {}).get("content", "")).strip() for r in list(luu_y_chung or [])] + ds_chunks + [str((r or {}).get("content", "")).strip() for r in list(quy_dinh or [])]
    qd = list(dict.fromkeys(qd))
    codes = [x["ma"] for x in chosen]
    da_neu = ",".join(dict.fromkeys((shown_before if khac else []) + codes)) if codes else (da_neu_truoc or "")
    return {"noi_kham": ("\n".join(notes) + "\n\n" if notes else "") + noi, "da_neu": da_neu,
            "quy_dinh": "\n\n".join(q for q in qd if q) or "(không tìm thấy)", "form": form}


def khong_dat(all_, hop_hang, hop_gia, noi_o, dk_hang, dk_gia):
    """Which condition no package meets, and what loosening would find (US5 criterion 8)."""
    theo_hang = [x for x in all_ if hop_hang(x)]
    theo_gia = [x for x in all_ if hop_gia(x)]
    gia_hang = sorted(x["gia"] for x in theo_hang if x["gia"])
    if dk_hang and not theo_hang:
        return (f"ở {noi_o} không có gói nào ghi rõ khám cho {dk_hang}. Gợi ý khách bỏ điều kiện hạng bằng "
                f"(có {len(theo_gia)} gói ở {noi_o}" + (f" {dk_gia}" if dk_gia else "") + ").")
    if dk_hang and theo_gia:
        return (f"ở {noi_o} có {len(theo_hang)} gói cho {dk_hang} và {len(theo_gia)} gói {dk_gia}, nhưng không gói nào "
                f"thỏa cả hai. Gói cho {dk_hang} có giá "
                + (f"từ {money(gia_hang[0])} đến {money(gia_hang[-1])}" if gia_hang else "chưa rõ")
                + ". Gợi ý khách nới khoảng giá hoặc bỏ điều kiện hạng bằng.")
    gia = sorted(x["gia"] for x in all_ if x["gia"])
    return (f"ở {noi_o} không có gói nào " + (f"cho {dk_hang} " if dk_hang else "") + f"có giá {dk_gia}. Gói "
            + (f"cho {dk_hang} " if dk_hang else "") + "ở đây có giá "
            + (f"từ {money((gia_hang or gia)[0])} đến {money((gia_hang or gia)[-1])}" if (gia_hang or gia) else "chưa rõ")
            + ". Gợi ý khách nới khoảng giá.")


# The choice panel (US5), shown in the opening message and after an answer while the province is not known: Dify's
# chat renders it as a form whose "Tìm gói" button sends the choices as the customer's next message, one line per
# field, "<field name>: <value>". Dify allows only letters, digits, "_" and "-" in a field name, so the space in
# "Khu vực" is U+FFA0 (HALFWIDTH HANGUL FILLER: a letter that shows as a blank). "Dùng vị trí của tôi" waits for US2.
SPACE = "\uffa0"
TEN_O = {k: k.replace(" ", SPACE) for k in ("Khu vực", "Nơi ở", "Hạng bằng", "Nhu cầu", "Khoảng giá", "Giá")}
FORM = """

<form data-format="text">
<label for="{Khu vực}">Khu vực (bắt buộc)</label>
<input type="select" name="{Khu vực}" data-options='["Hà Nội", "TP.HCM", "Tỉnh khác"]' />
<label for="{Nơi ở}">Quận / phường bạn ở, hoặc tên tỉnh nếu chọn Tỉnh khác (không bắt buộc)</label>
<input type="text" name="{Nơi ở}" placeholder="Ví dụ: Cầu Giấy" />
<label for="{Hạng bằng}">Hạng bằng (không bắt buộc)</label>
<input type="select" name="{Hạng bằng}" data-options='["Xe máy", "Ô tô cá nhân", "Hành nghề (xe tải, xe khách)"]' />
<label for="{Nhu cầu}">Hoặc nhập nhu cầu</label>
<input type="text" name="{Nhu cầu}" placeholder="Ví dụ: đổi bằng B2" />
<label for="{Khoảng giá}">Khoảng giá (không bắt buộc)</label>
<input type="select" name="{Khoảng giá}" data-options='["Dưới 500.000đ", "500.000đ – 1 triệu"]' />
<label for="{Giá}">Hoặc nhập giá</label>
<input type="text" name="{Giá}" placeholder="Ví dụ: dưới 300k" />
<button data-size="small" data-variant="primary">Tìm gói</button>
</form>"""
for _k, _v in TEN_O.items():
    FORM = FORM.replace("{" + _k + "}", _v)
