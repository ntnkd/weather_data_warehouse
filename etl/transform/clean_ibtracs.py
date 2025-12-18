from pathlib import Path
import pandas as pd
import numpy as np
from math import radians, sin, cos, sqrt, atan2

ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = ROOT / "data" / "raw" / "ibtracs"
STAGE_DIR = ROOT / "data" / "staging"
STAGE_DIR.mkdir(parents=True, exist_ok=True)

FACT_FILE = RAW_DIR / "dim_disaster.csv"
TRACK_FILE = RAW_DIR / "fact_disaster_track.csv"



STAGE_FACT = STAGE_DIR / "dim_disaster.csv"
STAGE_TRACK = STAGE_DIR / "fact_disaster_track.csv"
STAGE_EVENTTYPE = STAGE_DIR / "dim_eventtype.csv"
STAGE_IMPACT   = STAGE_DIR / "fact_impact.csv"


LOCATION_FILE = STAGE_DIR / "dim_location.csv"

# Hàm tính khoảng cách giữa 2 điểm (lat, lon)
def haversine(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    R = 6371.0  # bán kính Trái Đất (km)
    dlat = radians(lat2 - lat1)
    dlon = radians(lon2 - lon1)
    a = sin(dlat / 2)**2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(dlon / 2)**2
    c = 2 * atan2(sqrt(a), sqrt(1 - a))
    distance = R * c
    return round(distance, 3)  # giữ 3 chữ số thập phân là đủ

def clean_fact(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    # datetime → UTC
    for col in ["start_dt", "end_dt"]:
        if col in df.columns:
            df[col] = pd.to_datetime(df[col], utc=True, errors="coerce")
    
    # min_pressure hợp lý
    if "min_pressure_hpa" in df.columns:
        df.loc[(df["min_pressure_hpa"] < 800) | (df["min_pressure_hpa"] > 1100), "min_pressure_hpa"] = pd.NA
    return df


def clean_track(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    # datetime → UTC
    if "track_dt" in df.columns:
        df["track_dt"] = pd.to_datetime(df["track_dt"], utc=True, errors="coerce")
    # lat/lon hợp lý
    for col, minv, maxv in [("lat",-90,90), ("lon",-180,180)]:
        if col in df.columns:
            df.loc[(df[col]<minv) | (df[col]>maxv), col] = pd.NA
    # min_pressure hợp lý
    if "min_pressure_hpa" in df.columns:
        df.loc[(df["min_pressure_hpa"] < 800) | (df["min_pressure_hpa"] > 1100), "min_pressure_hpa"] = pd.NA
    # loại bỏ track point thiếu lat/lon
    if "lat" in df.columns and "lon" in df.columns:
        df = df.dropna(subset=["lat","lon"])
    return df

# Tạo bảng dim_eventtype 
def create_dim_eventtype() -> pd.DataFrame:
    data = [
        (1, "Typhoon", "Bão (≥ 118 km/h)"),
        (2, "Severe Tropical Storm", "Áp thấp nhiệt đới mạnh "),
        (3, "Tropical Storm", "Áp thấp nhiệt đới"),
        (4, "Tropical Depression", "Áp thấp nhiệt đới yếu "),
    ]
    df = pd.DataFrame(data, columns=["type_id", "type_name", "description"])
    
    return df

#Tính bearing (độ, từ Bắc, theo chiều kim đồng hồ) từ điểm 1 → điểm 2
def bearing(lat1, lon1, lat2, lon2):
    lat1, lon1, lat2, lon2 = map(radians, [lat1, lon1, lat2, lon2])
    dlon = lon2 - lon1
    y = sin(dlon) * cos(lat2)
    x = cos(lat1) * sin(lat2) - sin(lat1) * cos(lat2) * cos(dlon)
    brng = atan2(y, x)
    brng = np.degrees(brng)
    return round((brng + 360) % 360, 2)  # chuẩn hóa về 0-360

# Tạo bảng fact_impact 
def create_fact_impact(df_track: pd.DataFrame, df_location: pd.DataFrame, impact_radius_km: float = 500.0) -> pd.DataFrame:
    
    impacts = []

    # Chuẩn bị danh sách location
    loc_ids  = df_location["location_id"].values
    loc_lats = df_location["lat"].values
    loc_lons = df_location["lon"].values

    total = len(df_track) * len(df_location)
    print(f"   Tổng số bản ghi sẽ tạo: {total:,}")

    for _, row in df_track.iterrows():
        event_id   = row["event_id"]
        dt_utc     = row["track_dt"]
        storm_lat  = row["lat"]
        storm_lon  = row["lon"]

        # Tính cho TẤT CẢ các tỉnh (không lọc gì cả)
        for loc_id, lat2, lon2 in zip(loc_ids, loc_lats, loc_lons):
            dist = haversine(storm_lat, storm_lon, lat2, lon2)
            brng = bearing(storm_lat, storm_lon, lat2, lon2)
            affected = dist <= impact_radius_km

            impacts.append({
                "event_id":     event_id,
                "datetime_utc": dt_utc,
                "location_id":  int(loc_id),
                "distance_km":  round(dist, 3),
                "bearing_deg":  round(brng, 1),
                "affected":     bool(affected)        # True hoặc False
            })

    # Tạo DataFrame với đúng thứ tự cột, affected ở CUỐI
    df_impact = pd.DataFrame(impacts, columns=[
        "event_id",
        "datetime_utc",
        "location_id",
        "distance_km",
        "bearing_deg",
        "affected"           # ở cuối như bạn muốn
    ])

    # Sắp xếp đẹp
    df_impact = df_impact.sort_values(["event_id", "datetime_utc", "location_id"]).reset_index(drop=True)

    affected_count = df_impact["affected"].sum()
    print(f"   HOÀN THÀNH! Tạo {len(df_impact):,} bản ghi")
    print(f"       Trong đó affected = True : {affected_count:,} bản ghi (≤ {impact_radius_km} km)")
    print(f"                 affected = False: {len(df_impact) - affected_count:,} bản ghi")

    return df_impact


def main():

    # 1. Đọc dữ liệu
    df_fact     = pd.read_csv(FACT_FILE)
    df_track    = pd.read_csv(TRACK_FILE)
    df_location = pd.read_csv(LOCATION_FILE)

    # 2. DÙNG SID LÀM EVENT_ID DUY NHẤT CHO CẢ 2 BẢNG
    print(f"Trước khi sửa: dim_disaster có {df_fact['event_id'].nunique()} / {len(df_fact)} event_id duy nhất")

    # Gán event_id = sid cho dim_disaster
    df_fact['event_id'] = df_fact['sid']

    # Xử lý sid bị null (hiếm nhưng có)
    if df_fact['event_id'].isna().any():
        null_count = df_fact['event_id'].isna().sum()
        df_fact.loc[df_fact['event_id'].isna(), 'event_id'] = [
            f"SYNTHETIC_{i}" for i in range(900000, 900000 + null_count)
        ]

    # Loại trùng nếu có (an toàn)
    df_fact = df_fact.drop_duplicates(subset=['event_id'], keep='first')

    # 3. ĐỒNG BỘ event_id CHO BẢNG TRACK (QUAN TRỌNG NHẤT!)
    # Join để lấy event_id mới từ dim_disaster
    sid_to_eventid = df_fact.set_index('sid')['event_id'].to_dict()

    if 'sid' not in df_track.columns:
        raise ValueError("Cột 'sid' không tồn tại trong fact_disaster_track.csv! Kiểm tra file raw.")

    df_track['event_id'] = df_track['sid'].map(sid_to_eventid)

    # Kiểm tra xem có track nào không map được không
    missing = df_track['event_id'].isna().sum()
    if missing > 0:
        print(f"[CẢNH BÁO] Có {missing} track point không tìm thấy sid → sẽ bị loại")
        df_track = df_track.dropna(subset=['event_id'])

    print(f"Đồng bộ thành công! fact_track có {df_track['event_id'].nunique()} event_id duy nhất")

    # 4. Làm sạch dữ liệu
    df_fact_clean  = clean_fact(df_fact)
    df_track_clean = clean_track(df_track)

    # 5. Ghi staging
    df_fact_clean.to_csv(STAGE_FACT, index=False)
    df_track_clean.to_csv(STAGE_TRACK, index=False)

    # 6. Tạo dim_eventtype
    create_dim_eventtype().to_csv(STAGE_EVENTTYPE, index=False)

    # 7. TẠO FACT_IMPACT VỚI EVENT_ID ĐÚNG
    df_impact = create_fact_impact(df_track_clean, df_location, impact_radius_km=500.0)
    df_impact.to_csv(STAGE_IMPACT, index=False)

    print(f"\nTất cả file đã được lưu vào: {STAGE_DIR}")


if __name__ == "__main__":
    main()
