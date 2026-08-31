# IEEE-57 disaster and restoration prototype

This is a concrete first electrical-simulation milestone:

`Hurricane Maria recovery context -> representative IEEE-57 contingency -> AC power flow at each restoration action -> measurable results`

## Methodological boundary

The included `maria_recovery_profile.csv` is a transparent *scenario reference* based on the reported approximately 80% immediate reduction in Puerto Rico nighttime lights after Hurricane Maria (Román et al., 2019). It is not component-level grid-failure data, and this prototype does **not** claim Hurricane Maria damaged specific IEEE-57 assets.

Instead, the code selects three high-loading non-bridge IEEE-57 lines from the intact AC base case and represents a severe stage by curtailing benchmark loads to approximately 20% demand availability. It then restores lines and demand in three staged actions. This makes the contingency repeatable, gives a real recovery curve, and keeps the benchmark connected for a demonstrable first run. The intermediate demand-pickup stages are engineering assumptions, explicitly not values extracted from the Maria dataset. A future GIS/damage module can replace `scenario.csv` with affected-asset output while preserving the simulation interface.

## Run

```bash
cd /home/sai-nivedh-26/Downloads/final-year
source final/bin/activate
python ieee57_disaster_restoration.py
```

Generated artifacts:

- `scenario.csv` — reproducible, editable outage/restoration actions.
- `outputs/restoration_results.csv` — AC-power-flow metrics for every stage.
- `outputs/restoration_summary.png` — mentor-ready voltage and recovery plots.

## Mentor summary

“The electrical simulation module runs IEEE-57 AC power flow in pandapower. We use Hurricane Maria’s satellite-derived electricity-recovery literature as a real-disaster reference for the intended progressive scenario, while keeping a clear separation from geographic asset mapping. The current prototype creates a reproducible representative contingency in IEEE-57 and quantitatively evaluates voltage and line-loading after each restoration action. The next stage is to replace the manual scenario interface with damage-affected assets from the GIS/Siamese-U-Net pipeline.”

## Citation

Román, M. O., et al. (2019). *Satellite-based assessment of electricity restoration efforts in Puerto Rico after Hurricane Maria.* PLOS ONE, 14(6), e0218883. https://doi.org/10.1371/journal.pone.0218883


## Quick note - existing download datascript won;t work ;

use this script : (get the token from sai)

```bash
export NASA_EARTHDATA_TOKEN='YOUR_LAADS_TOKEN'
```


```bash
wget -S \
  --header="Authorization: Bearer $NASA_EARTHDATA_TOKEN" \
  "https://ladsweb.modaps.eosdis.nasa.gov/archive/allData/5200/VNP46A2/2017/260/VNP46A2.A2017260.h11v07.002.2024325190637.h5" \
  -O test.h5
```


## for the simulationn - used couple of libraries from react libary (very basic tho, have to be updated with the dataset)

goto frontend/ directory

```bash
npm i
npm run dev
```
