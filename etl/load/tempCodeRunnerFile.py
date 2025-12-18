from pathlib import Path
import pandas as pd
from sqlalchemy import create_engine, text

# Cấu hình kết nối PostgreSQL
PG_USER = "postgres"
PG_PASS = "ntnkd2206"
PG_HOST = "localhost"
PG_PORT = 5432
PG_DB   = "weather_d_w"

engine = create_engine(f"postgresql+psycopg2://{PG_USER}:{PG_PASS}@{PG_HOST}:{PG_PORT}/{PG_DB}")

# Mapping CSV → table + primary key hoặc cột kiểm tra trùng
# ------------------------------------------------------
TABLE_CONFIG = {
    # bảng thời tiết
    "data/staging/fact_weather.csv": {
        "table": "fact_weather",
        "key": ["location_id", "datetime_utc"]
    },

    # bảng Dimension DateTime
    "data/staging/dim_datetime.csv": {
        "table": "dim_datetime",
        "key": ["datetime_utc"]
    },

    # bảng Dimension Location
    "data/staging/dim_location.csv": {
        "table": "dim_location",
        "key": ["location_id"]
    },

    # bảng Dimension bão
    "data/staging/dim_disaster.csv": {
        "table": "dim_disaster",
        "key": ["event_id"]
    },

    # track bão
    "data/staging/fact_disaster_track.csv": {
        "table": "fact_disaster_track",
        "key": ["event_id", "track_dt"]
    },

    # bảng Dimension event type
    "data/staging/dim_eventtype.csv": {
        "table": "dim_eventtype",
        "key": ["type_id"]                    
    },

    # bảng fact impact
    "data/staging/fact_impact.csv": {
        "table": "fact_impact",
        "key": ["event_id", "datetime_utc", "location_id"]  
    },
}
# ------------------------------------------------------


def get_existing_keys(table: str, key_cols: list):
    """
    Lấy danh sách khóa hiện có trong PostgreSQL để tránh insert trùng.
    """
    key_sql = ", ".join(key_cols)

    sql = text(f"SELECT {key_sql} FROM {table}")

    try:
        df = pd.read_sql(sql, engine)
        return df
    except Exception:
        print(f"[INFO] Table '{table}' chưa tồn tại → sẽ tạo mới.")
        return pd.DataFrame(columns=key_cols)


def incremental_insert(df_new: pd.DataFrame, table: str, key_cols: list):
    """
    Chỉ insert các dòng chưa có trong bảng.
    """

    df_exist = get_existing_keys(table, key_cols)

    if df_exist.empty:
        # bảng chưa tồn tại → insert tất cả
        df_new.to_sql(table, engine, if_exists="append", index=False)
        print(f"[INSERT] {len(df_new):,} dòng → {table} (bảng mới)")
        return

    # Join để tìm dòng mới
    merged = df_new.merge(df_exist, on=key_cols, how="left", indicator=True)
    df_only_new = merged[merged["_merge"] == "left_only"].drop(columns=["_merge"])

    if df_only_new.empty:
        print(f"[SKIP] Không có dữ liệu mới cho bảng {table}")
        return

    df_only_new.to_sql(table, engine, if_exists="append", index=False)
    print(f"[INSERT] {len(df_only_new):,} dòng mới → {table}")


def main():
    for csv_file, cfg in TABLE_CONFIG.items():
        path = Path(csv_file)
        if not path.exists():
            print(f"[SKIP] Không tìm thấy file: {csv_file}")
            continue

        table = cfg["table"]
        key_cols = cfg["key"]

        print(f"\n[LOAD] {csv_file} → table {table}")

        df_new = pd.read_csv(path)

        # Chuẩn datetime nếu có
        for col in df_new.columns:
            if "dt" in col or "time" in col:
                try:
                    df_new[col] = pd.to_datetime(df_new[col], utc=True)
                except:
                    pass

        incremental_insert(df_new, table, key_cols)


if __name__ == "__main__":
    main()