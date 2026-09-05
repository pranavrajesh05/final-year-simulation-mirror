# NASA Black Marble setup

1. Create or sign in to [NASA Earthdata Login](https://urs.earthdata.nasa.gov/).
2. On your profile, choose **Generate Token**, then **Generate Token** again and use **Show Token** to copy it. Tokens expire after 60 days.
3. In a terminal, run the following—replace the placeholder but do not put the token in Python files or Git:

```bash
cd /home/sai-nivedh-26/Downloads/final-year
source final/bin/activate
export NASA_EARTHDATA_TOKEN='PASTE_TOKEN_HERE'
pip install h5py requests
python download_nasa_black_marble.py --step-days 7
```

The weekly run is a quick authentication/data check. Once it works, run this for the daily September 20, 2017 to March 20, 2018 series:

```bash
python download_nasa_black_marble.py --step-days 1
python maria_data_driven_restoration.py --recovery-csv data/nasa_black_marble_pr_daily.csv
```

NASA’s `VNP46A2` is daily, gap-filled, moonlight- and atmosphere-corrected nighttime-light data. The downloader crops Puerto Rico’s bounding box from tile `h11v07`, calculates valid-pixel mean radiance, and normalizes each observation relative to September 17, 2017. This is a satellite electricity-recovery *proxy*, not a count of customers restored.
