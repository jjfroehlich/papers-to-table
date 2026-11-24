# Sources — `electrochemical_energy_storage`

Locked holdout physical-sciences & electrochemistry / battery-engineering benchmark corpus (**8 Open-Access PDFs × 10 columns = 80 target cells**: `72` deterministic `L1`–`L4a` cells including `8` visual cycling-figure cells + `8` `L4b` `atomic_checklist` mechanism cells; `13/80` [`16.25%`] genuine `NOT_FOUND` cells; `holdout_suite` & `full_suite`).

Designed to test **cross-domain physical-chemistry generalization**, **half-cell vs. full-cell & gravimetric (`mAh/g`) vs. areal (`mAh/cm2`) unit discipline**, **derived `ICE = 100 - irr-CE` calculation**, **visual cycling-plot localization**, **`L4a` mechanistic/spectroscopic claim verification** (`supported`, `partially_supported`, `contradicted`, `not_found`), and **`L4b` atomic-checklist synthesis**.

## Included Open-Access Publications

| Row | File | On-Disk DOI | Venue / Version | License | Audit Notes |
| :---: | :--- | :--- | :--- | :--- | :--- |
| 0 | `BATT01.pdf` | `10.21203/rs.3.rs-494431/v1` | *Research Square* preprint (*Nat. Commun.* `10.1038/s41467-021-26947-9`) | CC BY 4.0 | Guo et al. (2021): FCOF film on Zn (`BET = 723 m2/g`, `130 mAh/g` at 3 C, `92%` retention after `1000` cycles, `Fig. 5a`; `ICE = NOT_FOUND`). |
| 1 | `BATT02.pdf` | `10.21203/rs.3.rs-45279/v1` | *Research Square* preprint (*Nat. Commun.* `10.1038/s41467-021-21683-6`) | CC BY 4.0 | Huang et al. (2020): Anode-free NMC-111//Cu (`ICE = 100 - 10.4 = 89.6%`, `20` cycles in `Fig. 4a`; areal capacity only & retention in Fig. S5a → `NOT_FOUND`). |
| 2 | `BATT03.pdf` | `10.1038/s41467-022-28793-9` | *Nature Communications* | CC BY 4.0 | Li et al. (2022): `Li1.2Mn0.6Ni0.2O2-δ` cathode (`240 mAh/g` for `120` cycles at 50 mA/g, `Fig. 2e`; `BET`, `ICE`, & numerical `%` retention `NOT_FOUND`). |
| 3 | `BATT04.pdf` | `10.1021/acsami.4c02734` | *ACS Appl. Mater. Interfaces* | CC BY 4.0 | Li et al. (2024): Switchgrass hard carbon `HC-HT220` (`BET = 19.96`, `ICE = 84.84%`, `313.4 mAh/g`, `98.4%` after `100` cycles, `Fig. 4b`; claim `contradicted`). |
| 4 | `BATT05.pdf` | `10.20517/energymater.2025.08` | *Energy Materials* (OAE) | CC BY 4.0 | Lim et al. (2025): Lignin hard carbon `LF-1300C` (`ICE = 74%`, `261 mAh/g` reversible at 0.2 C, `84%` after `100` cycles at 0.5 C, `Fig. 6d`; `BET = NOT_FOUND`). |
| 5 | `BATT06.pdf` | `10.1016/j.nanoen.2020.104657` | *Nano Energy* (accepted ms.) | Open Access | Ai et al. (2020): `Si@COF` artificial SEI (`BET = 89`, `ICE = 82%`, `1864 mAh/g` at 2000 mA/g, `60%` retention after `1000` cycles, `Fig. 4i`). |
| 6 | `BATT07.pdf` | `10.1021/jacs.1c09006` | *J. Am. Chem. Soc.* (author ms.) | Open Access | Chen et al. (2021): `4 M LiFSI/DEE` electrolyte in `Li||NMC811` (`182` cycles until `80%` retention, `Fig. 5a`; steric vs Lewis-basicity claim `contradicted`). |
| 7 | `BATT08.pdf` | `10.1007/s43538-022-00101-5` | *arXiv* (`2208.10911`) / *Proc. INSA* | Open Access | Mudgal et al. (2022): Janus `MoSeTe` SIB anode (`231 mAh/g` 2nd-cycle discharge at 50 mA/g, `30%` retention after `10` cycles, `Fig. 3e`; `partially_supported`). |
