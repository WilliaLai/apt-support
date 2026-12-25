#!/usr/bin/env python3
"""發布前檢查：格式、連結、外部網域、圖片、常見個資樣式。有問題就 exit 1。只用標準函式庫。

用法：python3 .github/scripts/check_docs.py [repo 根目錄]
"""
import json
import re
import struct
import sys
import unicodedata
from datetime import date
from pathlib import Path
from urllib.parse import unquote

FOLDERS = ("tutorials", "how-to", "reference", "explanation")
TYPES = {"tutorials": "tutorial", "how-to": "how-to", "reference": "reference", "explanation": "explanation"}
STATUSES = {"published", "draft"}
HOSTS = {"diataxis.fr", "www.dupr.com", "dashboard.dupr.com"}
EMAILS = {"pgc.advcourse@gmail.com"}  # 公開的客服信箱
PHONES = {"0912345678"}  # 說明用的範例號碼
ROOT_FILES = {"README.md", "_config.yml"}
MAX_CHARS = 200_000
PNG_CHUNKS = {b"IHDR", b"PLTE", b"tRNS", b"gAMA", b"cHRM", b"sRGB", b"pHYs", b"sBIT", b"bKGD", b"IDAT", b"IEND"}

LINK = re.compile(r"(!?)\[([^\]]*)\]\(\s*<?([^)\s>]*)>?[^)]*\)")
URL = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://[^\s)>\]]*")
SAFE_URL = re.compile(r"https://([a-z0-9.-]+)(?:/[A-Za-z0-9._~/%#?=&+-]*)?")
# 教學影片：只接受這個完整寫法，而且編號要在 .github/approved-videos.json
VIDEO = re.compile(r"https://www\.youtube\.com/watch\?v=([A-Za-z0-9_-]{11})")
SEP = r"[ \t().\-\u2010-\u2015\u2212]*"
MOBILE = re.compile(rf"(?<!\d)(?:\+?886{SEP}0?|0){SEP}9(?:{SEP}\d){{8}}(?!\d)")
LANDLINE = re.compile(r"(?<!\d)(?:\(0[2-8]\d?\)[ -]?|0[2-8]\d?[ -]|\+?886[ -]?[2-8]\d?[ -])\d{3,4}[ -]?\d{4}(?!\d)")
ID_CARD = re.compile(r"(?<![A-Za-z0-9])[A-Z][1289]\d{8}(?!\d)")
SECRET = re.compile(r"(?:sk|pk|rk)_(?:live|test)_|sb_(?:secret|publishable)_|gh[pousr]_[A-Za-z0-9]{20}|github_pat_|eyJ[A-Za-z0-9_-]{20}|-----BEGIN|[a-z0-9]+\.supabase\.co")
DOC_PATH = re.compile(r"[A-Za-z0-9_\-/]+\.md")


def front_matter(text):
    m = re.match(r"---[ \t]*\n(.*?)\n---[ \t]*\n", text, re.S)
    if not m:
        return None, text
    pairs = (line.split(":", 1) for line in m[1].splitlines() if ":" in line)
    return {k.strip(): v.strip() for k, v in pairs}, text[m.end():]


def slug(heading):
    s = re.sub(r"[*`]", "", heading).strip().lower()
    return re.sub(r"[^\w\- ]", "", s).replace(" ", "-")


def anchors(body):
    return {slug(m) for m in re.findall(r"^#{1,6} +(.+?)\s*$", body, re.M)}


def png_extra(data):
    """回傳 PNG 裡不需要的資料段名稱；沒有就回傳 None。"""
    pos = 8
    while pos + 8 <= len(data):
        size, kind = struct.unpack(">I4s", data[pos:pos + 8])
        if kind not in PNG_CHUNKS:
            return kind.decode("latin-1")
        pos += size + 12
        if kind == b"IEND":
            return None if pos == len(data) else "檔尾多出的資料"
    return "檔案不完整"


def approved_videos(root, bad):
    """回傳核可影片的編號。清單格式：[{"id": 11 碼, "title": 標題, "date": YYYY-MM-DD}]。"""
    name = ".github/approved-videos.json"
    try:
        rows = json.loads((root / name).read_text(encoding="utf-8"))
        ids = [r["id"] for r in rows]
        for r in rows:
            if set(r) != {"id", "title", "date"} or not re.fullmatch(r"[A-Za-z0-9_-]{11}", r["id"]) or not r["title"].strip():
                raise ValueError
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", r["date"]):
                raise ValueError
            date.fromisoformat(r["date"])
        if len(set(ids)) != len(ids):
            raise ValueError
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        bad.append(f"{name}：缺少清單或格式不對")
        return set()
    return set(ids)


def check(root):
    bad = []
    videos = approved_videos(root, bad)
    files = {p.relative_to(root).as_posix(): p for p in root.rglob("*")
             if (p.is_file() or p.is_symlink()) and p.relative_to(root).parts[0] not in (".git", ".github")}
    docs = {}
    for name, p in files.items():
        top = name.split("/")[0]
        if p.is_symlink():
            bad.append(f"{name}：不接受符號連結")
        elif name in ROOT_FILES or (top in FOLDERS and name.count("/") == 1 and DOC_PATH.fullmatch(name)):
            if name.endswith(".md"):
                docs[name] = p.read_text(encoding="utf-8")
        elif top == "assets" and p.suffix == ".png":
            data = p.read_bytes()
            if not data.startswith(b"\x89PNG\r\n\x1a\n"):
                bad.append(f"{name}：不是 PNG 檔")
            elif png_extra(data):
                bad.append(f"{name}：圖檔帶有附加資訊（{png_extra(data)}），請先清除")
        else:
            bad.append(f"{name}：不在允許的位置或格式（文章放四個資料夾，圖片用 assets/*.png）")
    if "README.md" not in docs:
        return bad + ["缺少 README.md"]
    if "_config.yml" in files and re.search(r"^(?!title: |lang: |$)", files["_config.yml"].read_text(encoding="utf-8"), re.M):
        bad.append("_config.yml：只接受 title 和 lang")

    parsed = {}
    for name, text in docs.items():
        meta, body = front_matter(text)
        parsed[name] = body
        if len(text) > MAX_CHARS:
            bad.append(f"{name}：超過 {MAX_CHARS} 字")
        if meta is None:
            bad.append(f"{name}：缺少開頭的 --- 資料區")
            continue
        for key in ("title", "type", "audience", "updated"):
            if not meta.get(key):
                bad.append(f"{name}：缺少 {key}")
        try:
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", meta.get("updated", "")):
                raise ValueError
            date.fromisoformat(meta["updated"])
        except ValueError:
            bad.append(f"{name}：updated 要寫成 YYYY-MM-DD")
        if name != "README.md" and meta.get("type") != TYPES[name.split("/")[0]]:
            bad.append(f"{name}：type 和資料夾不符")
        if "status" in meta and meta["status"] not in STATUSES:
            bad.append(f"{name}：status 只能是 {'／'.join(sorted(STATUSES))}")

    listed = []
    for name, body in parsed.items():
        # 只有獨佔一行的註解才略過，避免用註解藏內容
        visible = re.sub(r"^[ \t]*<!--[^\n<>]*-->[ \t]*$", "", body, flags=re.M)
        if visible.count("](") != len(LINK.findall(visible)):
            bad.append(f"{name}：有連結的寫法無法檢查，請改成單純的 [文字](連結)")
        if re.search(r"<[A-Za-z/!?]", visible):
            bad.append(f"{name}：不接受 HTML 標籤")
        if re.search(r"^\s*\[[^\]]+\]:", visible, re.M):
            bad.append(f"{name}：不接受參照式連結")
        if "{{" in body or "{%" in body:
            bad.append(f"{name}：不接受 Liquid 語法")
        for u in URL.findall(docs[name]):
            v = VIDEO.fullmatch(u)
            if v:
                if v[1] not in videos:
                    bad.append(f"{name}：影片不在核可清單：{u}")
                continue
            m = SAFE_URL.fullmatch(u)
            if not m or m[1] not in HOSTS:
                bad.append(f"{name}：外部網址不在允許清單：{u}")
        for e in re.findall(r"[\w.%+-]+@[\w-]+(?:\.[\w-]+)+", docs[name], re.A):
            if e not in EMAILS:
                bad.append(f"{name}：出現未允許的 Email")
        plain = unicodedata.normalize("NFKC", docs[name])
        for n in MOBILE.findall(plain):
            if re.sub(r"\D", "", n) not in PHONES:
                bad.append(f"{name}：出現未允許的手機號碼")
        for pattern, what in ((LANDLINE, "市話號碼"), (ID_CARD, "身分證字號"), (SECRET, "金鑰或內部網址")):
            if pattern.search(plain):
                bad.append(f"{name}：疑似出現{what}")
        for image, label, href in LINK.findall(visible):
            if URL.match(href):
                if image and VIDEO.fullmatch(href):
                    bad.append(f"{name}：影片要用文字連結，不能放在圖片語法裡：{href}")
                continue
            if href.startswith("#"):
                bad.append(f"{name}：頁內連結在 App 裡點不動：{href}")
                continue
            if not href or href.startswith("/") or ":" in href.split("/")[0]:
                bad.append(f"{name}：連結格式不接受：{href}")
                continue
            path, _, anchor = href.partition("#")
            target = (root / name).parent.joinpath(path).resolve()
            try:
                rel = target.relative_to(root).as_posix()
            except ValueError:
                bad.append(f"{name}：連結跑出 repo：{href}")
                continue
            if image:
                if not rel.startswith("assets/") or rel not in files:
                    bad.append(f"{name}：找不到圖片：{href}")
            elif rel not in docs:
                bad.append(f"{name}：找不到文章：{href}")
            elif anchor and unquote(anchor) not in anchors(parsed[rel]):
                bad.append(f"{name}：找不到段落：{href}")
            elif name == "README.md":
                listed.append(rel)

    # README 目錄：一個 H2 只放一個資料夾，文章都在 H3 之下，每篇剛好列一次
    h2 = h3 = None
    owner = {}
    for line in re.sub(r"<!--.*?-->", "", parsed["README.md"], flags=re.S).splitlines():
        if line.startswith("## "):
            h2, h3 = line, None
        elif line.startswith("### "):
            h3 = line
        elif re.match(r"[-*] \[", line):
            m = LINK.search(line)
            if not m or URL.match(m[3]):
                continue
            folder = m[3].split("/")[0]
            if not h2 or not h3 or not m[2].strip():
                bad.append(f"README.md：目錄項目要有標題，並放在 ## 和 ### 之下：{m[3]}")
            if owner.setdefault(folder, h2) != h2 or [k for k, v in owner.items() if v == h2] != [folder]:
                bad.append(f"README.md：一個 ## 只能放一個資料夾的文章：{m[3]}")
    for name in docs:
        if name != "README.md" and listed.count(name) != 1:
            bad.append(f"README.md：{name} 在目錄出現 {listed.count(name)} 次，應該是 1 次")
    return bad


if __name__ == "__main__":
    problems = check(Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve())
    for p in problems:
        print(f"- {p}")
    print(f"共 {len(problems)} 個問題" if problems else "檢查通過")
    sys.exit(bool(problems))
