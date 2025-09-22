

## Extract: Open-Meteo ERA5 (hourly)

```bash
# 1) Tạo venv (khuyến nghị)
python -m venv .venv && source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 2) Chạy fetch 2018–2024 cho 5 điểm
python etl/extract/fetch_openmeteo.py --start 2018 --end 2024

# 3) Transform dữ liệu
python etl/transform/clean_weather.py
