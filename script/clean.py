import csv
import re
import statistics
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
PROJECT_DIR = BASE_DIR.parent

INPUT_TXT = PROJECT_DIR / "data" / "chat.txt" #raw data
OUTPUT_CSV = PROJECT_DIR / "data" / "timestamps_sem2.csv" #Output clean data csv

#Start - end semester 2 dari kalender akademik 2026 LAAK
START_DATE = "2026-02-23"
END_DATE = "2026-06-27"

DATE_ORDER = "auto"

DROP_DELETED = False # Pesan dihapus tetap dihitung
DROP_MEDIA_ONLY = False # Pesan seperti stiker/media/suara tanpa caption teks tetap dihitung
DROP_DUPLICATES = False # Pesan duplkat tetap dihitung

# Pola REGEX
INVISIBLE_CHARS = (
    "\ufeff", "\u200b", "\u200c", "\u200d",
    "\u200e", "\u200f", "\u202a", "\u202b",
    "\u202c", "\u202d", "\u202e", "\u2060",
)

PATTERN_IOS = re.compile(
    r"^\[(\d{1,2}[/\-.]\d{1,2}[/\-.]\d{2,4}),?\s+"
    r"(\d{1,2}[:.]\d{2}(?:[:.]\d{2})?(?:\s*[APap][Mm])?)\]\s+(.*)$"
)
PATTERN_ANDROID = re.compile(
    r"^(\d{1,2}[/\-.]\d{1,2}[/\-.]\d{2,4}),?\s+"
    r"(\d{1,2}[:.]\d{2}(?:[:.]\d{2})?(?:\s*[APap][Mm])?)\s*[-–]\s+(.*)$"
)
PATTERN_ISO = re.compile(
    r"^\[?(\d{4}[/\-.]\d{1,2}[/\-.]\d{1,2}),?\s+"
    r"(\d{1,2}[:.]\d{2}(?:[:.]\d{2})?(?:\s*[APap][Mm])?)\]?\s*[-–]?\s+(.*)$"
)

# mengabaikan pesan sistem
SYSTEM_SENDER_RE = re.compile(
    r"(mengubah nama grup|mengubah subjek|mengubah ikon|mengubah deskripsi)"
    r"mengubah setelan|menambahkan |mengeluarkan |bergabung menggunakan|"
    r"membuat grup|kode keamanan|terenkripsi secara end-to-end|"
    r"changed the subject|changed this group|changed the group|changed settings|"
    r"added |removed |joined using|created group|security code|messages and calls are end-to-end",
    re.IGNORECASE
)
#ignore prefix pesan diteruskan
FORWARDED_PREFIX_RE = re.compile(
    r"^\[(?:forwarded|diteruskan)\]\s*",re.IGNORECASE
)

#pesan dihapus
DELETED_MESSAGES = {
    "pesan ini dihapus",
    "pesan ini telah dihapus",
    "anda menghapus pesan ini",
    "anda telah menghapus pesan ini",
    "this message was deleted",
    "you deleted this message",
    "menunggu pesan ini",
    "waiting for this message",
}
# Placeholder media tanpa caption
MEDIA_ONLY_RE = re.compile(
    r"^<?(?:"
    r"media|image|video|video message|voice message|audio|sticker|document|gif|"
    r"contact card|lokasi|location|media tidak disertakan|gambar|stiker|dokumen|"
    r"pesan suara|pesan video|kartu kontak"
    r")\s+(?:omitted|tidak disertakan)>?$",
    re.IGNORECASE,
)
# menghapus karakter yang tidak terlihat
def clean_invisible(text: str)-> str:
    for ch in INVISIBLE_CHARS:
        text = text.replace(ch, "")
    return text.replace("\u202f", " ").replace("\xa0", " ")

# Deteksi format tanggal
def detect_date_order(candidates: list[tuple[str,str,bool,str]], mode: str) -> tuple[bool,str]:
    if mode.upper() == "DMY":
        return True, "manual DMY (DD/MM/YY)"
    if mode.upper() == "MDY":
        return False, "manual MDY (MM/DD/YY)"
    saw_first_gt_12 = False
    saw_second_gt_12 = False
    for date_str, _, is_iso, _ in candidates:
        if is_iso:
            continue
        p = [int(x) for x in re.split(r"[/\-.]",date_str)]
        if p[0] > 12:
            saw_first_gt_12 = True
        if p[1] > 12:
            saw_second_gt_12 = True
    if saw_first_gt_12 and not saw_second_gt_12:
        return True, "auto DMY (DD/MM/YY)"
    if saw_second_gt_12 and not saw_first_gt_12:
        return False, "auto MDY (MM/DD/YY)"
    if saw_first_gt_12 and saw_second_gt_12:
        raise ValueError("Format tanggal tercampur (DMY dan MDY ditemukan dalam satu file).")
    return True, "default DMY (ambiguitas: tidak ada angka > 12)"

# Parse timestamp
def parse_timestamp(date_str: str, time_str: str, is_iso: bool, dayfirst: bool)-> datetime:
    d_parts = [int(x) for x in re.split(r"[/\-.]", date_str)]
    if is_iso:
        year, month, day = d_parts
    else:
        if dayfirst:
            day, month, year = d_parts
        else:
            month, day, year = d_parts
        if year < 100:
            year += 2000

    t_clean = time_str.strip().upper()
    ampm = None
    if t_clean.endswith("AM") or t_clean.endswith("PM"):
        ampm = t_clean[-2:]
        t_clean = t_clean[:-2].strip()

    t_parts = [int(x) for x in re.split(r"[:.]", t_clean)]
    hour, minute = t_parts[0], t_parts[1]
    second = t_parts[2] if len(t_parts) > 2 else 0

    if ampm == "AM" and hour == 12:
        hour = 0
    elif ampm == "PM" and hour < 12:
        hour += 12

    return datetime(year, month, day, hour, minute, second)

# isi pesan media only
def is_media_only(body_text: str) -> bool:
    stripped = FORWARDED_PREFIX_RE.sub("", body_text.strip())
    stripped = stripped.strip().rstrip(".")
    return bool(MEDIA_ONLY_RE.match(stripped))

def main():
    if not INPUT_TXT.exists():
        raise FileNotFoundError(
            f"File tidak ditemukan: {INPUT_TXT}\n"
            f"Letakkan chat.txt di folder data/ atau ubah INPUT_TXT di bagian atas skrip."
        )

    start_date = date.fromisoformat(START_DATE)
    end_date = date.fromisoformat(END_DATE)
    if start_date > end_date:
        raise ValueError("START_DATE harus <= END_DATE.")
    start_dt = datetime.combine(start_date, datetime.min.time())
    end_dt = datetime.combine(end_date, datetime.max.time().replace(microsecond=0))

    stats = {
        "total_baris_mentah": 0,
        "baris_kosong": 0,
        "baris_lanjutan_multiline": 0,
        "baris_header_terbaca": 0,
        "pesan_sistem_dibuang": 0,
        "pesan_dihapus_dibuang": 0,
        "media_tanpa_caption_dibuang": 0,
        "media_dengan_caption_disimpan": 0,
        "gagal_parse_waktu": 0,
    }
    format_counts: Counter[str] = Counter()
    candidates: list[tuple[str, str, bool, str]] = []

    with INPUT_TXT.open("r", encoding="utf-8", errors="replace") as f:
        for raw_line in f:
            stats["total_baris_mentah"] += 1
            line = clean_invisible(raw_line.rstrip("\r\n"))

            if not line.strip():
                stats["baris_kosong"] += 1
                continue

            m = PATTERN_IOS.match(line)
            fmt = "iOS"
            is_iso = False
            if m is None:
                m = PATTERN_ANDROID.match(line)
                fmt = "Android"
            if m is None:
                m = PATTERN_ISO.match(line)
                fmt = "ISO"
                is_iso = m is not None

            if m is None:
                stats["baris_lanjutan_multiline"] += 1
                continue

            stats["baris_header_terbaca"] += 1
            format_counts[fmt] += 1
            date_str, time_str, body = m.groups()

            # Pesan biasa memiliki pemisah "Pengirim: Isi"
            parts = body.split(": ", 1)
            if len(parts) < 2:
                stats["pesan_sistem_dibuang"] += 1
                continue

            sender, message = parts[0], parts[1].strip()
            msg_norm = message.strip(" .").lower()

            if SYSTEM_SENDER_RE.search(sender):
                stats["pesan_sistem_dibuang"] += 1
            elif DROP_DELETED and msg_norm in DELETED_MESSAGES:
                stats["pesan_dihapus_dibuang"] += 1
            elif DROP_MEDIA_ONLY and is_media_only(message):
                stats["media_tanpa_caption_dibuang"] += 1
            else:
                msg_no_fwd = FORWARDED_PREFIX_RE.sub("", message).strip()
                if re.match(r"^<[^>]{1,35}(?:omitted|tidak disertakan)>\s+\S+", msg_no_fwd, re.IGNORECASE):
                    stats["media_dengan_caption_disimpan"] += 1
                candidates.append((date_str, time_str, is_iso, fmt))

    if not candidates:
        raise ValueError("Tidak ada pesan valid yang terbaca. Periksa format isi chat.txt.")

    dayfirst, order_info = detect_date_order(candidates, DATE_ORDER)

    all_ts: list[datetime] = []
    for date_str, time_str, is_iso, _ in candidates:
        try:
            all_ts.append(parse_timestamp(date_str, time_str, is_iso, dayfirst))
        except ValueError:
            stats["gagal_parse_waktu"] += 1

    if not all_ts:
        raise ValueError("Semua kandidat timestamp gagal diparse.")

    all_ts.sort()
    raw_min_dt, raw_max_dt = all_ts[0], all_ts[-1]

    # Filter rentang Semester 2
    sem2_ts = [ts for ts in all_ts if start_dt <= ts <= end_dt]
    before_count = sum(1 for ts in all_ts if ts < start_dt)
    after_count = sum(1 for ts in all_ts if ts > end_dt)

    # Hitung (dan opsional buang) timestamp duplikat persis
    seen: set[datetime] = set()
    dup_count = 0
    deduped_ts: list[datetime] = []
    for ts in sem2_ts:
        if ts in seen:
            dup_count += 1
            if not DROP_DUPLICATES:
                deduped_ts.append(ts)
        else:
            seen.add(ts)
            deduped_ts.append(ts)

    final_ts = deduped_ts

    # Simpan CSV bersih (hanya kolom timestamp)
    OUTPUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    with OUTPUT_CSV.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["timestamp"])
        for ts in final_ts:
            writer.writerow([ts.strftime("%Y-%m-%d %H:%M:%S")])

    # Hitung ringkasan harian & bulanan pada rentang target (termasuk hari 0 pesan)
    total_days = (end_date - start_date).days + 1
    daily_counter = Counter(ts.date() for ts in final_ts)
    daily_series = [
        (start_date + timedelta(days=i), daily_counter.get(start_date + timedelta(days=i), 0))
        for i in range(total_days)
    ]
    counts_only = [c for _, c in daily_series]
    active_days = sum(1 for c in counts_only if c > 0)
    zero_days = total_days - active_days

    monthly_days: Counter[str] = Counter()
    monthly_msgs: Counter[str] = Counter()
    monthly_zeros: Counter[str] = Counter()
    for d, c in daily_series:
        mkey = d.strftime("%Y-%m")
        monthly_days[mkey] += 1
        monthly_msgs[mkey] += c
        if c == 0:
            monthly_zeros[mkey] += 1

    # Deteksi apakah timestamp memuat detik non-nol
    has_seconds = any(ts.second != 0 for ts in final_ts)

    # ==========================================================
    # 3. CETAK RINGKASAN & AUDIT CLEANING
    # ==========================================================
    print("=== AUDIT CLEANING CHAT WHATSAPP ===")
    print(f"File input                     : {INPUT_TXT}")
    print(f"File output                    : {OUTPUT_CSV}")
    print(f"Format terdeteksi              : {dict(format_counts)}")
    print(f"Urutan tanggal                 : {order_info}")
    print(f"Presisi detik non-nol          : {'Ya' if has_seconds else 'Tidak (semua :00)'}")
    print()
    print("=== RINGKASAN BARIS & FILTER ===")
    print(f"Total baris mentah             : {stats['total_baris_mentah']}")
    print(f"Baris kosong                   : {stats['baris_kosong']}")
    print(f"Baris lanjutan (multiline)     : {stats['baris_lanjutan_multiline']}")
    print(f"Baris header pesan terbaca     : {stats['baris_header_terbaca']}")
    print(f"  - Pesan sistem dibuang       : {stats['pesan_sistem_dibuang']}")
    print(f"  - Pesan dihapus dibuang      : {stats['pesan_dihapus_dibuang']}")
    print(f"  - Media tanpa caption dibuang: {stats['media_tanpa_caption_dibuang']}")
    print(f"  - Gagal parse waktu          : {stats['gagal_parse_waktu']}")
    print(f"  - Media dgn caption disimpan : {stats['media_dengan_caption_disimpan']}")
    print(f"Total pesan valid (all time)   : {len(all_ts)}")
    print(f"Rentang data di file (all)     : {raw_min_dt} s.d. {raw_max_dt}")
    print()
    print("=== FILTER SEMESTER 2 ===")
    print(f"Rentang filter (inklusif)      : {start_date} s.d. {end_date} ({total_days} hari kalender)")
    print(f"Dibuang sebelum {START_DATE}   : {before_count}")
    print(f"Dibuang sesudah {END_DATE}     : {after_count}")
    print(f"Timestamp duplikat ditemukan   : {dup_count} ({'dibuang' if DROP_DUPLICATES else 'tetap disimpan'})")
    print(f"TOTAL PESAN BERSIH (SEM 2)     : {len(final_ts)}")

    if final_ts:
        print()
        print("=== STATISTIK HARIAN (SEM 2) ===")
        print(f"Timestamp pertama / terakhir   : {final_ts[0]} / {final_ts[-1]}")
        print(f"Hari aktif (>= 1 pesan)        : {active_days} hari ({active_days / total_days * 100:.2f}%)")
        print(f"Hari kosong (0 pesan)          : {zero_days} hari ({zero_days / total_days * 100:.2f}%)")
        print(f"Mean / Median pesan per hari   : {statistics.mean(counts_only):.4f} / {statistics.median(counts_only):.2f}")
        print(f"Std sampel / Min / Max harian  : {statistics.stdev(counts_only) if total_days > 1 else 0:.4f} / {min(counts_only)} / {max(counts_only)}")

        print()
        print("=== RINCIAN PER BULAN ===")
        print(f"{'Bulan':<9} {'Hari':>5} {'Pesan':>7} {'Rata2/hr':>9} {'Hari 0':>7} {'% Nol':>8}")
        for mkey in sorted(monthly_days):
            nd = monthly_days[mkey]
            nm = monthly_msgs[mkey]
            nz = monthly_zeros[mkey]
            print(f"{mkey:<9} {nd:>5} {nm:>7} {nm / nd:>9.2f} {nz:>7} {nz / nd * 100:>7.2f}%")

        print()
        print("=== 5 HARI TERPADAT ===")
        for d, c in sorted(daily_series, key=lambda x: (-x[1], x[0]))[:5]:
            print(f"  {d} : {c} pesan")

        print()
        print("=== CONTOH OUTPUT (5 AWAL & 5 AKHIR) ===")
        for ts in final_ts[:5]:
            print(f"  {ts.strftime('%Y-%m-%d %H:%M:%S')}")
        if len(final_ts) > 10:
            print("  ...")
        for ts in final_ts[-5:]:
            print(f"  {ts.strftime('%Y-%m-%d %H:%M:%S')}")
    else:
        print("\nPeringatan: Tidak ada pesan pada rentang tanggal yang dipilih.")

if __name__ == "__main__":
    main()