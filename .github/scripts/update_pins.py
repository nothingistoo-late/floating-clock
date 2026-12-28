"""
Cập nhật phiên bản GHIM của yt-dlp / mpv / PyInstaller trong .github/workflows/build-release.yml.

Lấy phiên bản mới nhất + SHA256 từ nguồn chính thức rồi sửa khối `env:` đầu workflow:
- yt-dlp:  SHA2-256SUMS của bản phát hành, đối chiếu thêm với "digest" GitHub tính cho file
- mpv:     "digest" GitHub tính cho file .7z của shinchiro/mpv-winbuild-cmake
- Giấy phép GPL của mpv: theo tag phát hành mới nhất của mpv-player/mpv
- PyInstaller: phiên bản mới nhất trên PyPI

Chạy:  python .github/scripts/update_pins.py          (xem trước: thêm --dry-run)
Xong thì xem lại thay đổi (git diff) rồi đẩy một tag thử để CI build kiểm tra.
"""
import hashlib
import json
import os
import re
import sys
import urllib.request

WORKFLOW = os.path.join(os.path.dirname(__file__), "..", "workflows", "build-release.yml")
HEADERS = {"User-Agent": "floating-clock-update-pins", "Accept": "application/vnd.github+json"}
MPV_ASSET_RE = re.compile(r"^mpv-x86_64-\d{8}-git-[0-9a-f]+\.7z$")


def fetch(url):
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=60) as res:
        return res.read()


def fetch_json(url):
    return json.loads(fetch(url))


def asset_digest(asset):
    digest = asset.get("digest") or ""
    return digest.split(":", 1)[1] if digest.startswith("sha256:") else None


def ytdlp_pin():
    rel = fetch_json("https://api.github.com/repos/yt-dlp/yt-dlp/releases/latest")
    tag = rel["tag_name"]
    sums = fetch(f"https://github.com/yt-dlp/yt-dlp/releases/download/{tag}/SHA2-256SUMS").decode()
    line = next((row for row in sums.splitlines() if row.strip().endswith(" yt-dlp.exe")), None)
    if not line:
        raise SystemExit("Không thấy yt-dlp.exe trong SHA2-256SUMS")
    sha = line.split()[0].lower()
    asset = next((a for a in rel["assets"] if a["name"] == "yt-dlp.exe"), None)
    gh = asset_digest(asset) if asset else None
    if gh and gh != sha:
        raise SystemExit(f"SHA256 yt-dlp.exe không khớp giữa SHA2-256SUMS ({sha}) và GitHub ({gh}) — dừng lại!")
    return {"YTDLP_VERSION": tag, "YTDLP_SHA256": sha}


def mpv_pin():
    rel = fetch_json("https://api.github.com/repos/shinchiro/mpv-winbuild-cmake/releases/latest")
    asset = next((a for a in rel["assets"] if MPV_ASSET_RE.match(a["name"])), None)
    if not asset:
        raise SystemExit("Không thấy bản mpv x86_64 trong release mới nhất")
    sha = asset_digest(asset)
    if not sha:   # GitHub chưa có digest → tự tải về tính
        sha = hashlib.sha256(fetch(asset["browser_download_url"])).hexdigest()
    lic_tag = fetch_json("https://api.github.com/repos/mpv-player/mpv/releases/latest")["tag_name"]
    lic = fetch(f"https://raw.githubusercontent.com/mpv-player/mpv/{lic_tag}/LICENSE.GPL")
    return {
        "MPV_RELEASE": rel["tag_name"],
        "MPV_ASSET": asset["name"],
        "MPV_SHA256": sha,
        "MPV_LICENSE_TAG": lic_tag,
        "MPV_LICENSE_SHA256": hashlib.sha256(lic).hexdigest(),
    }


def pyinstaller_pin():
    return {"PYINSTALLER_VERSION": fetch_json("https://pypi.org/pypi/pyinstaller/json")["info"]["version"]}


def main():
    dry_run = "--dry-run" in sys.argv
    pins = {**ytdlp_pin(), **mpv_pin(), **pyinstaller_pin()}
    with open(WORKFLOW, encoding="utf-8") as f:
        text = f.read()
    for key, value in pins.items():
        pattern = re.compile(rf'^(  {key}: )"[^"]*"$', re.M)
        if not pattern.search(text):
            raise SystemExit(f"Không thấy dòng {key} trong workflow")
        old = pattern.search(text).group(0)
        text = pattern.sub(lambda m, v=value: f'{m.group(1)}"{v}"', text)
        new = f'  {key}: "{value}"'
        print(("  = " if old == new else "  ~ ") + new.strip())
    if dry_run:
        print("(--dry-run: chưa ghi file)")
        return
    with open(WORKFLOW, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print("Đã cập nhật", os.path.normpath(WORKFLOW))


if __name__ == "__main__":
    main()
