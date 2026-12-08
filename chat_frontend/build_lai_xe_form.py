"""Nạp lai_xe_form.js vào an_avatar.conf (khung chọn của bot lái xe trên goikham.dev).

Một tham số nginx dài tối đa 4096 byte, nên script được cắt thành nhiều biến `set $bcf_N '...'`
rồi ghép lại trong `sub_filter '</html>' '<script>$bcf_1$bcf_2...</script></html>'`.
Khối sinh ra nằm giữa hai dòng đánh dấu BEGIN/END lai_xe_form; chạy lại script này sau mỗi lần sửa lai_xe_form.js:
    python3 chat_frontend/build_lai_xe_form.py
"""
import pathlib
import re

HERE = pathlib.Path(__file__).parent
CONF = HERE / "an_avatar.conf"
BEGIN, END = "# BEGIN lai_xe_form (sinh bởi build_lai_xe_form.py)", "# END lai_xe_form"
CHUNK = 3000

js = (HERE / "lai_xe_form.js").read_text(encoding="utf-8")
js = re.sub(r"^/\*.*?\*/\s*", "", js, flags=re.S)  # header comment
js = "\n".join(line.strip() for line in js.splitlines() if line.strip())
assert "$" not in js, "lai_xe_form.js không được chứa ký tự $ (nginx coi là biến)"

chunks = [js[i:i + CHUNK] for i in range(0, len(js), CHUNK)]
esc = lambda s: s.replace("\\", "\\\\").replace("'", "\\'")
lines = [BEGIN]
lines += [f"set $bcf_{n} '{esc(c)}';" for n, c in enumerate(chunks, 1)]
lines.append("sub_filter '</html>' '<script>" + "".join(f"$bcf_{n}" for n in range(1, len(chunks) + 1)) + "</script></html>';")
lines.append(END)
block = "\n".join(lines)

conf = CONF.read_text(encoding="utf-8")
if BEGIN in conf:
    conf = re.sub(re.escape(BEGIN) + r".*?" + re.escape(END), lambda m: block, conf, flags=re.S)
else:
    conf = re.sub(r"^sub_filter '</html>'.*$", lambda m: block, conf, count=1, flags=re.M)
    assert BEGIN in conf, "không tìm thấy dòng sub_filter '</html>' cũ để thay"
CONF.write_text(conf, encoding="utf-8")
print(f"{len(js)} byte JS, {len(chunks)} biến")
