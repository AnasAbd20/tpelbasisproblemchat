import csv
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
PROJECT_DIR = BASE_DIR.parent

INPUT_CSV = PROJECT_DIR / "data" / "timestamps_sem2.csv"
OUTPUT_DIR = PROJECT_DIR / "output"

# Jeda sesi obrolan 90 menit = satu kejadian
JEDA_SESI_MENIT = 90
# Kalender akademik semester 2 2026 LAAK
START_DATE = "2026-02-23"
END_DATE = "2026-06-27"

#format
TIME_FORMATS = (
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%Y/%m/%d %H:%M:%S",
    "%Y/%m/%d %H:%M",
)
def parse_dt(raw_text: str) -> datetime:
    text = raw_text.strip()
    for fmt in TIME_FORMATS:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            pass
    return datetime.fromisoformat(text)


def load_timestamps(csv_path: Path) -> tuple[list[datetime], int]:
    if not csv_path.exists():
        raise FileNotFoundError(
            f"File input nggak ketemu: {csv_path}\n"
            f"Pastikan sudah menjalankan clean.py atau sesuaikan variabel INPUT_CSV."
        )

    timestamps: list[datetime] = []
    failed = 0
    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames:
            raise ValueError("File CSV kosong atau nggak punya baris header.")

        col_name = None
        for name in reader.fieldnames:
            if name.strip().lower() == "timestamp":
                col_name = name
                break
        if col_name is None:
            col_name = reader.fieldnames[0]

        for row in reader:
            raw_val = (row.get(col_name) or "").strip()
            if raw_val:
                try:
                    timestamps.append(parse_dt(raw_val))
                except ValueError:
                    failed += 1

    if not timestamps:
        raise ValueError("Nggak ada timestamp valid yang kebaca dari CSV.")

    timestamps.sort()
    return timestamps, failed


def group_into_sessions(timestamps: list[datetime], gap_minutes: int) -> list[dict]:
    """Menggabungkan pesan berurutan; sesi baru dimulai jika jeda >= gap_minutes."""
    threshold = timedelta(minutes=gap_minutes)
    sessions: list[dict] = []

    current_start = timestamps[0]
    current_end = timestamps[0]
    current_count = 1
    gap_before_min: float | None = None

    for ts in timestamps[1:]:
        gap = ts - current_end
        if gap >= threshold:
            sessions.append({
                "sesi_ke": len(sessions) + 1,
                "waktu_mulai": current_start,
                "waktu_selesai": current_end,
                "tanggal_mulai": current_start.date(),
                "durasi_menit": round((current_end - current_start).total_seconds() / 60.0, 2),
                "jumlah_pesan": current_count,
                "jeda_dari_sesi_sblm_menit": "" if gap_before_min is None else round(gap_before_min, 2),
            })
            gap_before_min = gap.total_seconds() / 60.0
            current_start = ts
            current_end = ts
            current_count = 1
        else:
            current_end = ts
            current_count += 1

    # Simpan sesi terakhir
    sessions.append({
        "sesi_ke": len(sessions) + 1,
        "waktu_mulai": current_start,
        "waktu_selesai": current_end,
        "tanggal_mulai": current_start.date(),
        "durasi_menit": round((current_end - current_start).total_seconds() / 60.0, 2),
        "jumlah_pesan": current_count,
        "jeda_dari_sesi_sblm_menit": "" if gap_before_min is None else round(gap_before_min, 2),
    })

    return sessions

def main():
    if JEDA_SESI_MENIT <= 0:
        raise ValueError("JEDA_SESI_MENIT harus lebih besar dari 0.")

    all_ts, failed_parse = load_timestamps(INPUT_CSV)

    # Tentukan rentang tanggal kalender
    start_d = date.fromisoformat(START_DATE) if START_DATE else all_ts[0].date()
    end_d = date.fromisoformat(END_DATE) if END_DATE else all_ts[-1].date()
    if start_d > end_d:
        raise ValueError("START_DATE harus <= END_DATE.")

    # Filter supaya aman jika CSV berisi tanggal di luar rentang
    ts_in_range = [ts for ts in all_ts if start_d <= ts.date() <= end_d]
    dropped_outside = len(all_ts) - len(ts_in_range)
    if not ts_in_range:
        raise ValueError("Nggak ada timestamp di rentang START_DATE s.d. END_DATE.")

    # Kelompokkan jadi sesi (1 sesi = 1 kejadian)
    sessions = group_into_sessions(ts_in_range, JEDA_SESI_MENIT)

    # Diagnostik jeda antarpesan mentah (bahan justifikasi pilih ambang jeda)
    raw_gaps_min = [
        (ts_in_range[i] - ts_in_range[i - 1]).total_seconds() / 60.0
        for i in range(1, len(ts_in_range))
    ]
    n_gaps = len(raw_gaps_min)
    gap_eq_0 = sum(1 for g in raw_gaps_min if g == 0)
    gap_le_1 = sum(1 for g in raw_gaps_min if g <= 1)
    gap_le_5 = sum(1 for g in raw_gaps_min if g <= 5)
    gap_le_30 = sum(1 for g in raw_gaps_min if g <= 30)
    gap_ge_thr = sum(1 for g in raw_gaps_min if g >= JEDA_SESI_MENIT)

    # Agregasi harian lengkap (termasuk hari dengan 0 sesi)
    total_days = (end_d - start_d).days + 1
    sesi_per_day = Counter(s["tanggal_mulai"] for s in sessions)
    raw_per_day = Counter(ts.date() for ts in ts_in_range)

    daily_rows: list[dict] = []
    for i in range(total_days):
        d = start_d + timedelta(days=i)
        daily_rows.append({
            "tanggal": d,
            "bulan": d.strftime("%Y-%m"),
            "jumlah_sesi": sesi_per_day.get(d, 0),
            "jumlah_pesan_mentah": raw_per_day.get(d, 0),
        })

    # Tabel frekuensi nilai k (siap dipakai hitung manual / Excel / RStudio)
    daily_sesi_counts = [row["jumlah_sesi"] for row in daily_rows]
    max_k = max(daily_sesi_counts)
    freq_counter = Counter(daily_sesi_counts)
    freq_rows: list[dict] = []
    for k in range(max_k + 1):
        fk = freq_counter.get(k, 0)
        freq_rows.append({
            "k": k,
            "frekuensi_hari": fk,
            "proporsi_aktual": round(fk / total_days, 4),
            "k_kali_frekuensi": k * fk,
        })

    # Rekap per bulan (hanya hitungan dasar, tanpa Poisson)
    monthly_rows: list[dict] = []
    months = sorted({row["bulan"] for row in daily_rows})
    for m in months:
        m_days = [r for r in daily_rows if r["bulan"] == m]
        n_hari = len(m_days)
        tot_sesi = sum(r["jumlah_sesi"] for r in m_days)
        tot_raw = sum(r["jumlah_pesan_mentah"] for r in m_days)
        hari_nol = sum(1 for r in m_days if r["jumlah_sesi"] == 0)
        monthly_rows.append({
            "bulan": m,
            "n_hari": n_hari,
            "total_sesi": tot_sesi,
            "total_pesan_mentah": tot_raw,
            "hari_nol_sesi": hari_nol,
            "persen_hari_nol": round(hari_nol / n_hari * 100.0, 2),
        })

    # Cek jumlah sesi per hari vs total sesi & cek pesan tergabung
    total_sesi = len(sessions)
    total_pesan = len(ts_in_range)
    total_sum_check = sum(daily_sesi_counts)
    pesan_digabung = total_pesan - total_sesi
    hari_nol_total = freq_counter.get(0, 0)
    hari_aktif_total = total_days - hari_nol_total
    single_msg_sessions = sum(1 for s in sessions if s["jumlah_pesan"] == 1)
    max_msg_in_session = max(s["jumlah_pesan"] for s in sessions)
    cross_midnight = sum(1 for s in sessions if s["waktu_mulai"].date() != s["waktu_selesai"].date())

    # ==========================================================
    # 2. SIMPAN KE CSV
    # ==========================================================
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    path_detail = OUTPUT_DIR / "sesi_detail.csv"
    with path_detail.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "sesi_ke",
                "waktu_mulai",
                "waktu_selesai",
                "tanggal_mulai",
                "durasi_menit",
                "jumlah_pesan",
                "jeda_dari_sesi_sblm_menit",
            ],
        )
        writer.writeheader()
        for s in sessions:
            writer.writerow({
                "sesi_ke": s["sesi_ke"],
                "waktu_mulai": s["waktu_mulai"].strftime("%Y-%m-%d %H:%M:%S"),
                "waktu_selesai": s["waktu_selesai"].strftime("%Y-%m-%d %H:%M:%S"),
                "tanggal_mulai": s["tanggal_mulai"].isoformat(),
                "durasi_menit": s["durasi_menit"],
                "jumlah_pesan": s["jumlah_pesan"],
                "jeda_dari_sesi_sblm_menit": s["jeda_dari_sesi_sblm_menit"],
            })

    path_harian = OUTPUT_DIR / "sesi_harian.csv"
    with path_harian.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=["tanggal", "bulan", "jumlah_sesi", "jumlah_pesan_mentah"],
        )
        writer.writeheader()
        for r in daily_rows:
            writer.writerow({
                "tanggal": r["tanggal"].isoformat(),
                "bulan": r["bulan"],
                "jumlah_sesi": r["jumlah_sesi"],
                "jumlah_pesan_mentah": r["jumlah_pesan_mentah"],
            })

    path_frek = OUTPUT_DIR / "tabel_frekuensi_sesi.csv"
    with path_frek.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=["k", "frekuensi_hari", "proporsi_aktual", "k_kali_frekuensi"],
        )
        writer.writeheader()
        writer.writerows(freq_rows)

    path_bulanan = OUTPUT_DIR / "ringkasan_bulanan_sesi.csv"
    with path_bulanan.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "bulan",
                "n_hari",
                "total_sesi",
                "total_pesan_mentah",
                "hari_nol_sesi",
                "persen_hari_nol",
            ],
        )
        writer.writeheader()
        writer.writerows(monthly_rows)

    # ==========================================================
    # 3. CETAK RINGKASAN KE TERMINAL
    # ==========================================================
    print("=== RINGKASAN PENGELOMPOKAN SESI ===")
    print(f"File input                  : {INPUT_CSV}")
    print(f"Ambang jeda sesi baru       : >= {JEDA_SESI_MENIT} menit")
    print(f"Rentang tanggal             : {start_d} s.d. {end_d} ({total_days} hari kalender)")
    print(f"Baris gagal parse           : {failed_parse}")
    print(f"Dibuang di luar rentang     : {dropped_outside}")
    print(f"Total pesan mentah masuk    : {total_pesan}")
    print(f"Pesan digabung ke sesi      : {pesan_digabung}")
    print(f"TOTAL SESI (kejadian)       : {total_sesi} (cek sum harian = {total_sum_check})")
    print(f"Sesi 1 pesan aja            : {single_msg_sessions}")
    print(f"Pesan terbanyak dlm 1 sesi  : {max_msg_in_session}")
    print(f"Sesi lintas tengah malam    : {cross_midnight}")
    print(f"Hari aktif (>= 1 sesi)      : {hari_aktif_total} hari ({hari_aktif_total / total_days * 100:.2f}%)")
    print(f"Hari kosong (0 sesi)        : {hari_nol_total} hari ({hari_nol_total / total_days * 100:.2f}%)")

    if n_gaps > 0:
        print()
        print("=== DIAGNOSTIK JEDA ANTARPESAN MENTAH ===")
        print(f"Total jeda antarpesan       : {n_gaps}")
        print(f"Jeda == 0 menit             : {gap_eq_0} ({gap_eq_0 / n_gaps * 100:.1f}%)")
        print(f"Jeda <= 1 menit             : {gap_le_1} ({gap_le_1 / n_gaps * 100:.1f}%)")
        print(f"Jeda <= 5 menit             : {gap_le_5} ({gap_le_5 / n_gaps * 100:.1f}%)")
        print(f"Jeda <= 30 menit            : {gap_le_30} ({gap_le_30 / n_gaps * 100:.1f}%)")
        print(f"Jeda >= {JEDA_SESI_MENIT} menit (pemisah)  : {gap_ge_thr} ({gap_ge_thr / n_gaps * 100:.1f}%)")

    print()
    print("=== TABEL FREKUENSI HARIAN (SIAP HITUNG MANUAL) ===")
    print(f"{'k':>3} {'f_k (hari)':>12} {'proporsi':>10} {'k * f_k':>10}")
    for r in freq_rows:
        print(f"{r['k']:>3} {r['frekuensi_hari']:>12} {r['proporsi_aktual']:>10.4f} {r['k_kali_frekuensi']:>10}")
    print(f"{'SUM':>3} {sum(r['frekuensi_hari'] for r in freq_rows):>12} {1.0:>10.4f} {sum(r['k_kali_frekuensi'] for r in freq_rows):>10}")

    print()
    print("=== REKAP PER BULAN ===")
    print(f"{'Bulan':<9} {'Hari':>5} {'Sesi':>6} {'Raw':>6} {'Hari 0':>7} {'% Nol':>8}")
    for r in monthly_rows:
        print(f"{r['bulan']:<9} {r['n_hari']:>5} {r['total_sesi']:>6} {r['total_pesan_mentah']:>6} {r['hari_nol_sesi']:>7} {r['persen_hari_nol']:>7.2f}%")

    print()
    print("=== CONTOH 5 SESI PERTAMA ===")
    for s in sessions[:5]:
        print(
            f"  Sesi {s['sesi_ke']:>3}: {s['waktu_mulai']} s.d. {s['waktu_selesai']} "
            f"| {s['jumlah_pesan']:>3} pesan | durasi {s['durasi_menit']} mnt"
        )

    print()
    print(f"=== 4 FILE CSV TERSIMPAN DI: {OUTPUT_DIR} ===")
    print(f"- {path_detail.name}")
    print(f"- {path_harian.name}")
    print(f"- {path_frek.name}")
    print(f"- {path_bulanan.name}")


if __name__ == "__main__":
    main()