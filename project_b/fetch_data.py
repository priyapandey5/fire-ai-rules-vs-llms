from pathlib import Path
import pandas as pd
import requests

DATA_PATH = Path("data/nyc_311_2023.parquet")
SOCRATA_URL = "https://data.cityofnewyork.us/resource/erm2-nwe9.json"

COLUMNS = [
    "unique_key",
    "created_date",
    "closed_date",
    "agency",
    "agency_name",
    "complaint_type",
    "descriptor",
    "incident_zip",
    "borough",
    "status",
    "resolution_description",
    "latitude",
    "longitude",
]


def fetch_nyc_311_2023(limit: int = 25_000, force: bool = False) -> pd.DataFrame:
    """Fetches 2023 NYC 311 Service Requests via Socrata API and caches locally."""
    DATA_PATH.parent.mkdir(parents=True, exist_ok=True)
    if DATA_PATH.exists() and not force:
        return pd.read_parquet(DATA_PATH)

    print(f"Downloading {limit:,} records from NYC Open Data (2023)...", flush=True)
    params = {
        "$select": ",".join(COLUMNS),
        "$where": "created_date >= '2023-01-01T00:00:00' AND created_date <= '2023-12-31T23:59:59'",
        "$order": "created_date ASC",
        "$limit": limit,
    }
    resp = requests.get(SOCRATA_URL, params=params, timeout=60)
    resp.raise_for_status()
    rows = resp.json()

    df = pd.DataFrame(rows)
    for col in COLUMNS:
        if col not in df.columns:
            df[col] = None
    df = df[COLUMNS]

    for num_col in ["latitude", "longitude"]:
        df[num_col] = pd.to_numeric(df[num_col], errors="coerce")

    df.to_parquet(DATA_PATH, index=False)
    print(f"Saved {len(df):,} rows to {DATA_PATH}", flush=True)
    return df


if __name__ == "__main__":
    df = fetch_nyc_311_2023()
    print(df.head(3).to_string())