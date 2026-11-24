# Sources — `single_cell_transcriptomics`

Locked holdout single-cell transcriptomics corpus adapted from the Svensson et al. (`nxn.se/single-cell-studies/data.tsv`) benchmark (**5 Open-Access PDFs × 10 columns = 50 target cells**: 45 deterministic `L1`–`L4a` cells including 5 visual figure-panel cells + 5 `L4b` `atomic_checklist` cells; `holdout_suite` & `full_suite`).

Tests **Svensson's `L3` counting rules** (post-QC transcriptome cells vs pre-QC raw counts `13,759 → 7,585`, multi-region sample summation `709 + 290 = 999`), **reference-accession disambiguation** (new GEO/SRA accession vs cited prior datasets `GSE108892`/`GSE128423`/`GSE98816`), **visual embedding figure-panel localization**, and **`L4a` methodological claim verification**.

## Included Open-Access Publications

| Row | File | PMCID | DOI | Venue / Template | License | Audit Notes |
| :---: | :--- | :--- | :--- | :--- | :--- | :--- |
| 0 | `PMC7250475.pdf` | PMC7250475 | `10.1371/journal.pbio.3000705` | *PLOS Biology* | CC BY 4.0 | Shi et al. (2020): 57,180 cells, 11 clusters, mean 2,762 genes/cell (`Median UMI = NOT_FOUND`), `GSE131094`, 3D UMAP in `Fig. 2A`. |
| 1 | `PMC6167054.pdf` | PMC6167054 | `10.7554/eLife.39636` | *eLife* (typeset) | CC BY 4.0 | Hepler et al. (2018): 1,045 cells, 4 clusters (1A, 1B, 2, 3), median 3,278 genes/cell, median 10,879 UMIs/cell, `GSE111588`, tSNE in `Fig. 1B`. |
| 2 | `PMC7220380.pdf` | PMC7220380 | `10.7554/eLife.54695` | *eLife* (author manuscript) | CC BY 4.0 | Zhong et al. (2020): 7,585 post-QC mesenchymal cells (13,759 pre-QC distractor), 9 clusters, median 2,686 genes/cell, median 12,215 UMIs/cell, `GSE145477`, `Fig. 1B`. |
| 3 | `PMC6812963.pdf` | PMC6812963 | `10.7554/eLife.49424` | *eLife* (typeset) | CC BY 4.0 | Ren et al. (2019): Smart-seq2 (non-UMI → `Median UMI = NOT_FOUND`), `709 + 290 = 999` serotonin neurons, 11 clusters, ~10,000 genes/cell, `GSE135132`, `Fig. 1B`. |
| 4 | `PMC9246368.pdf` | PMC9246368 | `10.7554/eLife.76707` | *eLife* (author manuscript) | CC BY 4.0 | Sun et al. (2022): ~7,000 vessel-organoid cells, 9 main cell types (`Fig. 2A`), `SRP338043`, only QC bounds `200-7000` reported (`genes/cell` & `UMI/cell` = `NOT_FOUND`). |
