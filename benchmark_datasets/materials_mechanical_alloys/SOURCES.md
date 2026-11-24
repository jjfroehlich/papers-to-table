# Sources — `materials_mechanical_alloys`

Open-access physical-sciences & metallurgy / additive-manufacturing benchmark corpus (**8 PDFs, 10 scoped rows × 9 deterministic columns = 90 target cells**: `0` judge calls, `15/90` [`16.7%`] genuine `NOT_FOUND` cells, `12` Table-only numeric cells, and `10` visual stress–strain figure-panel cells; `dev_check_suite`, `dev_suite`, & `full_suite`).

Designed to prevent biomedical/genomics overfitting and rigorously test **multi-row alloy-state table lookup**, **unit conversion (`GPa → MPa`)**, **derived `L3` work-hardening ratios (`UTS / YS`)**, **visual stress–strain curve localization**, and **conditional abstention** (`NOT_FOUND` on compression-only tests, `850 °C` elevated-temperature-only tensile tests, and unannealed as-built/as-cast alloys).

## Included Open-Access Publications

| Row(s) | File | DOI | Venue | License | Audit Notes |
| :---: | :--- | :--- | :--- | :--- | :--- |
| 0, 1 | `ALLOY01.pdf` | `10.3390/met9030382` | *Metals* (MDPI) | CC BY 4.0 | Zhang et al. (2019): Row 0 (`X = 25`, Table 1 compression-only → 6 `NOT_FOUND`s) vs Row 1 (`X = 5` water-quenched 1000 °C, Table 2 Table-only `YS = 261.5`, `UTS = 558.3`, `El = 38.3%`, `Fig. 12`). |
| 2 | `ALLOY02.pdf` | `10.1038/s41467-020-16085-z` | *Nature Communications* | CC BY 4.0 | Du et al. (2020): Co-Cr-Ni-Al-Ti MEA (`CRAA`, `FCC, L12`), 700 °C final aging, `2.0 GPa → 2000 MPa` YS, `2.2 GPa → 2200 MPa` UTS, `13%` uniform elongation, `Fig. 1a`. |
| 3 | `ALLOY03.pdf` | `10.1016/j.matdes.2022.110976` | *Materials & Design* | CC BY 4.0 | Ekubaru et al. (2022): LPBF Scalmalloy `sample d0.04` (Table 2 Table-only `YS = 358`, `UTS = 388`, `El = 13.2%`, `UTS/YS = 1.08`; 35 °C stage preheat distractor → `NOT_FOUND`). |
| 4 | `ALLOY04.pdf` | `10.1016/j.actamat.2018.09.007` | *Acta Materialia* (author ms.) | Open Access | Ding et al. (2018): Duplex TiAl (`L10, HCP, B2`), 1250 °C heat treatment; tensile tests conducted solely at `850 °C` → 5 RT tensile `NOT_FOUND` cells. |
| 5 | `ALLOY05.pdf` | `10.1016/j.jallcom.2022.168465` | *J. Alloys Compd.* | Open Access | Yurchenko et al. (2023): Recrystallized `Nb40Ti40V20` RMEA (`BCC`), 1200 °C, `YS = 650`, `UTS = 700`, Table-only `El = 37.2%`, `Fig. 3a`. |
| 6 | `ALLOY06.pdf` | `10.1016/j.jallcom.2021.158714` | *J. Alloys Compd.* | CC BY 4.0 | Mair et al. (2021): As-built LPBF nano-CaB6 2024 Al (`FCC`), 200 °C plate-preheat distractor (`NOT_FOUND`), `YS = 348`, `UTS = 391`, `El = 12.6%`, `Fig. 10`. |
| 7, 8 | `ALLOY07.pdf` | `10.1016/j.jallcom.2024.175482` | *J. Alloys Compd.* (HAL ms.) | Open Access | Waqas et al. (2024): LPBF `Zn-0.4Li-0.4Cu` (`HCP`) — Row 7 as-built (`YS = 260`, `UTS = 296`, `El = 3.6%`) vs Row 8 vacuum-annealed 240 °C (Table-only `YS = 156`, `UTS = 201`, `El = 8.3%`). |
| 9 | `ALLOY08.pdf` | `10.1007/s11665-020-05334-3` | *J. Mater. Eng. Perform.* | CC BY 4.0 | Leicht et al. (2020): As-built LPBF 316L (`FCC`, 20 µm layer thickness), Table 5 exact `YS = 539`, `UTS = 606`, `El = 61%`, `Fig. 9`. |
