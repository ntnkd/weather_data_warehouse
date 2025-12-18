

from __future__ import annotations
import argparse
import csv
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List
import requests
import pandas as pd
from datetime import timezone, timedelta, datetime

UTC_PLUS_7 = timezone(timedelta(hours=7))

# ------------------------------
# Cấu hình đường dẫn
# ------------------------------
PROJECT_ROOT = Path(__file__).resolve().parents[2]  # weather_dw_project/
RAW_DIR = PROJECT_ROOT / "data" / "raw" / "openmeteo"
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"

# Endpoint API của Open-Meteo
OPENMETEO_URL = "https://archive-api.open-meteo.com/v1/era5"

# Các biến hourly cần lấy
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



# Thành phố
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


def ensure_dirs():
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    for c in CITIES:
        (RAW_DIR / c).mkdir(parents=True, exist_ok=True)

def build_url(lat: float, lon: float, start_date: str, end_date: str, hourly_vars: List[str]) -> str:
    params = {
        "latitude": lat,
        "longitude": lon,
        "start_date": start_date,
        "end_date": end_date,
        "timezone": "UTC",
        "format": "csv",
        "hourly": ",".join(hourly_vars),
    }
    parts = [f"{k}={v}" for k, v in params.items()]
    return f"{OPENMETEO_URL}?{'&'.join(parts)}"

def http_get_csv(url: str, retry: int = 5, backoff: float = 2.0) -> str:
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
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8", newline="")

def load_and_standardize(path: Path, location_id: int) -> pd.DataFrame:
    df = pd.read_csv(path)
    df.rename(columns=RENAME_MAP, inplace=True)
    df["datetime_utc"] = pd.to_datetime(df["datetime_utc"], utc=True)
    df["location_id"] = location_id
    df["source"] = "Open-Meteo"
    for col in FACT_COLS:
        if col not in df.columns:
            df[col] = pd.NA
    return df[FACT_COLS].sort_values(["location_id", "datetime_utc"])


# Tải dữ liệu raw
def fetch_city_period(city: City, start_date: datetime, end_date: datetime, hourly_vars: List[str]) -> Path:
    """Tải dữ liệu 1 city trong 1 khoảng ngày"""
    out_name = f"{start_date.strftime('%Y%m%d')}_{end_date.strftime('%Y%m%d')}.csv"
    out_path = RAW_DIR / city.name / out_name
    if out_path.exists() and out_path.stat().st_size > 0:
        return out_path

    url = build_url(city.lat, city.lon, start_date.strftime("%Y-%m-%d"), end_date.strftime("%Y-%m-%d"), hourly_vars)
    csv_text = http_get_csv(url)
    write_csv_text(out_path, csv_text)
    return out_path

def get_last_date(city_key: str) -> datetime:
    """Trả về ngày cuối cùng đã có dữ liệu cho city, có timezone UTC+7"""
    stage_file = PROCESSED_DIR / "Fact_Weather_hourly.csv"
    if not stage_file.exists():
        return datetime(2018, 1, 1, tzinfo=UTC_PLUS_7)  # bắt đầu từ 2018-01-01

    df = pd.read_csv(stage_file, parse_dates=["datetime_utc"])
    df_city = df[df["location_id"] == CITIES[city_key].location_id]
    if df_city.empty:
        return datetime(2018, 1, 1, tzinfo=UTC_PLUS_7)

    last_date = df_city["datetime_utc"].max()
    # Chuyển sang UTC+7 nếu chưa có timezone
    if last_date.tzinfo is None:
        last_date = last_date.replace(tzinfo=UTC_PLUS_7)
    return last_date

def fetch_all_incremental(cities: List[str], hourly_vars: List[str]) -> List[Path]:
    ensure_dirs()
    out_files = []
    for city_key in cities:
        city = CITIES[city_key]
        last_date = get_last_date(city_key)
        start_date = last_date + timedelta(days=1)
        end_date = datetime.now(UTC_PLUS_7)
        if start_date > end_date:
            print(f"[SKIP] {city.name} đã cập nhật tới {last_date.date()}")
            continue
        # Chia theo khoảng 365 ngày
        current_start = start_date
        while current_start <= end_date:
            current_end = min(current_start + timedelta(days=364), end_date)
            path = fetch_city_period(city, current_start, current_end, hourly_vars)
            out_files.append(path)
            print(f"[INCREMENTAL] {city.name}: {current_start} → {current_end}")
            current_start = current_end + timedelta(days=1)
    return out_files



# Merge tất cả raw → processed
def merge_to_processed(cities: List[str], downsample_2h: bool = False) -> Path:
    frames = []
    for city_key in cities:
        city = CITIES[city_key]
        raw_files = list((RAW_DIR / city.name).glob("*.csv"))
        for raw_path in raw_files:
            df = load_and_standardize(raw_path, city.location_id)
            frames.append(df)
    if not frames:
        raise RuntimeError("Không có dữ liệu để merge!")

    merged = pd.concat(frames, ignore_index=True)
    merged.sort_values(["location_id", "datetime_utc"], inplace=True)
    if downsample_2h:
        merged = merged[merged["datetime_utc"].dt.hour % 2 == 0].copy()
        out_name = "Fact_Weather_2hourly.csv"
    else:
        out_name = "Fact_Weather_hourly.csv"
    out_path = PROCESSED_DIR / out_name
    merged.to_csv(out_path, index=False)
    print(f"[DONE] {len(merged):,} rows → {out_path}")
    return out_path





def parse_args():
    parser = argparse.ArgumentParser(description="Tải dữ liệu Open-Meteo ERA5 (hourly)")
    parser.add_argument("--cities", nargs="*", default=list(CITIES.keys()))
    parser.add_argument("--vars", nargs="*", default=HOURLY_VARS)
    parser.add_argument("--downsample-2h", action="store_true")
    return parser.parse_args()

def main():
    args = parse_args()
    files = fetch_all_incremental(args.cities, args.vars)
    print(f"[INFO] Đã tải {len(files)} file raw.")
    merge_to_processed(args.cities, downsample_2h=args.downsample_2h)

if __name__ == "__main__":
    csv.field_size_limit(2**31 - 1)
    main()
