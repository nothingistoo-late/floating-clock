"""
"Lương của tôi đi đâu?" — phần lõi (không đụng Win32, dễ kiểm thử):
- classify(): tên file chạy (.exe) + tiêu đề cửa sổ → (nhãn hiển thị, nhóm)
- is_paid_moment(): lúc này có đang trong giờ được trả lương không (giờ làm trừ nghỉ trưa, hoặc đang tăng ca)
- UsageStore: cộng dồn số giây theo NGÀY × NHÃN, lưu file usage_stats.json trong thư mục dữ liệu
- SlackStreak: đếm thời gian lướt LIÊN TỤC → nhắc "lướt quá đà" khi vượt mốc (15p, 30p...)

Riêng tư: chỉ lưu NHÃN đã phân loại ("Facebook", "Excel"...) và số giây — KHÔNG lưu tiêu đề cửa sổ,
không lưu nội dung, không gửi đi đâu cả.
"""
import json
import os
import re
from datetime import date, datetime, timedelta

# Nhóm → dùng để chọn câu "chốt" vui cuối ngày & tô màu thanh
CAT_WORK = "work"
CAT_CHAT = "chat"
CAT_FUN = "fun"
CAT_SHOP = "shop"
CAT_NEWS = "news"
CAT_OTHER = "other"
SLACK_CATS = (CAT_FUN, CAT_SHOP, CAT_NEWS)   # nhóm "lướt" — được gọi tên ở câu chốt

BROWSER_EXES = {
    "chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe", "opera_gx.exe",
    "vivaldi.exe", "browser.exe",   # browser.exe = Cốc Cốc
    "arc.exe", "zen.exe", "whale.exe", "chromium.exe", "iexplore.exe",
}

# (từ khóa trong tiêu đề tab, nhãn, nhóm). Tiêu đề tab thường là "<nội dung trang> - <tên trang> - <trình duyệt>"
# → chọn từ khóa nằm GẦN CUỐI tiêu đề nhất (chính là tên trang); trùng vị trí thì luật đứng trước thắng.
# Vd: "Đơn Shopee - Google Trang tính" → Google Sheets; "Học Google Sheets - YouTube" → YouTube.
SITE_RULES = [
    # --- Mạng xã hội / giải trí ---
    (("messenger", "messenger | facebook"), "Messenger", CAT_CHAT),
    (("facebook",), "Facebook", CAT_FUN),
    (("youtube",), "YouTube", CAT_FUN),
    (("tiktok shop",), "TikTok Shop", CAT_SHOP),
    (("tiktok",), "TikTok", CAT_FUN),
    (("instagram",), "Instagram", CAT_FUN),
    (("• threads",), "Threads", CAT_FUN),
    (("reddit",), "Reddit", CAT_FUN),
    (("/ x", "x.com", "twitter"), "X (Twitter)", CAT_FUN),
    (("netflix", "fpt play", "fptplay", "vieon", "tv360", "galaxy play", "iqiyi", "wetv", "motphim",
      "phimmoi", "phimmoichill", "xem phim"), "Xem phim", CAT_FUN),
    (("spotify", "zing mp3", "zingmp3", "nhaccuatui", "nhạc của tui", "soundcloud", "apple music"),
     "Nghe nhạc", CAT_FUN),
    (("bongdaplus", "bóng đá plus", "thethao247", "thể thao 247", "bongda24h", "xoilac", "90phut",
      "livescore"), "Xem bóng đá", CAT_FUN),
    (("truyenqq", "nettruyen", "blogtruyen", "truyenfull", "metruyencv", "wattpad", "truyện tranh",
      "đọc truyện"), "Đọc truyện", CAT_FUN),
    (("xổ số", "xoso", "xsmb", "xsmn", "kqxs"), "Dò xổ số", CAT_FUN),
    (("fireant", "vietstock", "vndirect", "iboard", "tcbs", "tradingview", "bảng giá chứng khoán"),
     "Xem chứng khoán", CAT_FUN),
    (("topcv", "vietnamworks", "itviec", "careerviet", "jobsgo", "vieclam24h", "việc làm 24h", "linkedin"),
     "Tìm việc mới", CAT_FUN),
    # --- Mua sắm ---
    (("shopee",), "Shopee", CAT_SHOP),
    (("lazada",), "Lazada", CAT_SHOP),
    (("tiki",), "Tiki", CAT_SHOP),
    (("shopeefood", "grabfood", "befood", "baemin"), "Đặt đồ ăn", CAT_SHOP),
    (("sendo", "chợ tốt", "chotot", "hasaki", "bách hóa xanh", "bachhoaxanh", "thế giới di động",
      "thegioididong", "điện máy xanh", "dienmayxanh", "cellphones", "fpt shop", "hoàng hà mobile",
      "di động việt", "nguyễn kim", "con cưng", "concung", "amazon.com", "aliexpress", "taobao", "1688"),
     "Mua sắm", CAT_SHOP),
    (("traveloka", "agoda", "mytour", "ivivu", "klook", "booking.com", "vietjet", "vietnam airlines",
      "bamboo airways"), "Săn vé du lịch", CAT_SHOP),
    (("batdongsan", "bất động sản", "nhà tốt", "nhatot", "alonhadat", "muaban.net"), "Xem nhà đất", CAT_SHOP),
    # --- Đọc báo ---
    (("vnexpress", "dân trí", "dantri", "tuổi trẻ", "tuoitre", "thanh niên", "thanhnien", "kenh14", "znews",
      "zingnews", "vietnamnet", "voz", "báo mới", "baomoi", "báo lao động", "báo người lao động", "tiền phong",
      "vietnamplus", "vtc news", "vov.vn", "vtv.vn", "soha", "cafef", "cafebiz", "genk", "tinhte", "tinh tế",
      "afamily", "webtretho", "2sao", "saostar", "tin tức 24h", "otofun"), "Đọc báo", CAT_NEWS),
    # --- Nhắn tin ---
    (("zalo",), "Zalo", CAT_CHAT),
    (("telegram",), "Telegram", CAT_CHAT),
    (("discord",), "Discord", CAT_CHAT),
    (("whatsapp",), "WhatsApp", CAT_CHAT),
    # --- Công việc ---
    (("gmail", "outlook"), "Email", CAT_WORK),
    (("google sheets", "google trang tính"), "Google Sheets", CAT_WORK),
    (("google docs", "google tài liệu"), "Google Docs", CAT_WORK),
    (("google slides", "google trang trình bày"), "Google Slides", CAT_WORK),
    (("google drive",), "Google Drive", CAT_WORK),
    (("google meet", "meet -"), "Họp online", CAT_WORK),
    (("google dịch", "google translate"), "Google Dịch", CAT_WORK),
    (("chatgpt",), "ChatGPT", CAT_WORK),
    (("claude",), "Claude", CAT_WORK),
    (("gemini",), "Gemini", CAT_WORK),
    (("copilot",), "Copilot", CAT_WORK),
    (("deepseek",), "DeepSeek", CAT_WORK),
    (("perplexity",), "Perplexity", CAT_WORK),
    (("github", "gitlab"), "GitHub / GitLab", CAT_WORK),
    (("stack overflow",), "Stack Overflow", CAT_WORK),
    (("jira", "confluence"), "Jira / Confluence", CAT_WORK),
    (("notion",), "Notion", CAT_WORK),
    (("figma",), "Figma", CAT_WORK),
    (("canva",), "Canva", CAT_WORK),
    (("lark",), "Lark", CAT_WORK),
    (("misa", "amis"), "MISA", CAT_WORK),
    (("1office",), "1Office", CAT_WORK),
    (("thư viện pháp luật", "thuvienphapluat", "luatvietnam"), "Tra cứu pháp luật", CAT_WORK),
    (("thuế điện tử", "thuedientu", "etax", "hóa đơn điện tử", "hoadondientu", "dịch vụ công", "dichvucong",
      "bảo hiểm xã hội"), "Thuế / Dịch vụ công", CAT_WORK),
    # --- Ngân hàng (không tính là lướt) ---
    (("internet banking", "vietcombank", "techcombank", "mbbank", "mb bank", "vpbank", "bidv", "vietinbank",
      "agribank", "tpbank", "acb", "sacombank", "momo"), "Ngân hàng", CAT_OTHER),
]

# Từ khóa so khớp NGUYÊN TỪ (không dính chữ khác): "canva" không bắt nhầm "canvas", "tiki" không bắt "tikia"...
# Cụm dài thử trước ("messenger | facebook" trước "messenger") để lấy đúng vị trí kết thúc xa nhất.
_SITE_PATTERNS = [
    (re.compile("|".join(r"(?<!\w)" + re.escape(k) + r"(?!\w)"
                         for k in sorted(keywords, key=len, reverse=True))), label, cat)
    for keywords, label, cat in SITE_RULES
]

# Ứng dụng cài trên máy: tên file .exe (chữ thường) → (nhãn, nhóm)
APP_RULES = {
    "excel.exe": ("Excel", CAT_WORK),
    "winword.exe": ("Word", CAT_WORK),
    "powerpnt.exe": ("PowerPoint", CAT_WORK),
    "outlook.exe": ("Email", CAT_WORK),
    "olk.exe": ("Email", CAT_WORK),
    "onenote.exe": ("OneNote", CAT_WORK),
    "et.exe": ("WPS Spreadsheets", CAT_WORK),
    "wps.exe": ("WPS Writer", CAT_WORK),
    "wpp.exe": ("WPS Presentation", CAT_WORK),
    "ms-teams.exe": ("Teams", CAT_WORK),
    "teams.exe": ("Teams", CAT_WORK),
    "zoom.exe": ("Họp online", CAT_WORK),
    "code.exe": ("VS Code", CAT_WORK),
    "cursor.exe": ("Cursor", CAT_WORK),
    "devenv.exe": ("Visual Studio", CAT_WORK),
    "idea64.exe": ("IntelliJ IDEA", CAT_WORK),
    "pycharm64.exe": ("PyCharm", CAT_WORK),
    "rider64.exe": ("Rider", CAT_WORK),
    "datagrip64.exe": ("DataGrip", CAT_WORK),
    "ssms.exe": ("SQL Server", CAT_WORK),
    "windowsterminal.exe": ("Terminal", CAT_WORK),
    "cmd.exe": ("Terminal", CAT_WORK),
    "powershell.exe": ("Terminal", CAT_WORK),
    "pwsh.exe": ("Terminal", CAT_WORK),
    "acad.exe": ("AutoCAD", CAT_WORK),
    "photoshop.exe": ("Photoshop", CAT_WORK),
    "illustrator.exe": ("Illustrator", CAT_WORK),
    "afterfx.exe": ("After Effects", CAT_WORK),
    "adobe premiere pro.exe": ("Premiere", CAT_WORK),
    "figma.exe": ("Figma", CAT_WORK),
    "notion.exe": ("Notion", CAT_WORK),
    "obsidian.exe": ("Obsidian", CAT_WORK),
    "acrobat.exe": ("Đọc PDF", CAT_WORK),
    "acrord32.exe": ("Đọc PDF", CAT_WORK),
    "foxitpdfreader.exe": ("Đọc PDF", CAT_WORK),
    "notepad.exe": ("Notepad", CAT_WORK),
    "notepad++.exe": ("Notepad++", CAT_WORK),
    "explorer.exe": ("File Explorer", CAT_WORK),
    "ultraviewer_desktop.exe": ("UltraViewer", CAT_WORK),
    "teamviewer.exe": ("TeamViewer", CAT_WORK),
    "anydesk.exe": ("AnyDesk", CAT_WORK),
    "zalo.exe": ("Zalo", CAT_CHAT),
    "telegram.exe": ("Telegram", CAT_CHAT),
    "discord.exe": ("Discord", CAT_CHAT),
    "slack.exe": ("Slack", CAT_CHAT),
    "messenger.exe": ("Messenger", CAT_CHAT),
    "skype.exe": ("Skype", CAT_CHAT),
    "viber.exe": ("Viber", CAT_CHAT),
    "whatsapp.exe": ("WhatsApp", CAT_CHAT),
    "lark.exe": ("Lark", CAT_WORK),
    "spotify.exe": ("Nghe nhạc", CAT_FUN),
    "steam.exe": ("Chơi game", CAT_FUN),
    "steamwebhelper.exe": ("Chơi game", CAT_FUN),
    "leagueclient.exe": ("Chơi game", CAT_FUN),
    "league of legends.exe": ("Chơi game", CAT_FUN),
    "valorant.exe": ("Chơi game", CAT_FUN),
    "riotclientservices.exe": ("Chơi game", CAT_FUN),
    "epicgameslauncher.exe": ("Chơi game", CAT_FUN),
    "solitaire.exe": ("Chơi game", CAT_FUN),
    "vlc.exe": ("Xem phim", CAT_FUN),
    "potplayermini64.exe": ("Xem phim", CAT_FUN),
    "potplayer64.exe": ("Xem phim", CAT_FUN),
    # --- Công cụ hay dùng ---
    "mstsc.exe": ("Remote Desktop", CAT_WORK),
    "msrdc.exe": ("Remote Desktop", CAT_WORK),
    "conhost.exe": ("Terminal", CAT_WORK),
    "openconsole.exe": ("Terminal", CAT_WORK),
    "wt.exe": ("Terminal", CAT_WORK),
    "putty.exe": ("SSH / Terminal", CAT_WORK),
    "mobaxterm.exe": ("SSH / Terminal", CAT_WORK),
    "winscp.exe": ("WinSCP", CAT_WORK),
    "filezilla.exe": ("FileZilla", CAT_WORK),
    "postman.exe": ("Postman", CAT_WORK),
    "dbeaver.exe": ("DBeaver", CAT_WORK),
    "navicat.exe": ("Navicat", CAT_WORK),
    "sublime_text.exe": ("Sublime Text", CAT_WORK),
    "windsurf.exe": ("Windsurf", CAT_WORK),
    "claude.exe": ("Claude", CAT_WORK),
    "chatgpt.exe": ("ChatGPT", CAT_WORK),
    "snippingtool.exe": ("Chụp màn hình", CAT_WORK),
    "screensketch.exe": ("Chụp màn hình", CAT_WORK),
    "screenclippinghost.exe": ("Chụp màn hình", CAT_WORK),
    "sharex.exe": ("Chụp màn hình", CAT_WORK),
    "lightshot.exe": ("Chụp màn hình", CAT_WORK),
    "pickerhost.exe": ("File Explorer", CAT_WORK),     # hộp thoại "Mở / Lưu file" của Windows
    "winrar.exe": ("Giải nén", CAT_WORK),
    "7zfm.exe": ("Giải nén", CAT_WORK),
    "bandizip.exe": ("Giải nén", CAT_WORK),
    "mspaint.exe": ("Paint", CAT_WORK),
    "calculatorapp.exe": ("Máy tính", CAT_OTHER),
    "calc.exe": ("Máy tính", CAT_OTHER),
    "photos.exe": ("Xem ảnh", CAT_OTHER),
    "microsoft.photos.exe": ("Xem ảnh", CAT_OTHER),
    "taskmgr.exe": ("Task Manager", CAT_OTHER),
    "systemsettings.exe": ("Cài đặt", CAT_OTHER),
    "control.exe": ("Cài đặt", CAT_OTHER),
    "mmc.exe": ("Cài đặt", CAT_OTHER),
}

# Chính đồng hồ (win32_activity trả về mã này khi cửa sổ đang dùng là của app) — không tính,
# kể cả lúc chạy bằng mã nguồn (pythonw.exe).
SELF_EXE = "<floating-clock>"

# Không tính: màn hình khóa, chính đồng hồ, và các mảnh giao diện Windows thoáng qua
# (Start, ô tìm kiếm, thanh thông báo, bàn phím ảo, Alt+Tab...)
SKIP_EXES = {
    "lockapp.exe", "logonui.exe", SELF_EXE, "floatingclock.exe",
    "shellexperiencehost.exe", "startmenuexperiencehost.exe", "searchhost.exe", "searchapp.exe",
    "searchui.exe", "shellhost.exe", "textinputhost.exe", "widgets.exe", "consent.exe",
}
UWP_HOST_EXE = "applicationframehost.exe"
UNKNOWN_WEB = ("Web khác", CAT_OTHER)
UNKNOWN_APP = ("Khác", CAT_OTHER)

# Xem video / họp thường không đụng chuột phím → vẫn tính dù "rời máy" tới 30 phút
IDLE_EXEMPT_LABELS = {"YouTube", "Xem phim", "TikTok", "Họp online", "Teams", "Nghe nhạc", "Xem bóng đá"}


def _classify_tab(title_l):
    """Tiêu đề tab (chữ thường) → (nhãn, nhóm): luật có từ khóa kết thúc gần cuối tiêu đề nhất thắng."""
    best = None
    for pattern, label, cat in _SITE_PATTERNS:
        end = -1
        for m in pattern.finditer(title_l):
            end = m.end()
        if end >= 0 and (best is None or end > best[0]):   # bằng nhau → giữ luật đứng trước
            best = (end, label, cat)
    return (best[1], best[2]) if best else UNKNOWN_WEB


def _clean_app_name(text):
    """Tên mô tả lấy từ file .exe ("Remote Desktop Connection") → gọn, an toàn để làm nhãn."""
    name = " ".join(str(text or "").split())
    for junk in ("Microsoft® ", "Microsoft ", "®", "™"):
        name = name.replace(junk, "")
    name = name.strip(" -–—:")
    return name[:30].rstrip() if len(name) >= 2 else ""


def classify(exe_name, title, describe=None):
    """
    (tên .exe, tiêu đề cửa sổ) → (nhãn, nhóm); None nếu không nên tính (màn hình khóa...).
    Trình duyệt: phân loại theo tiêu đề tab; ứng dụng khác: theo tên file .exe.
    describe(đường dẫn exe) → tên mô tả trong file (vd "Snipping Tool") — dùng cho app lạ thay vì
    tên file khó hiểu như "Mstsc"; không có thì lấy tên file viết hoa chữ đầu.
    """
    exe = os.path.basename(str(exe_name or "")).lower()
    title_l = str(title or "").lower()
    if exe in SKIP_EXES:
        return None
    if exe in BROWSER_EXES:
        return _classify_tab(title_l)
    if exe in APP_RULES:
        return APP_RULES[exe]
    if exe == UWP_HOST_EXE:
        # App kiểu Microsoft Store (Cài đặt, Máy tính...): tiêu đề chính là tên app
        name = str(title or "").split(" - ")[-1].strip()[:30]
        return (name, CAT_OTHER) if name else UNKNOWN_APP
    if exe.endswith(".exe") and len(exe) > 4:
        name = ""
        if describe is not None:
            try:
                name = _clean_app_name(describe(exe_name))
            except Exception:
                name = ""
        if not name:
            stem = exe[:-4]
            name = stem[:1].upper() + stem[1:30]
        return name, CAT_OTHER
    return UNKNOWN_APP


def _parse_hm(text, default):
    try:
        parts = [int(x) for x in str(text).strip().split(":")[:3]]
        while len(parts) < 3:
            parts.append(0)
        h, m, s = parts
        if 0 <= h <= 23 and 0 <= m <= 59 and 0 <= s <= 59:
            return h * 3600 + m * 60 + s
    except (TypeError, ValueError):
        pass
    return default


def is_paid_moment(now, start, departure, lunch_start, lunch_end, workday=True, ot_active=False):
    """
    Lúc `now` có đang được trả lương không:
    - đang tăng ca (đã bấm bắt đầu tăng ca) → luôn có
    - ngày đi làm + trong khoảng giờ vào làm → giờ tan làm, trừ nghỉ trưa
    """
    if ot_active:
        return True
    if not workday:
        return False
    t = now.hour * 3600 + now.minute * 60 + now.second
    st = _parse_hm(start, 8 * 3600 + 30 * 60)
    dep = _parse_hm(departure, 17 * 3600 + 45 * 60)
    ls = _parse_hm(lunch_start, 12 * 3600)
    le = _parse_hm(lunch_end, 13 * 3600 + 15 * 60)
    if not st <= t < dep:
        return False
    return not (ls < le and ls <= t < le)


def money_for(seconds, minute_rate):
    """Số giây → tiền lương tương ứng (đơn giá phút); không có đơn giá → None."""
    if not minute_rate or minute_rate <= 0:
        return None
    return seconds / 60.0 * minute_rate


def fmt_duration(seconds):
    """3725 → '1g02p'; 45 → '45 giây'."""
    seconds = int(max(0, seconds))
    if seconds < 60:
        return f"{seconds} giây"
    h, m = divmod(seconds // 60, 60)
    return f"{h}g{m:02d}p" if h else f"{m}p"


def fmt_money(amount):
    if amount is None:
        return ""
    return f"{int(round(amount)):,}đ".replace(",", ".")


class UsageStore:
    """Số giây đã dùng theo ngày × nhãn. File JSON nhỏ, tự dọn dữ liệu cũ hơn keep_days."""

    VERSION = 1

    def __init__(self, path, keep_days=180):
        self.path = path
        self.keep_days = keep_days
        self.days = {}   # {"YYYY-MM-DD": {nhãn: giây}}
        self.cats = {}   # {nhãn: nhóm}
        self.dirty = False
        self.load()

    def load(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return
        if not isinstance(data, dict):
            return
        days = data.get("days")
        cats = data.get("cats")
        if isinstance(days, dict):
            for day, labels in days.items():
                if isinstance(labels, dict):
                    clean = {str(k)[:40]: float(v) for k, v in labels.items()
                             if isinstance(v, (int, float)) and 0 <= v <= 86400}
                    if clean:
                        self.days[str(day)[:10]] = clean
        if isinstance(cats, dict):
            self.cats = {str(k)[:40]: str(v)[:10] for k, v in cats.items()}

    def save(self):
        self._prune()
        tmp = self.path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"version": self.VERSION, "days": self.days, "cats": self.cats}, f, ensure_ascii=False)
            os.replace(tmp, self.path)
            self.dirty = False
            return True
        except OSError:
            return False

    def _prune(self, today=None):
        cutoff = ((today or date.today()) - timedelta(days=self.keep_days)).isoformat()
        for day in [d for d in self.days if d < cutoff]:
            del self.days[day]
        used = {label for labels in self.days.values() for label in labels}
        self.cats = {k: v for k, v in self.cats.items() if k in used}

    def add(self, day, label, cat, seconds):
        if seconds <= 0:
            return
        key = day.isoformat() if isinstance(day, (date, datetime)) else str(day)
        bucket = self.days.setdefault(key[:10], {})
        bucket[label] = min(86400.0, bucket.get(label, 0.0) + float(seconds))
        self.cats[label] = cat
        self.dirty = True

    def summarize(self, start, end):
        """[(nhãn, nhóm, giây)] từ ngày start tới end (tính cả 2 đầu), nhiều nhất lên trước."""
        lo, hi = start.isoformat(), end.isoformat()
        totals = {}
        for day, labels in self.days.items():
            if lo <= day <= hi:
                for label, sec in labels.items():
                    totals[label] = totals.get(label, 0.0) + sec
        rows = [(label, self.cats.get(label, CAT_OTHER), sec) for label, sec in totals.items() if sec >= 1]
        rows.sort(key=lambda r: -r[2])
        return rows

    def clear(self):
        self.days.clear()
        self.cats.clear()
        self.dirty = True


def period_range(kind, today=None):
    """'today' / 'week' (7 ngày gần nhất) / 'month' (từ mùng 1) → (start, end)."""
    today = today or date.today()
    if kind == "week":
        return today - timedelta(days=6), today
    if kind == "month":
        return today.replace(day=1), today
    return today, today


def slack_seconds(rows):
    """Tổng số giây "lướt" (mạng xã hội / mua sắm / đọc báo) trong danh sách summarize()."""
    return sum(sec for _label, cat, sec in rows if cat in SLACK_CATS)


class SlackStreak:
    """
    Đếm thời gian "lướt" (mạng xã hội / mua sắm / đọc báo) LIÊN TỤC để nhắc khi lướt quá đà.
    - Ghé qua app khác (trả lời Zalo, mở Excel...) dưới GRACE_SEC giây vẫn tính là chưa dứt.
    - Rời máy / hết giờ làm / khóa màn hình → gọi reset().
    - feed() trả về (nhãn lướt nhiều nhất trong đợt, số giây lướt liên tục) mỗi khi vượt thêm 1 mốc
      threshold (15p, 30p, 45p...); còn lại trả về None.
    """
    GRACE_SEC = 60

    def __init__(self):
        self.reset()

    def reset(self):
        self.seconds = 0.0
        self.away = 0.0
        self.labels = {}
        self.alerted = 0

    def feed(self, label, cat, elapsed, threshold_sec):
        if cat not in SLACK_CATS:
            self.away += elapsed
            if self.away >= self.GRACE_SEC:
                self.reset()
            return None
        self.away = 0.0
        self.seconds += elapsed
        self.labels[label] = self.labels.get(label, 0.0) + elapsed
        if threshold_sec <= 0:
            return None
        step = int(self.seconds // threshold_sec)
        if step > self.alerted:
            self.alerted = step
            top = max(self.labels.items(), key=lambda kv: kv[1])[0]
            return top, self.seconds
        return None


def top_slack(rows):
    """Mục "lướt" (mạng xã hội / mua sắm / đọc báo) nhiều nhất → (nhãn, giây) hoặc None."""
    for label, cat, sec in rows:
        if cat in SLACK_CATS and sec >= 60:
            return label, sec
    return None
