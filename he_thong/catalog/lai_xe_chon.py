"""Choosing the places of the driving-licence bot's answer (called by lai_xe.py for POST /lai_xe).

Takes the items lai_xe.py found ({"content": text}, as Dify Knowledge returned chunks) and writes the two blocks the answer step reads:
  noi_kham: bookable packages first, then reference places, each group sorted by (in the customer's area,
            has a price, price ascending, how reliable the information is), at most MAX_NOI places; a reference
            place whose information is not confirmed (tin_cay=thap) carries a line telling the answer step to say so; or a line telling the answer step to ask for
            the province / to say nothing fits.
  quy_dinh: the regulation / notes / Department of Health list chunks.
When the general-notes item is missing (data not loaded) both blocks say LỖI TRA CỨU.
Every package item starts with a header line written by lai_xe.py:
  [DAT_LICH] ma=4484 | gia=350000 | tinh=Hà Nội | dia_chi=...
"""
import json
import re
import unicodedata

MAX_NOI = 5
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
                    "dia_chi": head.get("dia_chi", ""),
                    "tin_cay": head.get("tin_cay", "cao"), "text": text.split("\n", 1)[1] if "\n" in text else ""})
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


def main(nhu_cau: str, tim_noi_kham: str, dat_lich: list, tham_khao: list, tham_khao_rong: list,
         theo_ten: list, quy_dinh: list, luu_y_chung: list, da_neu_truoc: str = "", noi_khac: str = "false") -> dict:
    if not luu_y_chung:
        # the general-notes item is always there, so its absence means the data did not load: say so instead of
        # telling the customer we have no information
        return {"noi_kham": "LỖI TRA CỨU: theo mục 0.", "quy_dinh": "LỖI TRA CỨU: theo mục 0.", "da_neu": da_neu_truoc or ""}
    nhu = json.loads(nhu_cau or "{}")
    tinh, kv, co_so = nhu.get("tinh", ""), nhu.get("khu_vuc", ""), nhu.get("co_so", "")
    lo, hi = nhu.get("gia_toi_thieu") or 0, nhu.get("gia_toi_da") or 0
    kv_n = norm(kv)

    def o_khu_vuc(it):
        return bool(kv_n) and f" {kv_n} " in f" {norm(it['dia_chi'])} "

    def key(it):
        return (not o_khu_vuc(it), it["gia"] == 0, it["gia"])

    # a facility the customer named: the chunks whose facility name contains every word of the name given
    named = []
    if co_so:
        words = set(norm(co_so).split()) - {"benh", "vien", "phong", "kham", "da", "khoa", "bv", "pk"}
        for it in parse(theo_ten):
            m = re.search(r"Nơi khám: (.*)", it["text"])
            if m and words and words <= set(norm(m.group(1)).split()):
                named.append(it)

    notes, lines, chosen = [], [], []
    shown_before = [m for m in (da_neu_truoc or "").split(",") if m]
    khac = str(noi_khac).lower() == "true"
    if named:
        notes.append(f"Khách hỏi về cơ sở: {co_so}. Các gói của cơ sở này đứng đầu danh sách.")
    if not tinh and not named:
        noi = "CHƯA BIẾT TỈNH/THÀNH: hỏi khách khu vực, hạng bằng, khoảng giá theo mục 2."
    elif str(tim_noi_kham).lower() != "true" and not named:
        noi = "(Lượt này khách không hỏi nơi khám: không liệt kê nơi khám.)"
    else:
        partners = sorted(unique([x for x in parse(dat_lich)]), key=key)
        refs, ngoai_khoang = parse(tham_khao), False
        if (lo or hi) and not refs and not partners:
            ngoai_khoang = True
            refs = parse(tham_khao_rong)
            khoang = f"từ {money(lo)}" * bool(lo) + (" " if lo and hi else "") + f"dưới {money(hi)}" * bool(hi)
            notes.append(f"Không có nơi nào có giá {khoang}: các nơi dưới đây có giá gần nhất.")
        if lo or hi:  # a price range: places without a known price only when nothing else is left
            refs = [x for x in refs if x["gia"]] or refs
        # in the customer's area first, then price ascending; only places outside the price range asked for are
        # ordered by how close their price is to it
        refs = sorted(unique(refs), key=lambda it: (not o_khu_vuc(it), it["gia"] == 0,
                                                     abs(it["gia"] - (lo or hi)) if ngoai_khoang else it["gia"],
                                                     TIN_CAY.get(it["tin_cay"], 2)))
        pool = unique(named + partners + refs)
        if khac:  # "còn bên khác không": only places not shown in earlier turns
            pool = [x for x in pool if x["ma"] not in shown_before]
            notes.append("Khách hỏi nơi khác: các nơi dưới đây là nơi CHƯA nêu ở lượt trước. Các nơi đã nêu trước vẫn đúng; "
                         "không nhắc lại, không đính chính." if pool else
                         "Khách hỏi nơi khác: không còn nơi nào khác ngoài các nơi đã nêu ở lượt trước (theo mục 4 nếu cần).")
        chosen = pool[:MAX_NOI]
        if kv:
            notes.append(f"Khu vực khách muốn: {kv}. "
                         + ("Có nơi ngay tại khu vực này (đứng đầu)." if any(o_khu_vuc(x) for x in chosen)
                            else f"Không có nơi nào ngay tại {kv}: các nơi dưới đây cùng tỉnh/thành, nêu rõ địa chỉ."))
        if nhu.get("hang_bang"):
            notes.append(f"Hạng bằng khách thi / đổi: {nhu['hang_bang']}.")
        if not chosen:
            noi = (f"KHÔNG CÓ NƠI KHÁM PHÙ HỢP ở {tinh if tinh != 'khác' else 'tỉnh/thành khách nêu'}"
                   + (f", khu vực {kv}" if kv else "") + (f", giá {money(lo)} – {money(hi)}" if lo and hi else "")
                   + ". Theo mục 4.")
        else:
            for i, it in enumerate(chosen, 1):
                kind = "GÓI ĐẶT LỊCH ĐƯỢC (có nút đặt lịch)" if it["loai"] == "DAT_LICH" else "NƠI THAM KHẢO (không có nút)"
                where = ("" if not kv else " – ngay tại khu vực khách muốn" if o_khu_vuc(it)
                         else f" – KHÔNG ở {kv}, ở khu vực khác cùng tỉnh/thành (nói rõ khi giới thiệu)")
                chua_xn = (" – THÔNG TIN CHƯA ĐƯỢC XÁC NHẬN (thêm dòng lưu ý theo mục 3)"
                           if it["loai"] == "THAM_KHAO" and it["tin_cay"] == "thap" else "")
                lines.append(f"--- {i}. {kind}{where}{chua_xn}\n{it['text']}")
            noi = ("Các nơi dưới đây là kết quả tìm của lượt này; nơi đã nêu ở lượt trước mà không có ở đây vẫn đúng, "
                   "KHÔNG đính chính hay bảo khách bỏ qua câu trả lời trước.\n"
                   f"Có {len(chosen)} nơi dưới đây: trình bày ĐỦ cả {len(chosen)} nơi, đúng thứ tự, không bỏ nơi nào.\n\n"
                   + "\n\n".join(lines))
    # the general "before you go" notes (own retrieval) come first, then what the question found
    qd = [str((r or {}).get("content", "")).strip() for r in list(luu_y_chung or []) + list(quy_dinh or [])]
    qd = list(dict.fromkeys(qd))
    codes = [x["ma"] for x in chosen]
    da_neu = ",".join(dict.fromkeys((shown_before if khac else []) + codes)) if codes else (da_neu_truoc or "")
    return {"noi_kham": ("\n".join(notes) + "\n\n" if notes else "") + noi, "da_neu": da_neu,
            "quy_dinh": "\n\n".join(q for q in qd if q) or "(không tìm thấy)"}
