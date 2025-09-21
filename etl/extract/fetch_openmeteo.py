
"""
Script tải dữ liệu thời tiết (hourly) từ Open-Meteo ERA5 Archive API

"""

from __future__ import annotations
import argparse
import csv
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Iterable
import requests
import pandas as pd

# ------------------------------
# Đường dẫn thư mục project
# ------------------------------
PROJECT_ROOT = Path(__file__).resolve().parents[2]  # weather_dw_project/
RAW_DIR = PROJECT_ROOT / "data" / "raw" / "openmeteo"
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"

# Endpoint API của Open-Meteo
OPENMETEO_URL = "https://archive-api.open-meteo.com/v1/era5"

# Các biến hourly cần lấy (gọn nhưng đủ cho mưa bão)
HOURLY_VARS = [
    "temperature_2m",       # nhiệt độ (°C)
    "relative_humidity_2m", # độ ẩm (%)
    "precipitation",        # lượng mưa (mm)
    "windspeed_10m",        # tốc độ gió (m/s)
    "winddirection_10m",    # hướng gió (°)
    "cloudcover",           # độ che mây (%)
    "surface_pressure",     # áp suất mặt đất (hPa)
    "weathercode",          # mã hiện tượng (mưa, bão...)
]

# ------------------------------
# Khai báo thành phố (lat/lon)
# ------------------------------
@dataclass(frozen=True)
class City:
    location_id: int
    name: str
    lat: float
    lon: float

CITIES: Dict[str, City] = {
    "Dong_Ha":   City(1, "Dong_Ha",    16.8162, 107.1003),
    "Hue":       City(2, "Hue",        16.4637, 107.5848),
    "Da_Nang":   City(3, "Da_Nang",    16.0748, 108.2237),
    "Tam_Ky":    City(4, "Tam_Ky",     15.5736, 108.474),
    "Quang_Ngai":City(5, "Quang_Ngai", 15.1214, 108.8044),
}

# Map cột từ API → Fact_Weather
RENAME_MAP = {
    "time": "datetime_utc",
    "temperature_2m": "temp_c",
    "relative_humidity_2m": "humidity_pct",
    "precipitation": "rain_mm",
    "windspeed_10m": "windspeed_ms",
    "winddirection_10m": "wind_dir_deg",
    "surface_pressure": "pressure_hpa",
    "cloudcover": "cloud_pct",
    "weathercode": "weather_code",
}

# Cột chuẩn Fact_Weather
FACT_COLS = [
    "datetime_utc",
    "location_id",
    "temp_c",
    "rain_mm",
    "humidity_pct",
    "windspeed_ms",
    "wind_dir_deg",
    "pressure_hpa",
    "cloud_pct",
    "weather_code",
    "source",
]

# ------------------------------
# Hàm tiện ích
# ------------------------------

def ensure_dirs():
    """Tạo sẵn các thư mục data/raw/openmeteo và data/processed"""
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    for c in CITIES:
        (RAW_DIR / c).mkdir(parents=True, exist_ok=True)

def chunk_years(start_year: int, end_year: int) -> Iterable[int]:
    """Tạo list các năm từ start → end"""
    if end_year < start_year:
        raise ValueError("end_year phải >= start_year")
    return range(start_year, end_year + 1)

def build_url(lat: float, lon: float, year: int, hourly_vars: List[str]) -> str:
    """Sinh URL API Open-Meteo cho 1 tọa độ + 1 năm"""
    params = {
        "latitude": lat,
        "longitude": lon,
        "start_date": f"{year}-01-01",
        "end_date": f"{year}-12-31",
        "timezone": "UTC",
        "format": "csv",
        "hourly": ",".join(hourly_vars),
    }
    parts = [f"{k}={v}" for k, v in params.items()]
    return f"{OPENMETEO_URL}?{'&'.join(parts)}"

def http_get_csv(url: str, retry: int = 5, backoff: float = 2.0) -> str:
    """
    Gọi GET CSV từ API với retry nếu bị 429/5xx.
    """
    for attempt in range(retry):
        resp = requests.get(url, timeout=60)
        if resp.status_code == 200 and resp.text.strip():
            return resp.text
        if resp.status_code in (429, 500, 502, 503, 504):
            sleep_s = backoff * (2 ** attempt)
            time.sleep(sleep_s)
            continue
        resp.raise_for_status()
    raise RuntimeError(f"Lỗi sau {retry} lần gọi: {url}")

def write_csv_text(path: Path, content: str):
    """Lưu chuỗi CSV xuống file"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8", newline="")

def load_and_standardize(path: Path, location_id: int) -> pd.DataFrame:
    """
    Đọc CSV raw → chuẩn hóa cột → thêm location_id, source
    """
    df = pd.read_csv(path)
    df.rename(columns=RENAME_MAP, inplace=True)
    df["datetime_utc"] = pd.to_datetime(df["datetime_utc"], utc=True)
    df["location_id"] = location_id
    df["source"] = "Open-Meteo"
    # Bổ sung cột nếu thiếu
    for col in FACT_COLS:
        if col not in df.columns:
            df[col] = pd.NA
    return df[FACT_COLS].sort_values(["location_id", "datetime_utc"])

def filter_every_2h(df: pd.DataFrame) -> pd.DataFrame:
    """Giữ bản ghi cách 2 giờ một lần (00,02,04,...)"""
    return df[df["datetime_utc"].dt.hour % 2 == 0].copy()

# ------------------------------
# Các hàm chính
# ------------------------------

def fetch_city_year(city: City, year: int, hourly_vars: List[str]) -> Path:
    """Tải dữ liệu 1 city trong 1 năm"""
    url = build_url(city.lat, city.lon, year, hourly_vars)
    out_path = RAW_DIR / city.name / f"{year}.csv"
    if out_path.exists() and out_path.stat().st_size > 0:
        return out_path
    csv_text = http_get_csv(url)
    write_csv_text(out_path, csv_text)
    return out_path

def fetch_all(cities: List[str], start_year: int, end_year: int, hourly_vars: List[str]) -> List[Path]:
    """Tải tất cả city + năm"""
    ensure_dirs()
    out_files: List[Path] = []
    for city_key in cities:
        city = CITIES[city_key]
        for year in chunk_years(start_year, end_year):
            path = fetch_city_year(city, year, hourly_vars)
            out_files.append(path)
            print(f"[OK] {city.name} {year} → {path}")
    return out_files

def merge_to_processed(cities: List[str], start_year: int, end_year: int, downsample_2h: bool = False) -> Path:
    """Gộp các file raw → 1 file processed (hourly hoặc 2hourly)"""
    frames = []
    for city_key in cities:
        city = CITIES[city_key]
        for year in chunk_years(start_year, end_year):
            raw_path = RAW_DIR / city.name / f"{year}.csv"
            if not raw_path.exists():
                print(f"[WARN] Thiếu file {raw_path}; skip", file=sys.stderr)
                continue
            df = load_and_standardize(raw_path, city.location_id)
            frames.append(df)
    if not frames:
        raise RuntimeError("Không có dữ liệu để merge!")
    merged = pd.concat(frames, ignore_index=True)
    merged.sort_values(["location_id", "datetime_utc"], inplace=True)

    if downsample_2h:
        merged = filter_every_2h(merged)
        out_name = f"Fact_Weather_2hourly_{start_year}_{end_year}.csv"
    else:
        out_name = f"Fact_Weather_hourly_{start_year}_{end_year}.csv"

    out_path = PROCESSED_DIR / out_name
    merged.to_csv(out_path, index=False)
    print(f"[DONE] {len(merged):,} rows → {out_path}")
    return out_path

# ------------------------------
# CLI (command-line interface)
# ------------------------------

def parse_args():
    parser = argparse.ArgumentParser(description="Tải dữ liệu Open-Meteo ERA5 (hourly)")
    parser.add_argument("--start", type=int, required=True, help="Năm bắt đầu, ví dụ: 2018")
    parser.add_argument("--end", type=int, required=True, help="Năm kết thúc, ví dụ: 2024")
    parser.add_argument("--cities", nargs="*", default=list(CITIES.keys()),
                        help=f"Chọn city, mặc định lấy tất cả: {list(CITIES.keys())}")
    parser.add_argument("--vars", nargs="*", default=HOURLY_VARS,
                        help=f"Danh sách biến hourly (mặc định: {HOURLY_VARS})")
    parser.add_argument("--downsample-2h", action="store_true",
                        help="Nếu bật, chỉ lấy mỗi 2 giờ (00,02,04,...)")
    return parser.parse_args()

def main():
    args = parse_args()
    for c in args.cities:
        if c not in CITIES:
            raise ValueError(f"City '{c}' không hợp lệ. Valid: {list(CITIES.keys())}")
    print(f"Đang tải {args.start}–{args.end} cho cities: {args.cities}")
    files = fetch_all(args.cities, args.start, args.end, args.vars)
    print(f"[INFO] Đã tải {len(files)} file raw.")
    merge_to_processed(args.cities, args.start, args.end, downsample_2h=args.downsample_2h)

if __name__ == "__main__":
    csv.field_size_limit(2**31 - 1)  # tránh lỗi khi đọc file lớn
    main()
