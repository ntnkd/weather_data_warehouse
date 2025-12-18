import pandas as pd
import numpy as np
from sqlalchemy import create_engine, text
from xgboost import XGBRegressor
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
import warnings
warnings.filterwarnings('ignore')

# =====================================================
# DATABASE CONNECTION
# =====================================================
DB_URL = "postgresql://postgres:ntnkd2206@localhost:5432/weather_d_w"
engine = create_engine(DB_URL)

# =====================================================
# LOAD DATA
# =====================================================
print(" Đang tải dữ liệu từ database...")

QUERY = """
SELECT
    w.location_id,
    w.datetime_utc,
    w.temp_c,
    w.rain_mm,
    w.windspeed_ms,
    w.humidity_pct,
    w.pressure_hpa,
    w.cloud_pct,
    d.hour,
    d.day,
    d.month,
    d.quarter,
    d.season
FROM fact_weather w
JOIN dim_datetime d
    ON w.datetime_utc = d.datetime_utc
WHERE w.temp_c IS NOT NULL
  AND w.rain_mm IS NOT NULL
  AND w.windspeed_ms IS NOT NULL
ORDER BY w.location_id, w.datetime_utc
"""

df = pd.read_sql(QUERY, engine)
print(f" Đã tải {len(df):,} dòng dữ liệu")

# =====================================================
# ENCODE SEASON (Miền Trung VN)
# =====================================================
season_map = {
    "MuaNhieu": 1,        # Mùa mưa nhiều (5-10)
    "MuaBao_DongBac": 2,  # Mùa bão/đông bắc (11,12,1)
    "ChuyenMua": 3        # Chuyển mùa (2-4)
}
df["season_encoded"] = df["season"].map(season_map).fillna(1)

# =====================================================
# SORT DATA (RẤT QUAN TRỌNG)
# =====================================================
df = df.sort_values(["location_id", "datetime_utc"]).reset_index(drop=True)

# =====================================================
# FEATURE ENGINEERING – LAG FEATURES
# =====================================================
print(" Đang tạo lag features...")

LAGS = [1, 3, 6, 24]  # Thêm lag 24h (1 ngày trước)

for lag in LAGS:
    df[f"temp_lag_{lag}"] = df.groupby("location_id")["temp_c"].shift(lag)
    df[f"rain_lag_{lag}"] = df.groupby("location_id")["rain_mm"].shift(lag)
    df[f"wind_lag_{lag}"] = df.groupby("location_id")["windspeed_ms"].shift(lag)

# =====================================================
# ROLLING STATISTICS (trung bình động)
# =====================================================
print(" Đang tạo rolling statistics...")

for window in [6, 24]:
    df[f"temp_rolling_mean_{window}"] = df.groupby("location_id")["temp_c"].transform(
        lambda x: x.rolling(window=window, min_periods=1).mean()
    )
    df[f"rain_rolling_sum_{window}"] = df.groupby("location_id")["rain_mm"].transform(
        lambda x: x.rolling(window=window, min_periods=1).sum()
    )

# =====================================================
# DROP NA (SAU KHI TẠO LAG)
# =====================================================
print(f" Trước khi drop NA: {len(df):,} dòng")
df = df.dropna().reset_index(drop=True)
print(f" Sau khi drop NA: {len(df):,} dòng")

if len(df) < 1000:
    raise ValueError(" Dữ liệu quá ít sau khi tạo lag features! Cần ít nhất 1000 dòng.")

# =====================================================
# TRAIN / TEST SPLIT (80/20)
# =====================================================
df = df.sort_values("datetime_utc").reset_index(drop=True)

split_idx = int(len(df) * 0.8)
train_df = df.iloc[:split_idx].copy()
test_df  = df.iloc[split_idx:].copy()

print(f"\n Train: {len(train_df):,} dòng")
print(f" Test:  {len(test_df):,} dòng")
print(f" Train period: {train_df['datetime_utc'].min()} → {train_df['datetime_utc'].max()}")
print(f" Test period:  {test_df['datetime_utc'].min()} → {test_df['datetime_utc'].max()}")

# =====================================================
# TRAINING FUNCTION
# =====================================================
def train_xgb(X_train, y_train, label="Model"):
    print(f"\n Đang train {label}...")
    model = XGBRegressor(
        n_estimators=300,
        max_depth=6,
        learning_rate=0.05,
        subsample=0.8,
        colsample_bytree=0.8,
        objective="reg:squarederror",
        random_state=42,
        n_jobs=-1
    )
    model.fit(X_train, y_train, verbose=False)
    print(f" {label} training complete!")
    return model

# =====================================================
# FEATURES
# =====================================================
FEATURES_TEMP = [
    "location_id", "hour", "day", "month", "quarter", "season_encoded",
    "humidity_pct", "pressure_hpa", "cloud_pct",
    "temp_lag_1", "temp_lag_3", "temp_lag_6", "temp_lag_24",
    "temp_rolling_mean_6", "temp_rolling_mean_24"
]

FEATURES_RAIN = [
    "location_id", "hour", "day", "month", "season_encoded",
    "humidity_pct", "cloud_pct", "pressure_hpa",
    "rain_lag_1", "rain_lag_3", "rain_lag_6", "rain_lag_24",
    "rain_rolling_sum_6", "rain_rolling_sum_24"
]

FEATURES_WIND = [
    "location_id", "hour", "day", "month", "season_encoded",
    "pressure_hpa", "cloud_pct",
    "wind_lag_1", "wind_lag_3", "wind_lag_6", "wind_lag_24"
]

# =====================================================
# TRAIN MODELS
# =====================================================

print(" BẮT ĐẦU TRAINING MODELS")


model_temp = train_xgb(train_df[FEATURES_TEMP], train_df["temp_c"], "Temperature Model")
model_rain = train_xgb(train_df[FEATURES_RAIN], train_df["rain_mm"], "Rainfall Model")
model_wind = train_xgb(train_df[FEATURES_WIND], train_df["windspeed_ms"], "Wind Speed Model")

# =====================================================
# EVALUATION
# =====================================================
def evaluate(model, X_test, y_test, label):
    pred = model.predict(X_test)
    mae = mean_absolute_error(y_test, pred)
    rmse = np.sqrt(mean_squared_error(y_test, pred))
    r2 = r2_score(y_test, pred)
    
    print(f"\n {label}:")
    print(f"   MAE:  {mae:.3f}")
    print(f"   RMSE: {rmse:.3f}")
    print(f"   R²:   {r2:.3f}")
    
    return pred



pred_temp = evaluate(model_temp, test_df[FEATURES_TEMP], test_df["temp_c"], "Temperature")
pred_rain = evaluate(model_rain, test_df[FEATURES_RAIN], test_df["rain_mm"], "Rainfall")
pred_wind = evaluate(model_wind, test_df[FEATURES_WIND], test_df["windspeed_ms"], "Wind Speed")

# =====================================================
# SAVE FORECAST RESULTS
# =====================================================


forecast_df = test_df[["location_id", "datetime_utc"]].copy()

forecast_df["actual_temp_c"] = test_df["temp_c"].values
forecast_df["forecast_temp_c"] = pred_temp

forecast_df["actual_rain_mm"] = test_df["rain_mm"].values
forecast_df["forecast_rain_mm"] = pred_rain

forecast_df["actual_windspeed_ms"] = test_df["windspeed_ms"].values
forecast_df["forecast_windspeed_ms"] = pred_wind

forecast_df["model_name"] = "XGBoost"
forecast_df["forecast_created_at"] = pd.Timestamp.now(tz="UTC")

# Tạo bảng nếu chưa tồn tại, sau đó xóa dữ liệu cũ
with engine.begin() as conn:
    # Tạo bảng nếu chưa có
    conn.execute(text("""
        CREATE TABLE IF NOT EXISTS fact_weather_forecast (
            location_id INTEGER NOT NULL,
            datetime_utc TIMESTAMP WITH TIME ZONE NOT NULL,
            actual_temp_c DOUBLE PRECISION,
            forecast_temp_c DOUBLE PRECISION,
            actual_rain_mm DOUBLE PRECISION,
            forecast_rain_mm DOUBLE PRECISION,
            actual_windspeed_ms DOUBLE PRECISION,
            forecast_windspeed_ms DOUBLE PRECISION,
            model_name VARCHAR(50),
            forecast_created_at TIMESTAMP WITH TIME ZONE,
            PRIMARY KEY (location_id, datetime_utc, model_name)
        )
    """))
    
    # Xóa dữ liệu cũ của model này
    conn.execute(text("DELETE FROM fact_weather_forecast WHERE model_name = 'XGBoost'"))

print(" Bảng fact_weather_forecast đã sẵn sàng")

# Insert dữ liệu mới
forecast_df.to_sql(
    "fact_weather_forecast",
    engine,
    if_exists="append",
    index=False
)

print(f" Đã lưu {len(forecast_df):,} dòng dự đoán vào fact_weather_forecast")

# =====================================================
# FEATURE IMPORTANCE
# =====================================================


def show_feature_importance(model, features, label):
    importance = pd.DataFrame({
        'feature': features,
        'importance': model.feature_importances_
    }).sort_values('importance', ascending=False).head(10)
    
    print(f"\n{label}:")
    for idx, row in importance.iterrows():
        print(f"   {row['feature']:30s}: {row['importance']:.4f}")

show_feature_importance(model_temp, FEATURES_TEMP, "Temperature Model")
show_feature_importance(model_rain, FEATURES_RAIN, "Rainfall Model")
show_feature_importance(model_wind, FEATURES_WIND, "Wind Speed Model")

