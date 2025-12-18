# WEATHER DATA WAREHOUSE & AI FORECASTING SYSTEM

Phân tích – Dự báo – Trực quan hóa xu hướng thời tiết miền Trung Việt Nam


## Kiến trúc tổng thể hệ thống
Nguồn dữ liệu
   ↓
ETL / ELT
   ↓
PostgreSQL Data Warehouse
   ├── Fact Weather
   ├── Fact Disaster
   ├── Fact Forecast (AI)
   ↓
AI Forecasting (XGBoost)
   ↓
Power BI Dashboards

## Thiết kế Data Warehouse
1. Dimensions

dim_location: Thông tin địa lý (tỉnh, thành phố, tọa độ)

dim_datetime: Thời gian chuẩn hóa theo giờ (UTC)

dim_eventtype: Loại thiên tai (bão, áp thấp, lũ…)


2. Fact Tables

fact_weather: Dữ liệu thời tiết quan trắc theo giờ

fact_disaster_track: Track di chuyển bão

fact_impact: Mức độ ảnh hưởng bão theo địa điểm & thời gian

fact_weather_forecast: Kết quả dự đoán của AI



## Mô hình AI dự đoán thời tiết
1. Bài toán

Bài toán dự đoán được xác định là Time Series Regression, trong đó:

Input: dữ liệu thời tiết quá khứ + yếu tố thời gian
Output: giá trị thời tiết trong tương lai

2. Mô hình sử dụng

XGBoost Regressor

Lý do lựa chọn:

Hoạt động tốt với dữ liệu tabular
Không yêu cầu dữ liệu liên tục
Khả năng học quan hệ phi tuyến
Huấn luyện nhanh, dễ giải thích

3. Feature Engineering

Lag features: 1h, 3h, 6h, 24h

Rolling statistics:

Trung bình nhiệt độ
Tổng lượng mưa

Time features:

Giờ, ngày, tháng, quý
Mùa (phù hợp khí hậu Việt Nam)

Không gian:

location_id (đại diện khác biệt khí hậu vùng)

5.4 Đánh giá mô hình

Các chỉ số sử dụng:

MAE (Mean Absolute Error)
RMSE (Root Mean Squared Error)
R² Score

Kết quả dự đoán được lưu vào bảng fact_weather_forecast để phục vụ phân tích tiếp theo.

## Power BI Dashboards

Hệ thống Power BI gồm 7 trang phân tích chính:

Overview KPI:
Nhiệt độ, mưa, gió tổng quan

Xu hướng theo thời gian:
Theo tháng, năm

So sánh theo mùa:
Mùa mưa – mùa khô – chuyển mùa

So sánh giữa các tỉnh:
Xếp hạng theo nhiệt độ, mưa, gió

Thời tiết cực đoan:
Nắng nóng, mưa lớn, gió mạnh

Ảnh hưởng bão:
Tần suất & mức độ ảnh hưởng

Forecast vs Actual:
Đánh giá độ chính xác mô hình AI



## Cấu trúc thư mục (tham khảo)
📁weather_dw
    └── 📁data
        └── 📁processed
            ├── Fact_Weather_merged.csv
            ├── quality_report.csv
        └── 📁raw
            └── 📁ibtracs
                ├── dim_disaster.csv
                ├── fact_disaster_track.csv
            └── 📁openmeteo
                └── 📁Da_Nang
                └── 📁Dong_Ha
                └── 📁Hue
                └── 📁Quang_Ngai
                └── 📁Tam_Ky
        └── 📁staging
            ├── dim_datetime.csv
            ├── dim_disaster.csv
            ├── dim_eventtype.csv
            ├── dim_location.csv
            ├── fact_disaster_track.csv
            ├── fact_impact.csv
            ├── fact_weather.csv
    └── 📁etl
        └── 📁extract
            ├── fetch_ibtracs.py
            ├── fetch_openmeteo.py
        └── 📁load
            ├── load_to_postgres.py
            ├── tempCodeRunnerFile.py
        └── 📁transform
            ├── clean_ibtracs.py
            ├── clean_weather.py
    └── 📁Forecast
        ├── Weather Forecast.py
    └── 📁notebooks
    └── 📁utils
        ├── config.py
        ├── data_utils.py
        ├── db_utils.py
    ├── .env
    ├── README.md
    └── requirements.txt




## 🚀 Cài đặt và chạy

### 1. Chuẩn bị môi trường

```bash
# Clone repository
git clone <repository-url>
cd weather_dw

# Tạo virtual environment
python -m venv .venv

# Kích hoạt virtual environment
# Windows:
.venv\Scripts\activate
# Linux/Mac:
source .venv/bin/activate

# Cài đặt dependencies
pip install -r requirements.txt
```

### 2. Cấu hình database

```bash
# Tạo database PostgreSQL
createdb weather_d_w

# Chạy DDL scripts (nếu có)
psql -d weather_d_w -f db/ddl/schema.sql
```

### 3. Chạy ETL Pipeline

#### Extract - Thu thập dữ liệu

```bash
# Thu thập dữ liệu thời tiết (2018-2024)
python etl/extract/fetch_openmeteo.py 

# Thu thập dữ liệu bão
python etl/extract/fetch_ibtracs.py 
```

#### Transform - Xử lý dữ liệu

```bash
# Chuẩn hóa dữ liệu thời tiết
python etl/transform/clean_weather.py

# Xử lý dữ liệu bão
python etl/transform/clean_ibtracs.py
```

#### Load - Load vào database

```bash
# Load dữ liệu vào PostgreSQL
python etl/load/load_to_postgres.py
```

### Dự đoán

```bash
python Forecast/Weather Forecast.py
```
