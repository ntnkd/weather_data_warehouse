"""
Tải/lọc IBTrACS để lấy track bão khu vực Tây Bắc TBD (Basin=WP) và quanh miền Trung Việt Nam,thời gian 2018-2024, cho các phân tích mưa/bão.
"""

from __future__ import annotations
from pathlib import Path
import argparse
import io
import sys
import zipfile
import pandas as pd
import numpy as np
import requests
from datetime import datetime, timezone

# Đường dẫn & thư mục
ROOT = Path(__file__).resolve().parents[2]
PROC = ROOT / "data" / "processed" / "ibtracs"
PROC.mkdir(parents=True, exist_ok=True)

OUT_FACT = PROC / "fact_disaster.csv"
OUT_TRACK = PROC / "fact_disaster_track.csv"

# Cấu hình lọc
BASIN_CODE = "WP"                 # Tây Bắc Thái Bình Dương
LAT_MIN, LAT_MAX = 10.0, 22.0     # miền Trung VN (cửa sổ rộng)
LON_MIN, LON_MAX = 105.0, 115.0
START_DATE = "2018-01-01"
END_DATE   = "2024-12-31"

# URL CSV IBTrACS (v04)
IBTRACS_CSV_URL = (
    "https://www.ncei.noaa.gov/data/international-best-track-archive-for-climate-stewardship-ibtracs/"
    "v04r00/access/csv/ibtracs.WP.list.v04r00.csv"
)

# Một số tên cột IBTrACS thường gặp theo v04 
CANDIDATE_COLS = {
    "sid": ["SID", "Serial_Num"],
    "name": ["NAME", "Name"],
    "iso_time": ["ISO_TIME", "ISO_time", "iso_time"],
    "lat": ["LAT", "Lat", "Latitude"],
    "lon": ["LON", "Lon", "Longitude"],
    "basin": ["BASIN", "Basin"],
    "wmo_wind": ["WMO_WIND", "WMO_Wind"],
    "usa_wind": ["USA_WIND", "USA_Wind", "USA_WIND_MPH", "USA_WIND_KTS"],
    "wmo_pres": ["WMO_PRES", "WMO_Pressure"],
    "storm_type": ["STORM_TYPE", "Storm_Type"],
    "category": ["USA_SSHS", "CAT", "Category"],  # có thể trống/khác nhau giữa basin
}

# Map type_name → type_id 
# 1: Typhoon, 2: Tropical Storm, 3: Tropical Depression
TYPE_MAP = {"TY": 1, "SuperTY": 1, "TS": 2, "TD": 3}



# hàm chọn cột đầu tiên tồn tại trong DataFrame dựa trên danh sách tên ứng viên
def choose_col(df: pd.DataFrame, candidates: list[str]) -> str | None:
    for c in candidates:
        if c in df.columns:
            return c
        # Thử so khớp không phân biệt hoa/thường
        for dc in df.columns:
            if dc.lower() == c.lower():
                return dc
    return None

# hàm tải hoặc đọc file CSV IBTrACS
def load_ibtracs_csv(local_path: Path | None) -> pd.DataFrame:
    
    if local_path:
        print(f"[LOAD] Đọc IBTrACS từ file cục bộ: {local_path}")
        return pd.read_csv(local_path, low_memory=False)
    else:
        print(f"[DOWNLOAD] Tải IBTrACS CSV từ: {IBTRACS_CSV_URL}")
        r = requests.get(IBTRACS_CSV_URL, timeout=120)
        r.raise_for_status()
        data = r.content
        return pd.read_csv(io.BytesIO(data), low_memory=False)
    
# hàm đổi từ knots → m/s
def knots_to_ms(kn: float | int | None) -> float | None:
    if pd.isna(kn):
        return None
    try:
        return float(kn) * 0.514444
    except Exception:
        return None
    
# hàm phân loại bão theo ngưỡng gió
def classify_category(wind_kt: float | None) -> str | None:
    
    if wind_kt is None or pd.isna(wind_kt):
        return None
    w = float(wind_kt)
    if w < 34:
        return "TD"     # <34:  TD  (Tropical Depression)
    elif w < 64:
        return "TS"     # 34-63: TS (Tropical Storm)
    elif w < 130:
        return "TY"     # 64-129: TY (Typhoon)
    else:
        return "SuperTY"    # >=130: SuperTY (Super Typhoon)
    

# hàm chuẩn hoá tên cột IBTrACS
def normalize_columns(df: pd.DataFrame) -> pd.DataFrame:
    
    col_sid = choose_col(df, CANDIDATE_COLS["sid"])
    col_name = choose_col(df, CANDIDATE_COLS["name"])
    col_time = choose_col(df, CANDIDATE_COLS["iso_time"])
    col_lat = choose_col(df, CANDIDATE_COLS["lat"])
    col_lon = choose_col(df, CANDIDATE_COLS["lon"])
    col_basin = choose_col(df, CANDIDATE_COLS["basin"])
    col_wmo_wind = choose_col(df, CANDIDATE_COLS["wmo_wind"])
    col_usa_wind = choose_col(df, CANDIDATE_COLS["usa_wind"])
    col_wmo_pres = choose_col(df, CANDIDATE_COLS["wmo_pres"])
    col_storm_type = choose_col(df, CANDIDATE_COLS["storm_type"])
    col_cat = choose_col(df, CANDIDATE_COLS["category"])

    needed = [col_sid, col_name, col_time, col_lat, col_lon, col_basin]
    if any(c is None for c in needed):
        missing = [k for k, v in zip(["sid","name","iso_time","lat","lon","basin"], needed) if v is None]
        raise ValueError(f"Thiếu cột IBTrACS bắt buộc: {missing}")

    out = pd.DataFrame({
        "sid": df[col_sid],
        "name": df[col_name] if col_name else pd.NA,
        "iso_time": df[col_time],
        "lat": pd.to_numeric(df[col_lat], errors="coerce"),
        "lon": pd.to_numeric(df[col_lon], errors="coerce"),
        "basin": df[col_basin],
        "wmo_wind_kt": pd.to_numeric(df[col_wmo_wind], errors="coerce") if col_wmo_wind else pd.NA,
        "usa_wind_kt": pd.to_numeric(df[col_usa_wind], errors="coerce") if col_usa_wind else pd.NA,
        "wmo_pres_hpa": pd.to_numeric(df[col_wmo_pres], errors="coerce") if col_wmo_pres else pd.NA,
        "storm_type_raw": df[col_storm_type] if col_storm_type else pd.NA,
        "category_raw": df[col_cat] if col_cat else pd.NA,
        "source": "IBTrACS"
    })
    return out

#hàm lọc dữ liệu theo Basin, không gian, thời gian
def filter_wp_spacetime(df: pd.DataFrame) -> pd.DataFrame:
    # Chuẩn thời gian (UTC)
    df["track_dt"] = pd.to_datetime(df["iso_time"], utc=True, errors="coerce")

    # Lọc thời gian
    start = pd.Timestamp(START_DATE, tz="UTC")
    end = pd.Timestamp(END_DATE + " 23:59:59", tz="UTC")
    df = df[(df["track_dt"] >= start) & (df["track_dt"] <= end)]

    # Lọc Basin WP (cột basin trong IBTrACS thường là mã 2 ký tự, ví dụ 'WP')
    df = df[df["basin"].astype(str).str.upper().str.contains("WP")]

    # Lọc không gian (cửa sổ rộng để không bỏ sót)
    df = df[(df["lat"].between(LAT_MIN, LAT_MAX, inclusive="both")) &
            (df["lon"].between(LON_MIN, LON_MAX, inclusive="both"))]

    # Bỏ NA toạ độ/thời gian
    df = df.dropna(subset=["track_dt","lat","lon"])
    return df

# hàm xây dựng bảng track và bảng sự kiện từ DataFrame đã chuẩn hoá và lọc
def build_track_and_event_tables(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    
    # Chọn gió "tốt nhất" sẵn có: ưu tiên WMO_WIND, fallback USA_WIND
    df["wind_kt"] = df["wmo_wind_kt"].where(df["wmo_wind_kt"].notna(), df["usa_wind_kt"])
    df["wind_ms"] = df["wind_kt"].apply(knots_to_ms)
    # Suy ra category nếu thiếu
    cat_fill = df["category_raw"]
    df["category"] = np.where(cat_fill.notna() & (cat_fill.astype(str).str.len() > 0),
                              cat_fill.astype(str).str.upper(),
                              df["wind_kt"].apply(classify_category))

    # TRACK: mỗi điểm 3h của 1 SID
    # event_id: ánh xạ từ SID → id số nguyên (ổn định)
    unique_sid = pd.Series(df["sid"].unique()).sort_values().reset_index(drop=True)
    sid_to_event = {sid: i+1 for i, sid in enumerate(unique_sid)}  # event_id bắt đầu từ 1

    track = pd.DataFrame({
        "event_id": df["sid"].map(sid_to_event),
        "track_dt": df["track_dt"],
        "lat": df["lat"],
        "lon": df["lon"],
        "max_wind_ms": df["wind_ms"],
        "min_pressure_hpa": df["wmo_pres_hpa"],   # dùng WMO_PRES nếu có
        "category": df["category"],
        "source": df["source"],
        "sid": df["sid"],
        "name": df["name"],
    }).dropna(subset=["event_id","track_dt","lat","lon"])

    # EVENT: gộp theo SID
    agg = (
        df.groupby("sid", as_index=False)
          .agg(
              name=("name", "first"),
              basin=("basin", "first"),
              start_dt=("track_dt", "min"),
              end_dt=("track_dt", "max"),
              max_wind_kt=("wind_kt", "max"),
              min_pressure_hpa=("wmo_pres_hpa", "min"),
          )
    )
    agg["event_id"] = agg["sid"].map(sid_to_event)
    agg["max_wind_ms"] = agg["max_wind_kt"].apply(knots_to_ms)

    # type_id: từ category suy ra (dùng cực đại gió)
    agg["category"] = agg["max_wind_kt"].apply(classify_category)
    agg["type_id"] = agg["category"].map(TYPE_MAP).fillna(2).astype(int)  # mặc định TS nếu không rõ

    # Chuẩn cột cho fact_disaster
    fact = agg[[
        "event_id","type_id","name","basin","start_dt","end_dt",
        "max_wind_ms","min_pressure_hpa","sid"
    ]].copy()
    fact["source"] = "IBTrACS"

    # Chuẩn cột cho fact_disaster_track
    track = track[[
        "event_id","track_dt","lat","lon","max_wind_ms","min_pressure_hpa","category","source","sid","name"
    ]].sort_values(["event_id","track_dt"])

    return track, fact

def parse_args():
    ap = argparse.ArgumentParser(description="Fetch & filter IBTrACS (WP basin, VN mid-region box, 2018-2024)")
    ap.add_argument("--local", type=str, default=None,
                    help="Đường dẫn file CSV IBTrACS cục bộ (nếu đã tải). Nếu bỏ trống sẽ tải từ URL mặc định.")
    return ap.parse_args()

def main():
    args = parse_args()
    local_path = Path(args.local) if args.local else None

    # Đọc/tải IBTrACS
    df_raw = load_ibtracs_csv(local_path)

    # Chuẩn tên cột quan trọng
    df_norm = normalize_columns(df_raw)

    # Lọc Basin=WP + không gian + thời gian
    df_flt = filter_wp_spacetime(df_norm)

    # Sinh bảng track & event
    track, fact = build_track_and_event_tables(df_flt)

    # Ghi ra CSV cho pipeline Load
    OUT_TRACK.parent.mkdir(parents=True, exist_ok=True)
    track.to_csv(OUT_TRACK, index=False)
    fact.to_csv(OUT_FACT, index=False)

    print(f"[DONE] fact_disaster_track.csv → {OUT_TRACK} ({len(track):,} dòng)")
    print(f"[DONE] fact_disaster.csv      → {OUT_FACT} ({len(fact):,} sự kiện)")

if __name__ == "__main__":
    main()