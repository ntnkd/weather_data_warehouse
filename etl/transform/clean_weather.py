# Transform (clean/chuẩn hoá) dữ liệu Open-Meteo → staging cho DB.

from pathlib import Path
import numpy as np
import pandas as pd


# Thư mục gốc dữ liệu
ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = ROOT / "data" / "raw" / "openmeteo"     # nơi chứa các file raw theo city/năm
PROC_DIR = ROOT / "data" / "processed"            # nơi ghi file gộp processed + quality report
STAGE_DIR = ROOT / "data" / "staging"             # nơi xuất staging để load vào DB
PROC_DIR.mkdir(parents=True, exist_ok=True)
STAGE_DIR.mkdir(parents=True, exist_ok=True)


# Map cột từ raw → schema chuẩn 
RENAME_MAP = {
    "time": "datetime_utc",                      # thời gian UTC (ISO 8601)
    "temperature_2m (°C)": "temp_c",            # nhiệt độ tại cao độ 2m (°C)
    "relative_humidity_2m (%)": "humidity_pct", # độ ẩm tương đối (%)
    "precipitation (mm)": "rain_mm",            # lượng mưa (mm trong 1 giờ)
    "windspeed_10m (km/h)": "windspeed_kmh",    # tốc độ gió tại 10m (km/h)
    "winddirection_10m (°)": "wind_dir_deg",    # hướng gió (độ, 0° = Bắc, 90° = Đông)
    "cloudcover (%)": "cloud_pct",              # độ che phủ mây (%)
    "surface_pressure (hPa)": "pressure_hpa",   # áp suất mặt đất (hPa)
    "weathercode (wmo code)": "weather_code",   # mã hiện tượng thời tiết theo WMO
}

# Danh sách cột mục tiêu theo Fact_Weather 
FACT_COLS = [
    "datetime_utc","location_id",
    "temp_c","rain_mm","humidity_pct",
    "windspeed_ms","wind_dir_deg","pressure_hpa",
    "cloud_pct","weather_code","source"
]




# chuyển windspeed_kmh → windspeed_ms 
def kmh_to_ms(kmh):
    return kmh / 3.6 if pd.notna(kmh) else None

# Hàm đọc 1 file raw .csv → DataFrame chuẩn hoá cột
def read_raw_file(file_path: Path, location_id: int) -> pd.DataFrame:
    
    # bỏ 2 dòng meta đầu tiên
    df = pd.read_csv(file_path, skiprows=[0, 1])   

    # đổi tên cột theo schema
    df = df.rename(columns=RENAME_MAP)     

    # ép datetime về UTC
    df["datetime_utc"] = pd.to_datetime(df["datetime_utc"], utc=True) 

    # Thêm location_id + source
    df["location_id"] = location_id
    df["source"] = "Open-Meteo"

    # Đổi windspeed từ km/h → m/s
    df["windspeed_ms"] = df["windspeed_kmh"].apply(kmh_to_ms)
    df.drop(columns=["windspeed_kmh"], inplace=True)
    return df

# Hàm chuẩn hoá cơ bản 
def basic_clean(df: pd.DataFrame) -> pd.DataFrame:
    
    # mưa âm → 0
    df.loc[df["rain_mm"] < 0, "rain_mm"] = 0

    # độ ẩm & mây ràng [0,100]
    df.loc[df["humidity_pct"] < 0, "humidity_pct"] = 0
    df.loc[df["humidity_pct"] > 100, "humidity_pct"] = 100
    df.loc[df["cloud_pct"] < 0, "cloud_pct"] = 0
    df.loc[df["cloud_pct"] > 100, "cloud_pct"] = 100

    # áp suất ngoài dải hợp lý → NaN
    df.loc[(df["pressure_hpa"] < 800) | (df["pressure_hpa"] > 1100), "pressure_hpa"] = pd.NA

    # loại bản ghi trùng theo (location_id, datetime_utc)
    before = len(df)
    df = df.drop_duplicates(subset=["location_id", "datetime_utc"], keep="first")
    removed = before - len(df)
    if removed:
        print(f"[INFO] Loại {removed} bản ghi trùng (location_id, datetime_utc).")
    return df

# Hàm bảo đảm đủ trục giờ + fill/interpolate theo quy tắc
def ensure_full_hour_grid_and_fill(df: pd.DataFrame) -> pd.DataFrame:
    
    out = []
    for loc, g in df.groupby("location_id", sort=True):
        g = g.sort_values("datetime_utc").copy()

        # Tạo full index theo giờ (dùng 'h' để tránh FutureWarning)
        full_idx = pd.date_range(
            start=g["datetime_utc"].min(),
            end=g["datetime_utc"].max(),
            freq="h",
            tz="UTC"
        )

        # Reindex theo trục giờ đầy đủ
        g = g.set_index("datetime_utc").reindex(full_idx)
        g.index.name = "datetime_utc"

        # Bổ sung location_id (bị rỗng ở các dòng mới reindex)
        g["location_id"] = loc

        # mưa thiếu → 0; nếu âm thì đã sửa ở bước basic_clean
        if "rain_mm" in g.columns:
            g["rain_mm"] = g["rain_mm"].fillna(0)

        # ràng lại độ ẩm & mây đề phòng giá trị lệch sau reindex
        if "humidity_pct" in g.columns:
            g.loc[g["humidity_pct"] < 0, "humidity_pct"] = 0
            g.loc[g["humidity_pct"] > 100, "humidity_pct"] = 100
        if "cloud_pct" in g.columns:
            g.loc[g["cloud_pct"] < 0, "cloud_pct"] = 0
            g.loc[g["cloud_pct"] > 100, "cloud_pct"] = 100
        if "pressure_hpa" in g.columns:
            g.loc[(g["pressure_hpa"] < 800) | (g["pressure_hpa"] > 1100), "pressure_hpa"] = np.nan

        # nội suy theo thời gian cho biến liên tục (giới hạn gap ≤ 6 giờ)
        for col in ["temp_c", "humidity_pct", "pressure_hpa", "windspeed_ms", "cloud_pct"]:
            if col in g.columns:
                g[col] = g[col].interpolate(method="time", limit=6, limit_direction="both")

        # hướng gió: ffill/bfill nhẹ (≤3 giờ). 
        if "wind_dir_deg" in g.columns:
            g["wind_dir_deg"] = g["wind_dir_deg"].ffill(limit=3).bfill(limit=3)

            # Chuẩn hoá góc về [0, 360), xử lý cả 360 và giá trị âm nếu có
            g["wind_dir_deg"] = (g["wind_dir_deg"] % 360 + 360) % 360
            
        # mã thời tiết: ffill/bfill
        if "weather_code" in g.columns:
            g["weather_code"] = g["weather_code"].ffill().bfill()

        # Reset index để biến 'datetime_utc' (index) thành cột trước
        g = g.reset_index()

        # đảm bảo đủ mọi cột Fact_Weather
        for col in FACT_COLS:
            if col not in g.columns:
                g[col] = np.nan

        # Sắp xếp & đưa về đúng thứ tự cột
        g = g[FACT_COLS].sort_values(["location_id", "datetime_utc"])
        out.append(g.reset_index()[FACT_COLS])

    full = pd.concat(out, ignore_index=True)
    full = full.sort_values(["location_id", "datetime_utc"]).reset_index(drop=True)
    return full
# Hàm Sinh Dim_DateTime
def make_dim_datetime(df: pd.DataFrame) -> pd.DataFrame:
    
    dt = df[["datetime_utc"]].drop_duplicates().copy()
    dt["date"]    = dt["datetime_utc"].dt.date
    dt["year"]    = dt["datetime_utc"].dt.year
    dt["quarter"] = dt["datetime_utc"].dt.quarter
    dt["month"]   = dt["datetime_utc"].dt.month
    dt["day"]     = dt["datetime_utc"].dt.day
    dt["hour"]    = dt["datetime_utc"].dt.hour

    def season_mientrung(m):
        if 5 <= m <= 10:
            return "MuaNhieu"          # mùa mưa nhiều (tháng 5–10)
        if m in (11, 12, 1):
            return "MuaBao_DongBac"    # mùa bão/gió mùa đông bắc (tháng 11,12,1)
        return "ChuyenMua"             # chuyển mùa (các tháng 2–4)

    dt["season"] = dt["month"].apply(season_mientrung)
    return dt

# Hàm xuất staging + quality report
def quality_report(df_before: pd.DataFrame, df_after: pd.DataFrame) -> pd.DataFrame:
    """
    Báo cáo chất lượng trước/sau:
    - rows_before/after theo location
    - t_min/t_max trước/sau
    - expected_hours vs present_before → % thiếu trước khi reindex
    - missing_after = 0 (vì sau reindex đã đủ lưới giờ)
    - rain_total_after (tổng mưa sau khi fill/reindex)
    """
    raw = df_before.copy()
    raw["datetime_utc"] = pd.to_datetime(raw["datetime_utc"], utc=True)

    bef = (raw.groupby("location_id")
                .agg(rows_before=("datetime_utc","count"),
                     t_min_before=("datetime_utc","min"),
                     t_max_before=("datetime_utc","max"),
                     present_before=("datetime_utc","nunique"))
                .reset_index())

    bef["expected_hours"] = ((bef["t_max_before"] - bef["t_min_before"]).dt.total_seconds()/3600).round().astype(int) + 1
    bef["missing_before"] = bef["expected_hours"] - bef["present_before"]
    bef["missing_pct_before"] = (bef["missing_before"] / bef["expected_hours"]).clip(lower=0) * 100.0

    aft = (df_after.groupby("location_id")
                 .agg(rows_after=("datetime_utc","count"),
                      t_min_after=("datetime_utc","min"),
                      t_max_after=("datetime_utc","max"),
                      rain_total_after=("rain_mm","sum"))
                 .reset_index())

    rep = bef.merge(aft, on="location_id", how="left")
    rep["missing_after"] = 0
    rep["missing_pct_after"] = 0.0
    rep["rain_total_after"] = rep["rain_total_after"].round(2)
    return rep


def main():
    # Map city → location_id (khớp với dim_location)
    city_map = {
        "Dong_Ha": 1,
        "Hue": 2,
        "Da_Nang": 3,
        "Tam_Ky": 4,
        "Quang_Ngai": 5,
    }

    frames = []
    # Duyệt qua từng city và toàn bộ file .csv trong thư mục 
    for city, loc_id in city_map.items():
        city_dir = RAW_DIR / city
        if not city_dir.exists():
            continue
        for f in sorted(city_dir.glob("*.csv")):
            print(f"[READ] {f}")
            frames.append(read_raw_file(f, loc_id))

    # Gộp tất cả thành 1 DataFrame
    full = pd.concat(frames, ignore_index=True)

    # Chuẩn hoá cơ bản (dải giá trị, loại trùng...)
    full = basic_clean(full)

    # Lưu snapshot "trước khi đảm bảo đủ trục giờ" để lập quality report
    before_grid = full.copy()

    # Bảo đảm đủ trục giờ + fill/interpolate theo quy tắc
    full = ensure_full_hour_grid_and_fill(full)

    # Ghi file processed gộp (tham khảo/backup)
    merged_out = PROC_DIR / "Fact_Weather_merged.csv"
    full.to_csv(merged_out, index=False)
    print(f"[DONE] Gộp & fill → {merged_out} ({len(full):,} dòng)")

    # Sinh Dim_DateTime
    dim_dt = make_dim_datetime(full)

    # Xuất staging + quality report
    fact_out = STAGE_DIR / "fact_weather.csv"
    dim_out  = STAGE_DIR / "dim_datetime.csv"
    qual_out = PROC_DIR / "quality_report.csv"

    full.to_csv(fact_out, index=False)
    dim_dt.to_csv(dim_out, index=False)
    quality_report(before_grid, full).to_csv(qual_out, index=False)

    print(f"[STAGING] fact_weather.csv  → {fact_out}")
    print(f"[STAGING] dim_datetime.csv → {dim_out}")
    print(f"[REPORT ] quality_report.csv → {qual_out}")

if __name__ == "__main__":
    main()
