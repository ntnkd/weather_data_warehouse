# Weather Data Warehouse

Hệ thống Data Warehouse thu thập, xử lý và phân tích dữ liệu thời tiết cho 5 tỉnh thành miền Trung Việt Nam (2018-2024).

## 📊 Tổng quan

Dự án xây dựng một hệ thống Data Warehouse hoàn chỉnh để:
- Thu thập dữ liệu thời tiết từ **Open-Meteo ERA5** (hourly data)
- Thu thập dữ liệu bão từ **IBTrACS** (tropical cyclone tracks)
- Xử lý và chuẩn hóa dữ liệu
- Load vào PostgreSQL với schema chuẩn
- Tạo các view cho Power BI dashboard

## 🏗️ Kiến trúc hệ thống

```
weather_dw/
├── data/                    # Dữ liệu
│   ├── raw/                 # Dữ liệu thô
│   │   ├── openmeteo/       # Dữ liệu thời tiết từ Open-Meteo
│   │   └── ibtracs/         # Dữ liệu bão từ IBTrACS
│   ├── staging/             # Dữ liệu staging
│   └── processed/           # Dữ liệu đã xử lý
├── etl/                     # ETL Pipeline
│   ├── extract/            # Extract scripts
│   ├── transform/          # Transform scripts
│   └── load/               # Load scripts
├── db/                     # Database schema
│   ├── ddl/                # Data Definition Language
│   ├── dml/                # Data Manipulation Language
│   └── seeds/              # Seed data
├── reports/                # Báo cáo và dashboard
│   ├── dashboards/         # Power BI dashboards
│   ├── figures/            # Biểu đồ và hình ảnh
│   └── sql_queries/        # SQL queries
└── utils/                  # Utilities
    ├── config.py           # Cấu hình
    ├── data_utils.py       # Tiện ích xử lý dữ liệu
    └── db_utils.py         # Tiện ích database
```

## 🎯 Dữ liệu thu thập

### Thời tiết (Open-Meteo ERA5)
- **5 tỉnh thành**: Đông Hà, Huế, Quảng Ngãi, Tam Kỳ, Đà Nẵng
- **Thời gian**: 2018-2024 (hourly data)
- **Biến số**:
  - Nhiệt độ (°C)
  - Độ ẩm (%)
  - Lượng mưa (mm)
  - Tốc độ gió (m/s)
  - Hướng gió (°)
  - Độ che mây (%)
  - Áp suất (hPa)
  - Mã thời tiết (WMO)

### Bão (IBTrACS)
- **Dữ liệu bão**: Track, intensity, category
- **Thời gian**: 2018-2024
- **Thông tin**: Tên bão, vị trí, cường độ, áp suất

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
createdb weather_dw

# Chạy DDL scripts (nếu có)
psql -d weather_dw -f db/ddl/schema.sql
```

### 3. Chạy ETL Pipeline

#### Extract - Thu thập dữ liệu

```bash
# Thu thập dữ liệu thời tiết (2018-2024)
python etl/extract/fetch_openmeteo.py --start 2018 --end 2024

# Thu thập dữ liệu bão
python etl/extract/fetch_ibtracs.py --start 2018 --end 2024
```

#### Transform - Xử lý dữ liệu

```bash
# Chuẩn hóa dữ liệu thời tiết
python etl/transform/clean_weather.py

# Xử lý dữ liệu bão
python etl/transform/clean_disaster.py
```

#### Load - Load vào database

```bash
# Load dữ liệu vào PostgreSQL
python etl/load/load_to_postgres.py
```

### 4. Chạy toàn bộ pipeline

```bash
# Chạy ETL pipeline hoàn chỉnh
python etl/pipeline.py
```

## 📊 Database Schema

### Dimension Tables
- **dim_location**: Thông tin địa điểm (5 tỉnh thành)
- **dim_date**: Thông tin ngày tháng
- **dim_month**: Thông tin tháng và mùa
- **dim_eventtype**: Loại sự kiện thời tiết

### Fact Tables
- **fact_weather**: Dữ liệu thời tiết hourly
- **fact_disaster**: Thông tin bão
- **fact_disaster_track**: Track bão theo thời gian
- **fact_impact**: Ảnh hưởng bão đến các địa điểm

### Materialized Views
- **mv_weather_daily**: Tổng hợp dữ liệu theo ngày
- **mv_weather_monthly**: Tổng hợp dữ liệu theo tháng
- **mv_weather_impact_daily**: Ảnh hưởng bão theo ngày

### Power BI Views
- **vw_pbi_daily**: View cho dashboard xu hướng thời tiết
- **vw_pbi_monthly**: View cho dashboard mùa vụ
- **vw_pbi_impact_daily**: View cho dashboard ảnh hưởng bão

## 📈 Power BI Dashboard

### Trang 1: Xu hướng thời tiết (Daily)
- Biểu đồ nhiệt độ, mưa, gió theo ngày
- So sánh giữa các tỉnh thành
- Xu hướng thời tiết theo thời gian

### Trang 2: Mùa vụ & xu hướng tháng (Monthly)
- Phân tích theo mùa (Xuân, Hạ, Thu, Đông)
- So sánh với dữ liệu khí hậu (climatology)
- Xu hướng tháng và năm

### Trang 3: Ảnh hưởng bão (Impact Analysis)
- Phân tích ảnh hưởng bão đến các địa điểm
- So sánh thời tiết khi có bão vs không có bão
- Track bão và cường độ

## 🛠️ Công nghệ sử dụng

- **Python**: ETL pipeline, data processing
- **PostgreSQL**: Data warehouse
- **Pandas**: Data manipulation
- **Requests**: API calls
- **Power BI**: Visualization và dashboard

## 📁 Cấu trúc dữ liệu

### Raw Data
```
data/raw/
├── openmeteo/
│   ├── Da_Nang/
│   │   ├── 2018.csv
│   │   ├── 2019.csv
│   │   └── ...
│   ├── Dong_Ha/
│   └── ...
└── ibtracs/
    ├── fact_disaster.csv
    └── fact_disaster_track.csv
```

### Processed Data
```
data/processed/
├── Fact_Weather_merged.csv
├── quality_report.csv
└── ibtracs/
    ├── fact_disaster.csv
    └── fact_disaster_track.csv
```







