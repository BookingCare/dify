"""Merge this turn's needs into the needs known from earlier turns (Dify Code node "Gộp nhu cầu").

The pick step ("Hiểu nhu cầu") only writes what the latest question adds, changes or drops ("bo": names of the
fields the customer no longer wants). This node keeps the rest from the conversation variable nhu_cau, so the
place, the facility, the purpose... are not lost when the model forgets to repeat them. build_chatflow.py puts
this whole file into the node, so it uses the standard library only and defines main().

The merged needs also carry:
  _giu   the fields kept from earlier turns (the catalog drops a kept facility in another province than a
         province named now)
  trang  the facility of the page the customer is on (start input "trang", a facility id), if any; on the
         first turn that asks about a check-up without naming a place, it becomes the facility discussed
         ("#<id>"), once per conversation (_trang_da_dung)
"""
import json
import re
import unicodedata

# needs that hold until the customer changes or drops them; the others only concern the latest question
GIU = ["tinh", "phuong_xa", "gioi_tinh", "tuoi", "ngan_sach", "ngan_sach_tu", "hang_bang", "muc_dich", "cac_loai_giay",
       "bv_cong", "co_so_nhac_toi"]
# the price range is one need: a new upper or lower bound replaces both bounds kept from before
GIA = ("ngan_sach", "ngan_sach_tu")
# the latest question is about a check-up (not "xin chào"): the page's facility may be the one meant
HOI_KHAM = ["muc_dich", "can", "hoi_co_so", "goi_nhac_toi", "tu_khoa", "gioi_tinh", "tuoi", "ngan_sach",
            "ngan_sach_tu", "hang_bang", "cac_goi_truoc", "thu_tu", "cac_loai_giay"]
TINH = {"hcm": ["hcm", "tphcm", "hochiminh", "saigon", "tpsaigon"], "hanoi": ["hn", "hanoi", "tphanoi"]}


def doc(text):
    """The last JSON object with needs fields in the text (a model may write words around it), {} if none."""
    dec, found = json.JSONDecoder(), {}
    for m in re.finditer(r"\{", text or ""):
        try:
            obj, _ = dec.raw_decode(text, m.start())
        except ValueError:
            continue
        if isinstance(obj, dict) and set(obj) & set(GIU + HOI_KHAM):
            found = obj
    return found


def co(v):
    """A field has a value ("", 0, false, [] do not)."""
    return bool(v) and v != "0"


def tinh_chuan(s):
    """'TP. Hồ Chí Minh', 'HCM', 'Sài Gòn' -> one form, to tell a new province from the same one written again."""
    s = unicodedata.normalize("NFD", str(s or "").lower()).replace("đ", "d")
    s = re.sub(r"[^a-z]", "", "".join(c for c in s if unicodedata.category(c) != "Mn"))
    s = re.sub(r"^(thanhpho|tinh|tp)", "", s)
    for name, aliases in TINH.items():
        if s in aliases:
            return name
    return s


def gop(truoc, moi, trang=""):
    """truoc: the needs kept so far; moi: the pick step's needs for this turn. Returns the merged needs."""
    out = {k: v for k, v in moi.items() if k != "bo"}
    bo = set(moi.get("bo") or [])
    if bo & set(GIA):  # "giá nào cũng được": no bound at all
        bo |= set(GIA)
    gia_moi = any(co(moi.get(k)) for k in GIA)
    loai = [x for x in moi.get("cac_loai_giay") or [] if x]
    if loai and not co(moi.get("muc_dich")):  # a document type named this turn, the purpose left empty
        out["muc_dich"] = loai[0] if len(loai) == 1 else "giay_to"
        moi = dict(moi, muc_dich=out["muc_dich"])
    # another province: the facility and ward of the old one no longer apply
    tinh_khac = co(moi.get("tinh")) and co(truoc.get("tinh")) and tinh_chuan(moi["tinh"]) != tinh_chuan(truoc["tinh"])
    giu = []
    for k in GIU:
        if k in bo or co(moi.get(k)) or not co(truoc.get(k)):
            continue
        if k in ("co_so_nhac_toi", "phuong_xa") and tinh_khac:
            continue
        if k in GIA and gia_moi:  # a new price range this turn
            continue
        if k == "co_so_nhac_toi" and co(moi.get("bv_cong")):  # wants a public hospital instead of this one
            continue
        if k == "bv_cong" and co(moi.get("co_so_nhac_toi")):  # named a hospital
            continue
        out[k] = truoc[k]
        giu.append(k)
    out["_giu"] = giu
    out["_trang_da_dung"] = bool(truoc.get("_trang_da_dung"))
    trang = str(trang or "").strip()
    if re.fullmatch(r"\d+", trang):
        out["trang"] = trang
        if not out["_trang_da_dung"] and any(co(moi.get(k)) for k in HOI_KHAM):
            out["_trang_da_dung"] = True
            if not any(co(out.get(k)) for k in ("co_so_nhac_toi", "tinh", "phuong_xa", "bv_cong")):
                out["co_so_nhac_toi"] = ["#" + trang]
    return out


def main(text: str, truoc: str, trang: str) -> dict:
    try:
        old = json.loads(truoc) if truoc else {}
    except ValueError:
        old = {}
    new = doc(text)
    if not new:  # the pick step wrote no JSON: the catalog says it could not look anything up
        return {"text": text or "", "nhu_cau": truoc or ""}
    merged = json.dumps(gop(old if isinstance(old, dict) else {}, new, trang), ensure_ascii=False)
    return {"text": merged, "nhu_cau": merged}
