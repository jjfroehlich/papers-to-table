# Benchmark Datasets

Curated benchmark datasets live at the repository root under `benchmark_datasets/`.

## Gold datasets for eval scoring

Each canonical dataset under `benchmark_datasets/` carries:

- `table_template.csv`: app-facing input table with stable `row_id` / `row_index`, paper metadata, optional `is_row_scope=true` scoping columns, and blank target cells.
- `schema.csv`: extraction schema used by the main app (aligned symmetrically with `eval_schema.json`, including optional `is_row_scope`).
- `table_gold.csv`: human-curated, PDF-audited answer table (with explicit `NOT_FOUND` sentinels strictly reserved for unreported/omitted open-world values, `"not_addressed"` for untested `L4a` claims, and explicit closed-world negative values where governed by protocol/scope descriptions).
- `eval_schema.json`: complexity tiers (`L1`–`L4b`), deterministic aliases/tolerances, `multi_value` set flags, and paper-specific `cell_checklists` rubrics.
- `SOURCES.md`: publication DOIs/PMCIDs, venues, licenses, and audit notes.
- `audit_report.json` and `controls/`: offline CPU audit report plus `within_paper_distractor` and `numeric_perturbation` negative-control tables generated via `python scripts/papers_to_table.py exec python scripts/audit_benchmarks.py --all --generate-controls --write-report`.
- `pdfs/`: source PDFs for the benchmark (`57` PDFs across `9` datasets, `64` rows, and `666` target cells).

### Canonical 9-dataset corpus & disjoint DEV / HOLDOUT suites (`tools/optimizer/configs/benchmark_suites.json`)

| Dataset | Partition & Suite Membership | PDFs | Rows | Cells | Grading Breakdown |
| :--- | :--- | :---: | :---: | :---: | :--- |
| `covid19_ct_cohorts` | `DEV` (`dev_check_suite` [80 det], `dev_suite`, `full_suite`) | 8 | 8 | 88 | 80 deterministic (`L1`–`L3`, `16` `NOT_FOUND`) + 8 `L4b` checklist (clinical conclusion/limitation) |
| `multi_experiment_claims` | `DEV` (`dev_fast_suite` & `dev_check_suite` [60 det], `dev_suite`, `full_suite`) | 5 | 10 | 80 | 60 deterministic (`is_row_scope=true`, `L2`–`L4a` incl. `not_addressed`, `8` `NOT_FOUND`) + 20 `L4b` checklist (experiment-scoped conclusion & caveat) |
| `materials_mechanical_alloys` | `DEV` (`dev_check_suite` [100 det], `dev_suite`, `full_suite`) | 8 | 10 | 110 | 100 deterministic (`is_row_scope=true`, `10` visual, closed-world annealing vs. `15` `NOT_FOUND`) + 10 `L4b` checklist (mechanism claim, incl. `1` `NOT_FOUND`) |
| `genome_editing_tools` | `DEV` (`smoke_suite` & `dev_check_suite` [50 det], `dev_suite`, `full_suite`) | 5 | 5 | 55 | 50 deterministic (incl. `10` visual cells, off-target closed-world check, `5` `NOT_FOUND`) + 5 `L4b` checklist |
| `massively_parallel_reporter_assays` | `DEV` (`dev_fast_suite` & `dev_check_suite` [55 det], `dev_suite`, `full_suite`) | 5 | 5 | 60 | 55 deterministic (`L1`–`L3`, `multi_value`, closed-world `Uses UMI`, `6` `NOT_FOUND`) + 5 `L4b` checklist |
| `road_ecology_crossings` | `HOLDOUT` (`holdout_suite`, `full_suite`) | 8 | 8 | 80 | 64 deterministic (`L1`–`L3`, `20` `NOT_FOUND`) + 16 `L4b` checklist |
| `electrochemical_energy_storage` | `HOLDOUT` (`holdout_suite`, `full_suite`) | 8 | 8 | 88 | 80 deterministic (`L1`–`L4a`, `8` visual, full/pouch-cell closed-world check, `13` `NOT_FOUND`) + 8 `L4b` checklist |
| `spatial_transcriptomics` | `HOLDOUT` (`holdout_suite`, `full_suite`) | 5 | 5 | 55 | 45 deterministic (incl. `5` visual cells, `multi_value`, three-state `Uses UMI`, `5` `NOT_FOUND`) + 10 `L4b` checklist |
| `single_cell_transcriptomics` | `HOLDOUT` (`holdout_suite`, `full_suite`) | 5 | 5 | 50 | 45 deterministic (`L1`–`L4a` incl. `not_addressed`, `5` visual, `4` `NOT_FOUND`) + 5 `L4b` checklist |

- **`smoke_suite`** (`50` deterministic cells incl. `10` visual cells across `5` PDFs, `0` judge calls): `genome_editing_tools_det`.
- **`dev_fast_suite`** (`115` deterministic cells across `10` PDFs, `0` judge calls): `multi_experiment_claims_det` (60) + `massively_parallel_reporter_assays_det` (55).
- **`dev_check_suite`** (`345` deterministic cells, `0` judge calls across `31` PDFs): `covid19_ct_cohorts_det` (80) + `multi_experiment_claims_det` (60) + `materials_mechanical_alloys_det` (100) + `genome_editing_tools_det` (50) + `massively_parallel_reporter_assays_det` (55).
- **`dev_suite`** (`393` cells across `31` PDFs: `345` deterministic + `48` `L4b` [`12.2%`]): all 5 `DEV` datasets including `L4b` `atomic_checklist_v2` author-claim columns.
- **`holdout_suite`** (`273` cells across `26` PDFs: `234` deterministic + `39` `L4b` [`14.3%`] — **100% disjoint from `DEV`**): `road_ecology_crossings` (80) + `electrochemical_energy_storage` (88) + `spatial_transcriptomics` (55) + `single_cell_transcriptomics` (50).
- **`full_suite`** (`666` cells across `57` PDFs & `7` domains): all 9 canonical datasets (`579` deterministic [`86.9%`] + `87` `L4b` `atomic_checklist_v2` [`13.1%`], with `93` [`14.0%`] genuine `NOT_FOUND` cells).

## Interpreting benchmark scores

Nearly 87% of target cells (`579 / 666`) are graded deterministically (unit/percent/dispersion-normalized numbers with numeric/interval tolerances, canonical categories + aliases, order-insensitive `multi_value` sets with contiguous numeric range coalescing, booleans including mixed-outcome closed-world protocol-absence checks, `NOT_FOUND` abstention strictly separated from `L4a` `"not_addressed"` claim verdicts, and deterministic figure-panel rules), while the remaining `87` synthesis & author-claim cells (`L4b`) are graded with `atomic_checklist_v2`, combining continuous fractional facet recall across 2–4 paper-specific `cell_checklists` items with an explicit faithfulness/attribution check (penalizing contradiction, fabrication, prior-work misattribution, or scope inflation) and mean per-item multi-judge consensus.

### 9-Dataset Local Model Comparison (November 2026, 5 Open-Weights Models, `Q4_K_M`)

![9-dataset 5-model local comparison](../plots/20261130_9dataset_release/9dataset_scores_all_candidates.png)

*Content correctness across all 9 canonical datasets (`5` `DEV` + `4` `HOLDOUT`, `atomic_checklist_v2` 2-judge `L4b` panel on RTX 3090 24 GB, `temperature=0.0`, all 5 models post-Batch-1 `Q4_K_M`). `qwen/qwen3.8-27b` leads at `86.74%` cell-weighted (`86.32%` unweighted, `666/666` cells, `198.9m`), closely followed by `thinkingmachines/inkling-2-mini` (`85.70%` cell-weighted / `85.00%` unweighted, `665/666` cells — #1 on 4 of 9 domains), `google/gemma-4-26b-a4b` (`78.77%`, `664/666` cells, `135.1m`), `google/gemma-4-e4b` (`63.25%`, `666/666` cells, `122.7m`), and `mistralai/ministral-3-14b-reasoning` (`60.81%`, `666/666` cells, `164.1m`). Calibration controls on the right separate cleanly: gold control `100.0%`, within-paper distractor `15.6%`, and `L4b` claim perturbation `0.0%` across all 5 `DEV` datasets.*

| Model (`Q4_K_M`) | Params | Scored Cells | Cell-Weighted Mean | Unweighted 9-Domain | `DEV` (`5` domains) | `HOLDOUT` (`4` domains) | Runtime | Notes |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| `qwen/qwen3.8-27b` | 27B | 666 / 666 | **86.74%** | 86.32% | 86.03% | **87.76%** | 198.9m | Post-Batch-1 default (`q38d2` + single-instance `q38c1` + `q38h4`) |
| `thinkingmachines/inkling-2-mini` | 26.4B | 665 / 666 | **85.70%** | 85.00% | 85.97% | 85.32% | 385.5m | Post-Batch-1 (`#1` on 4 of 9 domains) |
| `google/gemma-4-26b-a4b` | 26B-A4B | 664 / 666 | **78.77%** | 78.48% | 80.66% | 76.04% | 135.1m | Post-Batch-1 (`+6.69 pp` vs. pre-Batch-1 baseline) |
| `google/gemma-4-e4b` | 7.5B | 666 / 666 | 63.25% | 62.73% | 63.53% | 62.85% | 122.7m | Post-Batch-1 compact `<16 GB` VRAM tier |
| `mistralai/ministral-3-14b-reasoning` | 14B | 666 / 666 | 60.81% | 60.22% | 61.11% | 60.38% | 164.1m | Post-Batch-1 |

*All 5 open-weights models were evaluated apples-to-apples on post-Batch-1 code with `Q4_K_M` weights (`0` crashes, `0` failed benchmarks) and automatic `model_file`/`model_params` provenance capture.*

![Per-dataset 9-domain breakdown across DEV and HOLDOUT](../plots/20261130_9dataset_release/9dataset_per_dataset_breakdown.png)

*Per-dataset content correctness across all 5 `DEV` and 4 `HOLDOUT` domains for all 5 local open-weights models (`Q4_K_M`).*

## Controls

Active optimizer studies wire per-dataset positive and negative controls directly from each dataset directory:

- `benchmark_datasets/<dataset>/table_gold.csv`: positive control (`ext_gold`), human-curated answer table achieving `1.00` content correctness.
- `benchmark_datasets/<dataset>/controls/table_gold_within_paper_distractor.csv`: negative control (`ext_within_paper_distractor`), plausible within-paper distractor substitution.
- `benchmark_datasets/<dataset>/controls/table_gold_numeric_perturbation.csv`: negative control (`ext_numeric_perturbation`), out-of-tolerance numeric perturbation.

Historical 3-dataset comparison archives (`20260517_gold`, `20260710_gold_word_shuffle`, `20260710_gold_cross_field`) also remain under `benchmark_datasets/data/` for historical plots.

## Commercial agents (historical June 2026 3-dataset run)

For the June 2026 3-dataset comparison plot below, the same prompt was used in the Codex App:

- `benchmark_datasets/data/20260517_ext_codex` Codex default.
- `benchmark_datasets/data/20260517_ext_kitchin` Codex with skill "scientific-data-extraction" (https://github.com/jkitchin/skillz/tree/main/skills/research/scientific-data-extraction, commit 3e74b2f).
- `benchmark_datasets/data/20260517_ext_agentkit` Codex with our skill "papers-to-table-agent-kit", which includes an interface for human-review, from this repo.

Each folder is organized by replicate:

```text
rep1/{benchmark_name}_filled.csv
rep2/{benchmark_name}_filled.csv
rep3/{benchmark_name}_filled.csv
```

## Alternative local-agents fail
Local agent systems such as Hermes or Codex running with local models could be an alternative. Unfortunately all attempts failed and either errored or stopped after a fraction of the task.

![Completed papers-to-table benchmark scores compared with failed Codex Local and Hermes Local attempts](../plots/20260615_004637_compare_models_plots_v2/20260615_004637_compare_models_plots_v2_compare_to_local_agents.jpg)

*Papers-to-table enables long-running extractions with local LLMs, while the tested Codex Local and Hermes Local configurations did not complete a scorable extraction. Content-correctness [Eval scores](eval.md) for completed local papers-to-table runs in optimizer run `20260615_004637_compare_models`. Numbers above the boxes give mean scores to one decimal percentage point. “Failed” means the specific Codex App and Hermes configurations described below produced no complete scorable result.*

These local-agent attempts used the same installed GGUF variants as the papers-to-table comparison. See the [model quantization table](optimizer.md#model-quantization): Gemma 12B QAT used `Q4_0`; regular Gemma 12B, Gemma 26B A4B, and Qwen 3.6 27B used `Q4_K_M`.

- **Codex App with local models**

    Failed so far. Codex App v26.707.31123 was tested with `google/gemma-4-12b-qat`, `google/gemma-4-12b`, and `qwen/qwen3.6-27b`. Using the same prompt as for the commercial agents above. Configurations included 32K and 64K contexts and different tool-calling limits. Runs usually stopped before filling target information and frequently reported connection errors in the response stream. No complete scorable result was produced.

- **Hermes with local models**

    Failed so far. Hermes v0.18.2 was used out of the box, without additional customization, with `google/gemma-4-12b-qat` and `google/gemma-4-26b-a4b`. Using the same prompt as for the commercial agents above. Runs failed by being unable to establish a reliable Python PDF-text extraction workflow despite PyMuPDF being installed, entering repetitive output loops, or declaring completion after only 1-3 of 31 columns (about 3-10% of the attempted task). No complete scorable result was produced.

## Gold datasets tables in detail


<details class="gold-table-details">
<summary>COVID-19 CT &amp; biomarker cohorts gold table</summary>

<div class="gold-table-scroll">
<table>
<thead>
<tr>
<th>row_id</th>
<th>row_index</th>
<th>Title</th>
<th>Authors</th>
<th>Publication Year</th>
<th>DOI</th>
<th>Country</th>
<th>Study design</th>
<th>Total patients (N)</th>
<th>CT classification scheme</th>
<th>Male patients (%)</th>
<th>Mean or median age (years)</th>
<th>RT-PCR positive patients (N)</th>
<th>RT-PCR COVID-19 prevalence (%)</th>
<th>CT slice thickness (mm)</th>
<th>Inter-observer kappa (CT scheme)</th>
</tr>
</thead>
<tbody>
<tr>
<td>row_975e20cecacb</td>
<td>0</td>
<td>Chest CT accuracy in the diagnosis of SARS-CoV-2 infection: initial experience in a cancer center</td>
<td>Barbosa PNVP; Bitencourt AGV; de Miranda GD; Almeida MFA; Chojniak R</td>
<td>2020</td>
<td>10.1590/0100-3984.2020.0040</td>
<td>Brazil</td>
<td>Retrospective</td>
<td>91</td>
<td>RSNA</td>
<td>60.4</td>
<td>58.2</td>
<td>25</td>
<td>27.5</td>
<td>NOT_FOUND</td>
<td>NOT_FOUND</td>
</tr>
<tr>
<td>row_5e409178a63c</td>
<td>1</td>
<td>Chest CT Diagnosis of COVID-19: Accuracy using CO-RADS and CT-Involvement Scoring</td>
<td>Van Berkel B; Vandevenne J; Coursier K; Alberts V; Van Offenwert J; Verduyckt J; Grieten M; Siemons W; Verswijvel G</td>
<td>2021</td>
<td>10.5334/jbsr.2342</td>
<td>Belgium</td>
<td>Retrospective</td>
<td>200</td>
<td>CO-RADS</td>
<td>48</td>
<td>67.3</td>
<td>68</td>
<td>34.0</td>
<td>1</td>
<td>0.613</td>
</tr>
<tr>
<td>row_0681ff3cef57</td>
<td>2</td>
<td>Preoperative computerized tomography screening for COVID-19 pneumonia in asymptomatic patients: experiences from two centers</td>
<td>Gümüs T; Kabaoglu ZU; Coskun B; Kartal F; Artukoglu F; Atasoy KC</td>
<td>2020</td>
<td>10.21203/rs.3.rs-63660/v1</td>
<td>Turkey</td>
<td>Retrospective</td>
<td>218</td>
<td>RSNA</td>
<td>52.3</td>
<td>56</td>
<td>3</td>
<td>1.4</td>
<td>1-1.5</td>
<td>NOT_FOUND</td>
</tr>
<tr>
<td>row_45a2e0e144b2</td>
<td>3</td>
<td>CO-RADS: A Categorical CT Assessment Scheme for Patients Suspected of Having COVID-19-Definition and Evaluation</td>
<td>Prokop M; van Everdingen W; van Rees Vellinga T; Quarles van Ufford H; Stöger L; Beenen L; Geurts B; Gietema H; Krdzalic J; Schaefer-Prokop C; van Ginneken B; Brink M</td>
<td>2020</td>
<td>10.1148/radiol.2020201473</td>
<td>Netherlands</td>
<td>NOT_FOUND</td>
<td>105</td>
<td>CO-RADS</td>
<td>58</td>
<td>62</td>
<td>53</td>
<td>50.5</td>
<td>NOT_FOUND</td>
<td>0.47</td>
</tr>
<tr>
<td>row_6af65aa96779</td>
<td>4</td>
<td>Chest CT in the Emergency Department for Diagnosis of COVID-19 Pneumonia: Dutch Experience</td>
<td>Schalekamp S; Bleeker-Rovers CP; Beenen LFM; Quarles van Ufford HME; Gietema HA; Stöger JL; Harris V; Reijers MHE; Rahamat-Langendoen J; Korevaar DA; Smits LP; Korteweg C; van Rees Vellinga TFD; Vermaat M; Stassen PM; Scheper H; Wijnakker R; Borm FJ; Dofferhoff ASM; Prokop M</td>
<td>2021</td>
<td>10.1148/radiol.2020203465</td>
<td>Netherlands</td>
<td>Retrospective</td>
<td>1070</td>
<td>CO-RADS</td>
<td>58.5</td>
<td>66</td>
<td>536</td>
<td>50.1</td>
<td>NOT_FOUND</td>
<td>NOT_FOUND</td>
</tr>
<tr>
<td>row_44005c36a68d</td>
<td>5</td>
<td>Correlation of Chest CT and RT-PCR Testing for Coronavirus Disease 2019 (COVID-19) in China: A Report of 1014 Cases</td>
<td>Ai T; Yang Z; Hou H; Zhan C; Chen C; Lv W; Tao Q; Sun Z; Xia L</td>
<td>2020</td>
<td>10.1148/radiol.2020200642</td>
<td>China</td>
<td>Retrospective</td>
<td>1014</td>
<td>NOT_FOUND</td>
<td>46</td>
<td>51</td>
<td>601</td>
<td>59</td>
<td>0.625-1.250</td>
<td>NOT_FOUND</td>
</tr>
<tr>
<td>row_a116d88039e1</td>
<td>6</td>
<td>Antibody responses to SARS-CoV-2 in patients of novel coronavirus disease 2019</td>
<td>Zhao J; Yuan Q; Wang H; Liu W; Liao X; Su Y; Wang X; Yuan J; Li T; Li J; Qian S; Hong C; Wang F; Liu Y; Wang Z; He Q; Li Z; He B; Zhang T; Fu Y; Ge S; Liu L; Zhang J; Xia N; Zhang Z</td>
<td>2020</td>
<td>10.1101/2020.03.02.20030189</td>
<td>China</td>
<td>NOT_FOUND</td>
<td>173</td>
<td>NOT_FOUND</td>
<td>48.6</td>
<td>48</td>
<td>173</td>
<td>100</td>
<td>NOT_FOUND</td>
<td>NOT_FOUND</td>
</tr>
<tr>
<td>row_ae054f52a97b</td>
<td>7</td>
<td>Longitudinal characteristics of lymphocyte responses and cytokine profiles in the peripheral blood of SARS-CoV-2 infected patients</td>
<td>Liu J; Li S; Liu J; Liang B; Wang X; Wang H; Li W; Tong Q; Yi J; Zhao L; Xiong L; Guo C; Tian J; Luo J; Yao J; Pang R; Shen H; Peng C; Liu T; Zhang Q; Lu J; Wang X; Zheng X; Wu Z; Yang D; Zheng X</td>
<td>2020</td>
<td>10.1101/2020.02.16.20023671</td>
<td>China</td>
<td>Retrospective</td>
<td>40</td>
<td>NOT_FOUND</td>
<td>37.5</td>
<td>48.7</td>
<td>40</td>
<td>100</td>
<td>NOT_FOUND</td>
<td>NOT_FOUND</td>
</tr>
</tbody>
</table>
</div>
</details>

<details class="gold-table-details">
<summary>Multi-experiment scoped claims gold table</summary>

<div class="gold-table-scroll">
<table>
<thead>
<tr>
<th>row_id</th>
<th>row_index</th>
<th>Title</th>
<th>Authors</th>
<th>Publication Year</th>
<th>DOI</th>
<th>Target Experiment</th>
<th>Target Claim</th>
<th>Analyzed participants (N)</th>
<th>Between-subject groups (N)</th>
<th>Mean participant age (years)</th>
<th>Female participants (N)</th>
<th>Primary cue or task modality</th>
<th>Target claim verdict</th>
</tr>
</thead>
<tbody>
<tr>
<td>row_503432f66d43</td>
<td>0</td>
<td>Perception of Body Ownership Is Driven by Bayesian Sensory Inference</td>
<td>Samad M; Chung AJ; Shams L</td>
<td>2015</td>
<td>10.1371/journal.pone.0117178</td>
<td>Experiment 1</td>
<td>Tactile stroking is strictly required to induce the rubber hand illusion in Experiment 1.</td>
<td>84</td>
<td>4</td>
<td>20.83</td>
<td>61</td>
<td>Visuotactile</td>
<td>contradicted</td>
</tr>
<tr>
<td>row_7a9137c11e12</td>
<td>1</td>
<td>Perception of Body Ownership Is Driven by Bayesian Sensory Inference</td>
<td>Samad M; Chung AJ; Shams L</td>
<td>2015</td>
<td>10.1371/journal.pone.0117178</td>
<td>Experiment 2</td>
<td>Viewing the rubber hand without tactile stroking elicited threat-related skin conductance responses consistent with the rubber hand illusion in Experiment 2.</td>
<td>51</td>
<td>3</td>
<td>20.7</td>
<td>35</td>
<td>Visual</td>
<td>supported</td>
</tr>
<tr>
<td>row_31d50beed15b</td>
<td>2</td>
<td>The Pupillary Light Response Reveals the Focus of Covert Visual Attention</td>
<td>Mathôt S; van der Linden L; Grainger J; Vitu F</td>
<td>2013</td>
<td>10.1371/journal.pone.0078168</td>
<td>Experiment 1</td>
<td>Covertly attending to a bright area caused pupillary constriction relative to attending to a dark area under identical visual input in Experiment 1.</td>
<td>15</td>
<td>1</td>
<td>NOT_FOUND</td>
<td>10</td>
<td>Visual</td>
<td>supported</td>
</tr>
<tr>
<td>row_34e00bed84c6</td>
<td>3</td>
<td>The Pupillary Light Response Reveals the Focus of Covert Visual Attention</td>
<td>Mathôt S; van der Linden L; Grainger J; Vitu F</td>
<td>2013</td>
<td>10.1371/journal.pone.0078168</td>
<td>Experiment 2</td>
<td>Using an auditory cue in Experiment 2 replicated the covert-attention modulation of the pupillary light response.</td>
<td>15</td>
<td>1</td>
<td>NOT_FOUND</td>
<td>10</td>
<td>Auditory</td>
<td>supported</td>
</tr>
<tr>
<td>row_ac7286e472e9</td>
<td>4</td>
<td>Rapid Expectation Adaptation during Syntactic Comprehension</td>
<td>Fine AB; Jaeger TF; Farmer TA; Qian T</td>
<td>2013</td>
<td>10.1371/journal.pone.0077661</td>
<td>Experiment 1</td>
<td>Repeated exposure to temporarily ambiguous relative clause structures reduced their reading-time processing disadvantage across Experiment 1.</td>
<td>72</td>
<td>1</td>
<td>NOT_FOUND</td>
<td>NOT_FOUND</td>
<td>Self-paced reading</td>
<td>supported</td>
</tr>
<tr>
<td>row_a16ff5e94ad6</td>
<td>5</td>
<td>Rapid Expectation Adaptation during Syntactic Comprehension</td>
<td>Fine AB; Jaeger TF; Farmer TA; Qian T</td>
<td>2013</td>
<td>10.1371/journal.pone.0077661</td>
<td>Experiment 2</td>
<td>Functional MRI activation in Broca&#x27;s area significantly increased during Block 3 of Experiment 2.</td>
<td>80</td>
<td>2</td>
<td>NOT_FOUND</td>
<td>NOT_FOUND</td>
<td>Self-paced reading</td>
<td>not_addressed</td>
</tr>
<tr>
<td>row_791dc6b0dbce</td>
<td>6</td>
<td>Characterizing a psychiatric symptom dimension related to deficits in goal-directed control</td>
<td>Gillan CM; Kosinski M; Whelan R; Phelps EA; Daw ND</td>
<td>2016</td>
<td>10.7554/eLife.11305</td>
<td>Experiment 1</td>
<td>Higher obsessive-compulsive (OCD) symptom scores were associated with reduced goal-directed (model-based) learning in Experiment 1.</td>
<td>548</td>
<td>1</td>
<td>35</td>
<td>357</td>
<td>Reinforcement learning</td>
<td>supported</td>
</tr>
<tr>
<td>row_1597f3d3a724</td>
<td>7</td>
<td>Characterizing a psychiatric symptom dimension related to deficits in goal-directed control</td>
<td>Gillan CM; Kosinski M; Whelan R; Phelps EA; Daw ND</td>
<td>2016</td>
<td>10.7554/eLife.11305</td>
<td>Experiment 2</td>
<td>Depression and trait anxiety, rather than compulsivity or eating-disorder dimensions, were the strongest predictors of goal-directed learning deficits in Experiment 2.</td>
<td>1413</td>
<td>1</td>
<td>33</td>
<td>823</td>
<td>Reinforcement learning</td>
<td>contradicted</td>
</tr>
<tr>
<td>row_5e035ab97584</td>
<td>8</td>
<td>A Bayesian and efficient observer model explains concurrent attractive and repulsive history biases in visual perception</td>
<td>Fritsche M; Spaak E; de Lange FP</td>
<td>2020</td>
<td>10.7554/eLife.50989</td>
<td>Experiment 1</td>
<td>Perceptual orientation estimates in Experiment 1 were simultaneously attracted toward immediately preceding stimuli and repelled from stimuli further back in trial history.</td>
<td>23</td>
<td>1</td>
<td>NOT_FOUND</td>
<td>15</td>
<td>Visual</td>
<td>supported</td>
</tr>
<tr>
<td>row_deeea5c3036b</td>
<td>9</td>
<td>A Bayesian and efficient observer model explains concurrent attractive and repulsive history biases in visual perception</td>
<td>Fritsche M; Spaak E; de Lange FP</td>
<td>2020</td>
<td>10.7554/eLife.50989</td>
<td>Experiment 2</td>
<td>In Experiment 2, both short-term attractive serial dependence and long-term repulsive history biases had identical magnitudes across same and different (10-degree separated) spatial locations.</td>
<td>24</td>
<td>1</td>
<td>NOT_FOUND</td>
<td>19</td>
<td>Visual</td>
<td>partially_supported</td>
</tr>
</tbody>
</table>
</div>
</details>

<details class="gold-table-details">
<summary>Materials &amp; mechanical alloys gold table</summary>

<div class="gold-table-scroll">
<table>
<thead>
<tr>
<th>row_id</th>
<th>row_index</th>
<th>Title</th>
<th>Authors</th>
<th>Publication Year</th>
<th>DOI</th>
<th>Target Alloy or Processing State</th>
<th>Alloy family</th>
<th>Primary processing route</th>
<th>Crystal structure phase</th>
<th>Post-build or post-deformation annealing applied</th>
<th>Heat-treatment or annealing temperature (°C)</th>
<th>Room-temperature yield strength (MPa)</th>
<th>Room-temperature ultimate tensile strength (MPa)</th>
<th>Tensile elongation to fracture (%)</th>
<th>UTS-to-YS work-hardening ratio</th>
<th>Primary stress-strain figure</th>
</tr>
</thead>
<tbody>
<tr>
<td>row_40b0edb45c66</td>
<td>0</td>
<td>Compositional Design of Soft Magnetic High Entropy Alloys by Minimizing Magnetostriction Coefficient in (Fe0.3Co0.5Ni0.2)100−x(Al1/3Si2/3)x System</td>
<td>Yong Zhang; Min Zhang; Dongyue Li; Tingting Zuo; Kaixuan Zhou; Michael C. Gao; Baoru Sun; Tongde Shen</td>
<td>2019</td>
<td>10.3390/met9030382</td>
<td>As-cast (Fe0.3Co0.5Ni0.2)75(Al1/3Si2/3)25 alloy (X = 25, Table 1)</td>
<td>High-entropy alloy</td>
<td>Vacuum arc melting (as-cast)</td>
<td>BCC</td>
<td>no</td>
<td>NOT_FOUND</td>
<td>NOT_FOUND</td>
<td>NOT_FOUND</td>
<td>NOT_FOUND</td>
<td>NOT_FOUND</td>
<td>NOT_FOUND</td>
</tr>
<tr>
<td>row_656dd5a9d747</td>
<td>1</td>
<td>Compositional Design of Soft Magnetic High Entropy Alloys by Minimizing Magnetostriction Coefficient in (Fe0.3Co0.5Ni0.2)100−x(Al1/3Si2/3)x System</td>
<td>Yong Zhang; Min Zhang; Dongyue Li; Tingting Zuo; Kaixuan Zhou; Michael C. Gao; Baoru Sun; Tongde Shen</td>
<td>2019</td>
<td>10.3390/met9030382</td>
<td>Annealed and water-quenched (Fe0.3Co0.5Ni0.2)95(Al1/3Si2/3)5 alloy (Table 2: Water quenching)</td>
<td>High-entropy alloy</td>
<td>Melting, rolling, and heat treatment</td>
<td>FCC</td>
<td>yes</td>
<td>1000</td>
<td>261.5</td>
<td>558.3</td>
<td>38.3</td>
<td>2.13</td>
<td>Fig. 12</td>
</tr>
<tr>
<td>row_5fdcb933657f</td>
<td>2</td>
<td>Dual heterogeneous structures lead to ultrahigh strength and uniform ductility in a Co-Cr-Ni medium-entropy alloy</td>
<td>X. H. Du; W. P. Li; H. T. Chang; T. Yang; G. S. Duan; B. L. Wu; J. C. Huang; F. R. Chen; C. T. Liu; W. S. Chuang; Y. Lu; M. L. Sui; E. W. Huang</td>
<td>2020</td>
<td>10.1038/s41467-020-16085-z</td>
<td>CRAA state (cryo-rolled, annealed, and aged Co34.46Cr32.12Ni27.42Al3Ti3 alloy)</td>
<td>Medium-entropy alloy</td>
<td>Melting, rolling, and heat treatment</td>
<td>FCC, L12</td>
<td>yes</td>
<td>700</td>
<td>2000</td>
<td>2200</td>
<td>13</td>
<td>1.10</td>
<td>Fig. 1a</td>
</tr>
<tr>
<td>row_07bb8827fbf6</td>
<td>3</td>
<td>Excellent strength–ductility balance of Sc-Zr-modified Al–Mg alloy by tuning bimodal microstructure via hatch spacing in laser powder bed fusion</td>
<td>Yusufu Ekubaru; Ozkan Gokcekaya; Takuya Ishimoto; Kazuhisa Sato; Koki Manabe; Pan Wang; Takayoshi Nakano</td>
<td>2022</td>
<td>10.1016/j.matdes.2022.110976</td>
<td>As-built LPBF Scalmalloy with hatch spacing d = 0.04 mm (sample d0.04, Table 2)</td>
<td>Aluminum alloy</td>
<td>Laser powder bed fusion</td>
<td>FCC</td>
<td>no</td>
<td>NOT_FOUND</td>
<td>358</td>
<td>388</td>
<td>13.2</td>
<td>1.08</td>
<td>Fig. 10a</td>
</tr>
<tr>
<td>row_684797571cce</td>
<td>4</td>
<td>Enhanced high-temperature tensile property by gradient twin structure of duplex high-Nb-containing TiAl alloy</td>
<td>Jie Ding; Minghe Zhang; Yongfeng Liang; Yang Ren; Chengli Dong; Junpin Lin</td>
<td>2018</td>
<td>10.1016/j.actamat.2018.09.007</td>
<td>As-forged Ti-45Al-8.5Nb-0.2W-0.2B-0.02Y alloy (Table 1: As-forged)</td>
<td>Titanium alloy</td>
<td>Plasma arc melting and hot forging</td>
<td>L10, HCP, B2</td>
<td>no</td>
<td>1250</td>
<td>NOT_FOUND</td>
<td>NOT_FOUND</td>
<td>NOT_FOUND</td>
<td>NOT_FOUND</td>
<td>NOT_FOUND</td>
</tr>
<tr>
<td>row_853772fb24ea</td>
<td>5</td>
<td>Effect of B2 ordering on the tensile mechanical properties of refractory AlxNb40Ti40V20−x medium-entropy alloys</td>
<td>N. Yurchenko; E. Panina; A. Tojibaev; V. Novikov; G. Salishchev; S. Zherebtsov; N. Stepanov</td>
<td>2023</td>
<td>10.1016/j.jallcom.2022.168465</td>
<td>Recrystallized Nb40Ti40V20 alloy (x = 0 at.%, Table 2)</td>
<td>Medium-entropy alloy</td>
<td>Melting, rolling, and heat treatment</td>
<td>BCC</td>
<td>yes</td>
<td>1200</td>
<td>650</td>
<td>700</td>
<td>37.2</td>
<td>1.08</td>
<td>Fig. 3a</td>
</tr>
<tr>
<td>row_7a81d4639196</td>
<td>6</td>
<td>Laser powder bed fusion of nano-CaB6 decorated 2024 aluminum alloy</td>
<td>Philipp Mair; Valerie Sue Goettgens; Tobias Rainer; Nikolaus Weinberger; Ilse Letofsky-Papst; Stefan Mitsche; Gerhard Leichtfried</td>
<td>2021</td>
<td>10.1016/j.jallcom.2021.158714</td>
<td>As-built nano-CaB6 decorated 2024 aluminum alloy (as-built ND-2024, Table 3)</td>
<td>Aluminum alloy</td>
<td>Laser powder bed fusion</td>
<td>FCC</td>
<td>no</td>
<td>NOT_FOUND</td>
<td>348</td>
<td>391</td>
<td>12.6</td>
<td>1.12</td>
<td>Fig. 10</td>
</tr>
<tr>
<td>row_6a3adc61868b</td>
<td>7</td>
<td>A novel biodegradable Zn-0.4Li-0.4Cu alloy with superior strength-ductility synergy and corrosive behavior by laser powder bed fusion</td>
<td>Muhammad Waqas; Dingyong He; Chengxing He; Zhen Tan; Xu Wu; Gang Ji; Xingye Guo</td>
<td>2024</td>
<td>10.1016/j.jallcom.2024.175482</td>
<td>As-built LPBF Zn-0.4Li-0.4Cu alloy (Table 3: As-built Zn-Li-Cu)</td>
<td>Zinc alloy</td>
<td>Laser powder bed fusion</td>
<td>HCP</td>
<td>no</td>
<td>NOT_FOUND</td>
<td>260</td>
<td>296</td>
<td>3.6</td>
<td>1.14</td>
<td>Fig. 10a</td>
</tr>
<tr>
<td>row_44d3f374f48c</td>
<td>8</td>
<td>A novel biodegradable Zn-0.4Li-0.4Cu alloy with superior strength-ductility synergy and corrosive behavior by laser powder bed fusion</td>
<td>Muhammad Waqas; Dingyong He; Chengxing He; Zhen Tan; Xu Wu; Gang Ji; Xingye Guo</td>
<td>2024</td>
<td>10.1016/j.jallcom.2024.175482</td>
<td>Post-treated LPBF Zn-0.4Li-0.4Cu alloy (Table 3: Post-treated Zn-Li-Cu)</td>
<td>Zinc alloy</td>
<td>Laser powder bed fusion</td>
<td>HCP</td>
<td>yes</td>
<td>240</td>
<td>156</td>
<td>201</td>
<td>8.3</td>
<td>1.29</td>
<td>Fig. 10a</td>
</tr>
<tr>
<td>row_9c52150d6c40</td>
<td>9</td>
<td>Increasing the Productivity of Laser Powder Bed Fusion for Stainless Steel 316L through Increased Layer Thickness</td>
<td>Alexander Leicht; Marie Fischer; Uta Klement; Lars Nyborg; Eduard Hryha</td>
<td>2020</td>
<td>10.1007/s11665-020-05334-3</td>
<td>As-built LPBF stainless steel 316L produced with 20 µm layer thickness (Table 5: 20 µm)</td>
<td>Austenitic stainless steel</td>
<td>Laser powder bed fusion</td>
<td>FCC</td>
<td>no</td>
<td>NOT_FOUND</td>
<td>539</td>
<td>606</td>
<td>61</td>
<td>1.12</td>
<td>Fig. 9</td>
</tr>
</tbody>
</table>
</div>
</details>

<details class="gold-table-details">
<summary>Genome editing tools gold table</summary>

<div class="gold-table-scroll">
<table>
<thead>
<tr>
<th>row_id</th>
<th>row_index</th>
<th>Authors</th>
<th>Publication Year</th>
<th>Title</th>
<th>Journal</th>
<th>DOI</th>
<th>Editing modality</th>
<th>Main editor or system name</th>
<th>Best or selected variant</th>
<th>Primary assay system</th>
<th>Max editing efficiency (%)</th>
<th>NCBI BioProject accession</th>
<th>Architecture source figure</th>
<th>Number of bar-chart panels in Figure 3</th>
<th>Commercial gDNA extraction kit</th>
<th>Experimental off-target editing assayed</th>
<th>Main improvement claim</th>
</tr>
</thead>
<tbody>
<tr>
<td>row_b1e4a4b00433</td>
<td>0</td>
<td>Peter J. Chen; Jeffrey A. Hussmann; Jun Yan; Friederike Knipping; Purnima Ravisankar; Pin-Fang Chen; Cidi Chen; James W. Nelson; Gregory A. Newby; Mustafa Sahin; Mark J. Osborn; Jonathan S. Weissman; Britt Adamson; David R. Liu</td>
<td>2021</td>
<td>Enhanced prime editing systems by manipulating cellular determinants of editing outcomes</td>
<td>Cell</td>
<td>10.1016/j.cell.2021.09.018</td>
<td>prime editing</td>
<td>PE4 and PE5 prime editing systems</td>
<td>PE5max with epegRNAs</td>
<td>HEK293T</td>
<td>46</td>
<td>PRJNA735408; PRJNA734952</td>
<td>Fig. 7a</td>
<td>2</td>
<td>NOT_FOUND</td>
<td>yes</td>
<td>Transient mismatch repair inhibition via MLH1dn (PE4/PE5), combined with the PEmax editor architecture and epegRNAs, synergistically enhances prime editing efficiency and edit purity while reducing indels.</td>
</tr>
<tr>
<td>row_6d2b8d92f7f0</td>
<td>1</td>
<td>Fatwa Adikusuma; Caleb Lushington; Jayshen Arudkumar; Gelshan I. Godahewa; Yu C. J. Chey; Luke Gierus; Sandra Piltz; Ashleigh Geiger; Yatish Jain; Daniel Reti; Laurence O.W. Wilson; Denis C. Bauer; Paul Q. Thomas</td>
<td>2021</td>
<td>Optimized nickase- and nuclease-based prime editing in human and mouse cells</td>
<td>Nucleic Acids Research</td>
<td>10.1093/nar/gkab792</td>
<td>prime editing</td>
<td>PEA1</td>
<td>PEA1</td>
<td>HEK293T</td>
<td>95</td>
<td>NOT_FOUND</td>
<td>Fig. 1a</td>
<td>2</td>
<td>Roche High Pure PCR Template Preparation Kit</td>
<td>no</td>
<td>All-in-one PEA1 constructs with one-step Golden Gate cloning and puromycin/GFP selection substantially increase PE3 editing efficiency in cultured cells, while Cas9-nuclease prime editing enables high-efficiency mouse zygote editing.</td>
</tr>
<tr>
<td>row_ca1c2a805200</td>
<td>2</td>
<td>Seonghyun Lee; Hyunji Lee; Gayoung Baek; Jin-Soo Kim</td>
<td>2023</td>
<td>Precision mitochondrial DNA editing with high-fidelity DddA-derived base editors</td>
<td>Nature Biotechnology</td>
<td>10.1038/s41587-022-01486-w</td>
<td>mitochondrial base editing</td>
<td>HiFi-DdCBEs</td>
<td>T1391A HiFi-DdCBE</td>
<td>HEK293T</td>
<td>59.0</td>
<td>PRJNA817018; PRJNA847381</td>
<td>Fig. 1a</td>
<td>1</td>
<td>DNeasy Blood &amp; Tissue Kit</td>
<td>yes</td>
<td>Alanine substitutions at the split DddAtox dimer interface (such as T1391A and K1389A) prevent TALE-independent half-reassembly, largely eliminating mitochondrial DNA off-target C-to-T editing while retaining high on-target activity.</td>
</tr>
<tr>
<td>row_bab7dff9ba77</td>
<td>3</td>
<td>Alexis C. Komor; Kevin T. Zhao; Michael S. Packer; Nicole M. Gaudelli; Amanda L. Waterbury; Luke W. Koblan; Y. Bill Kim; Ahmed H. Badran; David R. Liu</td>
<td>2017</td>
<td>Improved base excision repair inhibition and bacteriophage Mu Gam protein yields C:G-to-T:A base editors with higher efficiency and product purity</td>
<td>Science Advances</td>
<td>10.1126/sciadv.aao4774</td>
<td>cytosine base editing</td>
<td>BE4-Gam</td>
<td>BE4-Gam</td>
<td>HEK293T</td>
<td>NOT_FOUND</td>
<td>PRJNA397048</td>
<td>Fig. 6a</td>
<td>2</td>
<td>NOT_FOUND</td>
<td>no</td>
<td>Extended linkers and dual UGI domains in BE4 increase C:G-to-T:A editing efficiency and product purity, while N-terminal fusion of bacteriophage Mu Gam protein (BE4-Gam) binds DSBs to substantially reduce indel formation.</td>
</tr>
<tr>
<td>row_29e0bbcdaa5f</td>
<td>4</td>
<td>Matthew G. Durrant; Nicholas T. Perry; James J. Pai; Aditya R. Jangid; Januka S. Athukoralage; Masahiro Hiraizumi; John P. McSpedon; April Pawluk; Hiroshi Nishimasu; Silvana Konermann; Patrick D. Hsu</td>
<td>2024</td>
<td>Bridge RNAs direct modular and programmable recombination of target and donor DNA</td>
<td>bioRxiv</td>
<td>10.1101/2024.01.24.577028</td>
<td>recombination/insertion system</td>
<td>IS621 bridge RNA system</td>
<td>reprogrammed IS621 bridge RNA</td>
<td>E. coli</td>
<td>59.5</td>
<td>NOT_FOUND</td>
<td>Fig. 2g</td>
<td>2</td>
<td>Quick-DNA Miniprep Plus Kit</td>
<td>yes</td>
<td>Non-coding IS110/IS621 bridge RNAs contain independently reprogrammable target-binding and donor-binding internal loops that direct modular sequence-specific DNA insertion, excision, and inversion.</td>
</tr>
</tbody>
</table>
</div>
</details>

<details class="gold-table-details">
<summary>Massively parallel reporter assays gold table</summary>

<div class="gold-table-scroll">
<table>
<thead>
<tr>
<th>row_id</th>
<th>row_index</th>
<th>Authors</th>
<th>Publication Year</th>
<th>Title</th>
<th>Journal</th>
<th>DOI</th>
<th>Library sequence origin</th>
<th>Cloning</th>
<th>Species</th>
<th>Model system</th>
<th>Reporter delivery context</th>
<th>Genomic integration vector</th>
<th>Tested library variants (N)</th>
<th>Insert sequence length (bp)</th>
<th>Barcode location</th>
<th>Barcode length (bp)</th>
<th>RNA library protocol</th>
<th>Uses UMI</th>
</tr>
</thead>
<tbody>
<tr>
<td>row_ada7eaffa789</td>
<td>0</td>
<td>Sahu, Biswajyoti; Hartonen, Tuomo; Pihlajamaa, Paivi; Wei, Bei; Dave, Kashyap; Zhu, Fangjie; Kaasinen, Eevi; Lidschreiber, Katja; Lidschreiber, Michael; Daub, Carsten O.; Cramer, Patrick; Kivioja, Teemu; Taipale, Jussi</td>
<td>2022</td>
<td>Sequence determinants of human gene regulatory elements</td>
<td>Nature Genetics</td>
<td>10.1038/s41588-021-01009-4</td>
<td>both</td>
<td>restriction</td>
<td>human</td>
<td>HepG2, GP5d, RPE1</td>
<td>episomal</td>
<td>none</td>
<td>92918</td>
<td>49, 150, 170, 500</td>
<td>NOT_FOUND</td>
<td>NOT_FOUND</td>
<td>Total RNA isolation (RNeasy Maxi with DNase I) and Dynabeads poly(A)+ mRNA purification, reporter-specific RT-PCR enrichment, and Illumina sequencing library preparation.</td>
<td>no</td>
</tr>
<tr>
<td>row_58d43022398a</td>
<td>1</td>
<td>Trauernicht, Max; Filipovska, Teodora; Rastogi, Chaitanya; van Steensel, Bas</td>
<td>2024</td>
<td>Optimized reporters for multiplexed detection of transcription factor activity</td>
<td>Cell Systems</td>
<td>10.1016/j.cels.2024.11.003</td>
<td>synthetic_only</td>
<td>restriction</td>
<td>mouse, human</td>
<td>mESC, mNPC, HEK293, K562, HepG2, U2OS, MCF7, A549, HCT116</td>
<td>episomal</td>
<td>none</td>
<td>5530</td>
<td>148-297</td>
<td>5&#x27;UTR</td>
<td>12-13</td>
<td>TRIsure total RNA extraction and DNase I digestion, reverse transcription with GFP-specific primer (MT165) using Maxima RT, and single-round PCR amplification adding Illumina S1/p5 and S2/p7 adapters.</td>
<td>no</td>
</tr>
<tr>
<td>row_57efc4548754</td>
<td>2</td>
<td>Arnold, Cosmas D.; Gerlach, Daniel; Stelzer, Christoph; Boryn, Lukasz M.; Rath, Martina; Stark, Alexander</td>
<td>2013</td>
<td>Genome-Wide Quantitative Enhancer Activity Maps Identified by STARR-seq</td>
<td>Science</td>
<td>10.1126/science.1232542</td>
<td>native_only</td>
<td>NOT_FOUND</td>
<td>fly</td>
<td>S2, OSC</td>
<td>episomal</td>
<td>none</td>
<td>11300000</td>
<td>600</td>
<td>NOT_FOUND</td>
<td>NOT_FOUND</td>
<td>Poly(A)+ RNA isolation from transfected cells, selective reverse transcription of self-transcribed reporter transcripts, and PCR amplification of candidate fragments for paired-end sequencing.</td>
<td>no</td>
</tr>
<tr>
<td>row_5c64c492c602</td>
<td>3</td>
<td>Cornwall-Scoones, Jake; Benzinger, Dirk; Yu, Tianji; Pezzotta, Alberto; Sagner, Andreas; Gerontogianni, Lina; Bernadet, Shaun; Finnie, Elizabeth; Boezio, Giulia L. M.; Stuart, Hannah T.; Melchionda, Manuela; Inge, Oliver C. K.; Dumitrascu, Bianca; Briscoe, James; Delas, M. Joaquina</td>
<td>2025</td>
<td>Predictable Engineering of Signal-Dependent Cis-Regulatory Elements</td>
<td>bioRxiv</td>
<td>10.1101/2025.03.07.642002</td>
<td>synthetic_only</td>
<td>golden gate</td>
<td>mouse</td>
<td>mESC-derived neural progenitors</td>
<td>genomic</td>
<td>lentivirus</td>
<td>15625</td>
<td>608</td>
<td>DNA construct</td>
<td>24</td>
<td>NOT_FOUND</td>
<td>no</td>
</tr>
<tr>
<td>row_21a81ec110cd</td>
<td>4</td>
<td>King, Dana M.; Hong, Clarice Kit Yee; Shepherdson, James L.; Granas, David M.; Maricque, Brett B.; Cohen, Barak A.</td>
<td>2020</td>
<td>Synthetic and genomic regulatory elements reveal aspects of cis-regulatory grammar in mouse embryonic stem cells</td>
<td>eLife</td>
<td>10.7554/eLife.41279</td>
<td>both</td>
<td>restriction</td>
<td>mouse</td>
<td>mESC</td>
<td>episomal</td>
<td>none</td>
<td>1438</td>
<td>40-82</td>
<td>3&#x27;UTR</td>
<td>9</td>
<td>PureLink total RNA extraction and TURBO DNA-free DNase treatment, SuperScript III oligo(dT) cDNA synthesis, 13-cycle PCR, XbaI/XhoI digestion, Illumina adapter ligation, and enrichment PCR.</td>
<td>no</td>
</tr>
</tbody>
</table>
</div>
</details>

<details class="gold-table-details">
<summary>Road ecology wildlife crossings gold table</summary>

<div class="gold-table-scroll">
<table>
<thead>
<tr>
<th>row_id</th>
<th>row_index</th>
<th>Title</th>
<th>Authors</th>
<th>Publication Year</th>
<th>DOI</th>
<th>Country</th>
<th>Focal taxon</th>
<th>Camera-trap monitoring used</th>
<th>Camera trap brand</th>
<th>Monitored crossing structures (N)</th>
<th>Active infrared (AIR) trigger used</th>
<th>Monitored highway length (km)</th>
<th>Detected wildlife species (N)</th>
<th>Key crossing-use finding</th>
<th>Management recommendation</th>
</tr>
</thead>
<tbody>
<tr>
<td>row_98195447152a</td>
<td>0</td>
<td>How do King Cobras move across a major highway? Unintentional wildlife crossing structures may facilitate movement</td>
<td>Jones MD; Marshall BM; Smith SN; Crane M; Silva I; Artchawakom T; Suwanwaree P; Waengsothorn S; Wüster W; Goode M; Strine CT</td>
<td>2022</td>
<td>10.1002/ece3.8691</td>
<td>Thailand</td>
<td>King Cobra</td>
<td>no</td>
<td>NOT_FOUND</td>
<td>NOT_FOUND</td>
<td>NOT_FOUND</td>
<td>15.3</td>
<td>1</td>
<td>Radio-tracked King Cobras crossed Highway 304 in northeast Thailand and likely used unintentional crossing structures such as culverts and bridges rather than solely crossing the open road surface.</td>
<td>Integrate reptile-appropriate crossing structures with drift/exclusion fencing and monitor structure use with camera traps or PIT-tag readers to reduce snake road mortality.</td>
</tr>
<tr>
<td>row_c2eea61b51ea</td>
<td>1</td>
<td>Conservation implications for jaguars and other neotropical mammals using highway underpasses</td>
<td>González-Gallina A; Hidalgo-Mihart MG; Castelazo-Calva V</td>
<td>2018</td>
<td>10.1371/journal.pone.0206614</td>
<td>Mexico</td>
<td>Jaguar</td>
<td>yes</td>
<td>Pantheracam</td>
<td>28</td>
<td>NOT_FOUND</td>
<td>54</td>
<td>15</td>
<td>Jaguars (24 crossings) exclusively used dedicated wildlife underpasses rather than box culverts or concrete pipes, with 12-13 native mammal species recorded in wildlife underpasses and 15 native mammal species across all 28 structures.</td>
<td>Prioritize larger dedicated wildlife underpasses over smaller culverts to maintain habitat connectivity between Jaguar Conservation Units along highways.</td>
</tr>
<tr>
<td>row_226bb8bfddc8</td>
<td>2</td>
<td>Road mitigation structures designed for Texas ocelots: Influence of structural characteristics and environmental factors on non-target wildlife usage</td>
<td>Roy AR; Ryer KW; Rahman MS; Young JH Jr; Kline RJ</td>
<td>2024</td>
<td>10.1371/journal.pone.0304857</td>
<td>USA</td>
<td>Ocelot</td>
<td>yes</td>
<td>Reconyx</td>
<td>5</td>
<td>yes</td>
<td>11.9</td>
<td>NOT_FOUND</td>
<td>Non-target wildlife crossing rates and refusals at five SH 100 crossing structures varied across construction periods and were influenced by structural design, openness, water presence, and environmental conditions.</td>
<td>Account for structure dimensions, drainage/water flooding, fencing, and wildlife guards when designing and maintaining ocelot road-mitigation structures.</td>
</tr>
<tr>
<td>row_70bdec01557b</td>
<td>3</td>
<td>Predicting species assemblages at wildlife crossing structures using multivariate regression of principal coordinates</td>
<td>Yamashita TJ; Scognamillo DG; Ryer KW; Kline RJ; Tewes ME; Young JH; Lombardi JV</td>
<td>2025</td>
<td>10.1371/journal.pone.0335193</td>
<td>USA</td>
<td>Multi-species mammals</td>
<td>yes</td>
<td>Reconyx</td>
<td>18</td>
<td>yes</td>
<td>NOT_FOUND</td>
<td>22</td>
<td>Across 18 wildlife crossing structures in Cameron County, Texas, 22 unique mammal species were detected, and structural, landscape, and anthropogenic features predicted community composition.</td>
<td>Use community-level predictive models of crossing-structure design and surrounding habitat features to guide placement and design of multi-species wildlife crossing structures.</td>
</tr>
<tr>
<td>row_03b4f0b6ce6e</td>
<td>4</td>
<td>Use of road underpasses by mammals and a monitor lizard in eastern Australia and consideration of the prey-trap hypothesis</td>
<td>Goldingay RL; Rohweder D; Taylor BD; Parkyn JL</td>
<td>2022</td>
<td>10.1002/ece3.9075</td>
<td>Australia</td>
<td>Multi-species mammals</td>
<td>yes</td>
<td>Reconyx</td>
<td>12</td>
<td>NOT_FOUND</td>
<td>9.2</td>
<td>NOT_FOUND</td>
<td>Native macropods, bandicoots, and lace monitors frequently traversed 12 highway underpasses across two NSW locations, while predator detection patterns provided no support for the prey-trap hypothesis.</td>
<td>Compare multi-year wildlife detections inside underpasses against adjacent forest reference sites and maintain exclusion fencing linking underpasses along divided highways.</td>
</tr>
<tr>
<td>row_a4edaff20809</td>
<td>5</td>
<td>Social-ecological predictors of spotted hyena navigation through a shared landscape</td>
<td>Wilkinson CE; Xu W; Solli AL; Brashares JS; Chepkisich C; Osuka G; Kelly M</td>
<td>2024</td>
<td>10.1002/ece3.11293</td>
<td>Kenya</td>
<td>Spotted hyena</td>
<td>yes</td>
<td>NOT_FOUND</td>
<td>16</td>
<td>NOT_FOUND</td>
<td>NOT_FOUND</td>
<td>1</td>
<td>Camera traps at 16 national park fence crossing sites documented 234 individual spotted hyenas approaching semi-permeable electric fences, showing hyenas treat fenced boundaries as risky yet cross them seasonally.</td>
<td>Incorporate seasonal movement drivers, linear infrastructure permeability, and human-carnivore conflict hotspots into fence and corridor management across shared landscapes.</td>
</tr>
<tr>
<td>row_11b603350411</td>
<td>6</td>
<td>Evaluating Landscape Options for Corridor Restoration between Giant Panda Reserves</td>
<td>Wang F; McShea WJ; Wang D; Li S; Zhao Q; Wang H; Lu Z</td>
<td>2014</td>
<td>10.1371/journal.pone.0105086</td>
<td>China</td>
<td>Giant panda</td>
<td>no</td>
<td>NOT_FOUND</td>
<td>NOT_FOUND</td>
<td>NOT_FOUND</td>
<td>NOT_FOUND</td>
<td>NOT_FOUND</td>
<td>Least-cost corridor modeling across a 16 km gap between eastern and western giant panda populations identified a 2 km Xushui River Valley bottleneck where replacing a 1 km highway segment with a tunnel lowers movement cost.</td>
<td>Construct a highway tunnel with wildlife overpass restoration and reduce human residence disturbance within the Xushui River Valley corridor connecting giant panda reserves.</td>
</tr>
<tr>
<td>row_3d968a8ce01f</td>
<td>7</td>
<td>A Comparison of Grizzly Bear Demographic Parameters Estimated from Non-Spatial and Spatial Open Population Capture-Recapture Models</td>
<td>Whittington J; Sawaya MA</td>
<td>2015</td>
<td>10.1371/journal.pone.0134446</td>
<td>Canada</td>
<td>Grizzly bear</td>
<td>no</td>
<td>NOT_FOUND</td>
<td>NOT_FOUND</td>
<td>NOT_FOUND</td>
<td>NOT_FOUND</td>
<td>1</td>
<td>Open-population spatial capture-recapture models combining barbed-wire DNA hair sampling at 20 Trans-Canada Highway wildlife crossing structures, hair traps, and bear rubs yielded grizzly bear survival and growth estimates concordant with non-spatial capture-recapture models accounting for edge effects.</td>
<td>Combine multi-method non-invasive genetic sampling (including wildlife crossing structures, rub trees, and hair traps) with spatial capture-recapture models to monitor carnivore demography across highway landscapes.</td>
</tr>
</tbody>
</table>
</div>
</details>

<details class="gold-table-details">
<summary>Electrochemical energy storage gold table</summary>

<div class="gold-table-scroll">
<table>
<thead>
<tr>
<th>row_id</th>
<th>row_index</th>
<th>Title</th>
<th>Authors</th>
<th>Publication Year</th>
<th>DOI</th>
<th>Target Electrode or Cell System</th>
<th>Target Claim</th>
<th>Storage chemistry</th>
<th>Featured component role</th>
<th>BET specific surface area (m2/g)</th>
<th>Initial Coulombic efficiency (%)</th>
<th>Reversible specific capacity (mAh/g)</th>
<th>Long-term cycling cycle count (N)</th>
<th>Capacity retention after long-term cycling (%)</th>
<th>Long-term cycling figure</th>
<th>Full-cell or pouch-cell prototype tested</th>
<th>Target claim verdict</th>
<th>Key electrochemical mechanism</th>
</tr>
</thead>
<tbody>
<tr>
<td>row_87f8546ecd99</td>
<td>0</td>
<td>Horizontally Arranged Zinc Platelet Electrodeposits Modulated by Fluorinated Covalent Organic Framework Film for High-Rate and Durable Aqueous Zinc Ion Batteries</td>
<td>Zaiping Guo; Zedong Zhao; Rong Wang; Chengxin Peng; Wuji Chen; Tianqi Wu; Bo Hu; Jiaxi Zeng; Peiying Liu; Yicheng Liu; Jia Guo; Hongbin Lu</td>
<td>2021</td>
<td>10.21203/rs.3.rs-494431/v1</td>
<td>FCOF protective film on Zn anode in FCOF@Zn/MnO2 coin full cell (~8 mg/cm2 MnO2; reversible capacity and long-term cycling at 3 C)</td>
<td>First-principles calculations and X-ray diffraction pole figures show that fluorine atoms in the FCOF protective film interact more strongly with Zn (002) than Zn (101) crystal planes, lowering Zn (002) surface energy and inducing horizontally aligned platelet electrodeposition.</td>
<td>Zinc-ion</td>
<td>Artificial SEI or protective layer</td>
<td>723</td>
<td>NOT_FOUND</td>
<td>130</td>
<td>1000</td>
<td>92</td>
<td>Fig. 5a</td>
<td>yes</td>
<td>supported</td>
<td>Electronegative fluorine atoms in the 2D FCOF protective film bind strongly to Zn atoms and lower the surface energy of Zn (002) relative to Zn (101), guiding horizontally aligned planar (002) Zn platelet deposition while hydrophobic fluorinated 1D nanochannels accelerate hydrated Zn2+ desolvation/transport and block electrolyte penetration to suppress HER and Zn4SO4(OH)6·5H2O corrosion by-products.</td>
</tr>
<tr>
<td>row_9ec5e5db7879</td>
<td>1</td>
<td>Unfolding the Hidden Message of Anode-Free Lithium Metal Battery</td>
<td>Chen-Jui Huang; Balamurugan Thirumalraj; Hsien-Chu Tao; Kassie Nigus Shitaw; Hogiartha Sutiono; Tesfaye Teka Hagos; Tamene Tadesse Beyene; Li-Ming Kuo; Chun-Chieh Wang; She-Huang Wu; Wei-Nien Su; Bing Joe Hwang</td>
<td>2020</td>
<td>10.21203/rs.3.rs-45279/v1</td>
<td>Anode-free NMC-111//Cu full cell with bare Cu foil anode in baseline 1 M LiPF6 EC/DEC (1:1) electrolyte (Example 1, cycling at 0.2 mA/cm2)</td>
<td>Operando 7Li solid-state NMR spectroscopy of the anode-free NMC-111//Cu pouch cells quantified dissolved transition-metal crossover onto the copper current collector at elevated temperature (60 °C).</td>
<td>Lithium-metal</td>
<td>Anode</td>
<td>NOT_FOUND</td>
<td>89.6</td>
<td>NOT_FOUND</td>
<td>20</td>
<td>NOT_FOUND</td>
<td>Fig. 4a</td>
<td>yes</td>
<td>not_addressed</td>
<td>Using an integrated four-cell protocol (Li//Li, Li//Cu, NMC//Li, and anode-free NMC//Cu), first-cycle irreversibility in NMC//Cu when A/C &gt; 1 is governed by the cathode&#x27;s intrinsic first-cycle irreversible capacity and CEI formation (masking anode losses via excess plated Li), whereas continuous dead-Li accumulation consumes the finite Li inventory until A/C drops below 1 at a transition state, after which dead-Li formation on Cu dominates rapid capacity fade.</td>
</tr>
<tr>
<td>row_6f9c23102d85</td>
<td>2</td>
<td>Improving the oxygen redox reversibility of Li-rich battery cathode materials via Coulombic repulsive interactions strategy</td>
<td>Qingyuan Li; De Ning; Deniz Wong; Ke An; Yuxin Tang; Dong Zhou; Götz Schuck; Zhenhua Chen; Nian Zhang; Xiangfeng Liu</td>
<td>2022</td>
<td>10.1038/s41467-022-28793-9</td>
<td>Hydrazine-modified oxygen-vacancy Li-rich layered oxide cathode Li1.2Mn0.6Ni0.2O2-δ (M-LRO) in Li half-cell (discharge capacity and long-term cycling at 50 mA/g)</td>
<td>Hydrazine reduction of Li1.2Mn0.6Ni0.2O2 introduces approximately 5% oxygen vacancies and partial Mn reduction (+3.83 valence), which lowers the d-d Coulombic interaction term U, increases the DFT Mn-ion migration barrier from 2.23 eV to 2.50 eV, and halves oxygen gas release in operando DEMS from 0.31 to 0.16 μmol/mg.</td>
<td>Lithium-ion</td>
<td>Cathode</td>
<td>NOT_FOUND</td>
<td>NOT_FOUND</td>
<td>240</td>
<td>120</td>
<td>NOT_FOUND</td>
<td>Fig. 2e</td>
<td>no</td>
<td>supported</td>
<td>Hydrazine reduction introduces ~5% oxygen vacancies and partial Mn3+ reduction (+3.83 valence) in Li1.2Mn0.6Ni0.2O2-δ, lowering the d-d Coulombic repulsion term U so the filled lower-Hubbard band overlaps with the O 2p nonbonding band for reversible anionic/cationic redox with reduced O2 release, while crystal-structure softening enables reversible flexible TMO6 octahedral distortion that increases the Mn migration barrier and suppresses irreversible transition-metal migration and voltage decay.</td>
</tr>
<tr>
<td>row_685fad12e897</td>
<td>3</td>
<td>Hydrothermally Assisted Conversion of Switchgrass into Hard Carbon as Anode Materials for Sodium-Ion Batteries</td>
<td>Yilin Li; Dawei Xia; Lei Tao; Zhiyuan Xu; Dajun Yu; Qing Jin; Feng Lin; Haibo Huang</td>
<td>2024</td>
<td>10.1021/acsami.4c02734</td>
<td>Hydrothermally pretreated (220 °C) switchgrass-derived hard carbon anode HC-HT220 in Na half-cell (reversible capacity and long-term cycling at 0.1 A/g [100 mA/g])</td>
<td>Hydrothermal pretreatment of switchgrass at 220 °C increased both the BET specific surface area and surface oxygen content of the resulting hard carbon (HC-HT220) relative to directly carbonized switchgrass (HC-SG), which improved initial Coulombic efficiency.</td>
<td>Sodium-ion</td>
<td>Anode</td>
<td>19.96</td>
<td>84.84</td>
<td>313.4</td>
<td>100</td>
<td>98.4</td>
<td>Fig. 4b</td>
<td>yes</td>
<td>contradicted</td>
<td>Hydrothermal pretreatment of switchgrass at 220 °C removes thermolabile hemicellulose and inorganic ash/impurities prior to 1600 °C carbonization, producing hard carbon (HC-HT220) with increased sp3/structural disorder (higher ID/IG), uniform 1–2 nm micropores, lowered BET surface area, and reduced surface C–O oxygen groups, which suppresses excessive electrolyte decomposition and promotes a stable NaF-rich SEI alongside reversible Na+ adsorption in defects/micropores and plateau insertion into closed pores.</td>
</tr>
<tr>
<td>row_1b71841d1939</td>
<td>4</td>
<td>Partially graphitic structure-assisted hard carbon derived from lignin for sodium-ion battery anodes</td>
<td>Mu-Seong Lim; Geon Hae Lim; Yoon-Jung Shin; Ji Su Chae; Jae-Won Lee; Kwang Chul Roh</td>
<td>2025</td>
<td>10.20517/energymater.2025.08</td>
<td>Lignin-derived partially graphitic hard carbon anode LF-1300C in Na half-cell (1st-cycle ICE and reversible charge capacity at 0.2 C; 100-cycle long-term cycling at 0.5 C)</td>
<td>In full-cell pouch batteries pairing LF-1300C anodes with Na3V2(PO4)3 cathodes, sub-zero cycling at -20 °C retained over 80% of room-temperature energy density.</td>
<td>Sodium-ion</td>
<td>Anode</td>
<td>NOT_FOUND</td>
<td>74</td>
<td>261</td>
<td>100</td>
<td>84</td>
<td>Fig. 6d</td>
<td>no</td>
<td>not_addressed</td>
<td>Deep eutectic solvent (choline chloride/lactic acid) fractionation isolates a lignin-rich precursor that undergoes partial graphitization during 1300 °C carbonization (LF-1300C), creating mixed crystalline graphitic domains with expanded ~0.43 nm interlayer spacing alongside amorphous regions; this enhances electrical conductivity, lowers charge-transfer resistance, reduces irreversible Na+ trapping in disordered carbon, and extends low-voltage (&lt;0.1 V) plateau Na+ intercalation.</td>
</tr>
<tr>
<td>row_502ec98e4379</td>
<td>5</td>
<td>Lithium-Conducting Covalent-Organic-Frameworks as Artificial Solid-Electrolyte-Interphase on Silicon Anode for High Performance Lithium Ion Batteries</td>
<td>Qing Ai; Qiyi Fang; Jia Liang; Xinyu Xu; Tianshu Zhai; Guanhui Gao; Hua Guo; Guifang Han; Lijie Ci; Jun Lou</td>
<td>2020</td>
<td>10.1016/j.nanoen.2020.104657</td>
<td>Si@COF composite nanoparticles (Li+-exchanged sulfonated COF artificial SEI shell on Si anode in Li half-cell; specific capacity and long-term cycling at 2000 mA/g)</td>
<td>Encapsulating silicon nanoparticles with a lithium-conducting sulfonated COF shell reduced electrode thickness expansion after 100 cycles at 1000 mA/g from ~160% (12 to 31 μm) for pristine Si to ~80% (11 to 20 μm) for Si@COF while increasing Li-ion diffusivity in GITT.</td>
<td>Lithium-ion</td>
<td>Artificial SEI or protective layer</td>
<td>89</td>
<td>82</td>
<td>1864</td>
<td>1000</td>
<td>60</td>
<td>Fig. 4i</td>
<td>no</td>
<td>supported</td>
<td>Solvothermal encapsulation of silicon nanoparticles with a sulfonated covalent organic framework shell followed by Li+ ion exchange creates a mechanically robust, Li+-conducting artificial SEI (Si@COF) that suppresses liquid electrolyte reduction and fragile natural SEI buildup during lithiation, buffers electrode volume expansion (~80% vs ~160% for bare Si), lowers interfacial charge-transfer resistance, and increases Li+ diffusivity.</td>
</tr>
<tr>
<td>row_93d5aadb2378</td>
<td>6</td>
<td>Steric Effect Tuned Ion Solvation Enabling Stable Cycling of High-Voltage Lithium Metal Battery</td>
<td>Yuelang Chen; Zhiao Yu; Paul Rudnicki; Huaxin Gong; Zhuojun Huang; Sang Cheol Kim; Jian-Cheng Lai; Xian Kong; Jian Qin; Yi Cui; Zhenan Bao</td>
<td>2021</td>
<td>10.1021/jacs.1c09006</td>
<td>4 M LiFSI in 1,2-diethoxyethane (4 M LiFSI/DEE) electrolyte in 50 μm thin Li||NMC811 full cell (~4.8 mAh/cm2 NMC811; long-term cycling at 0.8 mA/cm2 charge and 1.3 mA/cm2 discharge, 2.8–4.4 V)</td>
<td>DFT single-molecule binding energy calculations show that the weaker Li+ solvation of 1,2-diethoxyethane (DEE) relative to 1,2-dimethoxyethane (DME) stems from weaker intrinsic Lewis basicity of the ether oxygens rather than steric hindrance of the terminal ethoxy groups.</td>
<td>Lithium-metal</td>
<td>Electrolyte</td>
<td>NOT_FOUND</td>
<td>NOT_FOUND</td>
<td>NOT_FOUND</td>
<td>182</td>
<td>80</td>
<td>Fig. 5a</td>
<td>yes</td>
<td>contradicted</td>
<td>Replacing the terminal methoxy groups of DME with sterically bulkier ethoxy groups in 1,2-diethoxyethane (DEE) weakens Li+–solvent coordination while preserving ethylene glycol chelation, shifting the inner Li+ solvation shell toward contact ion pairs and FSI−-rich aggregates; this promotes FSI−-derived inorganic-rich SEI formation on the Li metal anode for high Coulombic efficiency and builds a protective F/Al(FSI)x-rich passivation layer on the Al current collector that prevents high-voltage Al corrosion.</td>
</tr>
<tr>
<td>row_e3f9b3b0e2c7</td>
<td>7</td>
<td>Electrochemical investigation of MoSeTe as an anode for sodium-ion batteries</td>
<td>Priya Mudgal; Himani Arora; Jayashree Pati; Manish K. Singh; Mahantesh Khetri; Rajendra S. Dhaka</td>
<td>2022</td>
<td>10.1007/s43538-022-00101-5</td>
<td>Flux-grown Janus MoSeTe anode (fresh cell #2) in Na half-cell (2nd-cycle discharge capacity and 10-cycle stability at 50 mA/g)</td>
<td>Cyclic voltammetry of the MoSeTe anode showed stable redox peak positions at 1.86 V and 1.28 V from the 2nd to 4th cycles, and electrochemical impedance spectroscopy confirmed that charge-transfer resistance decreased after 10 charge-discharge cycles relative to fresh cells.</td>
<td>Sodium-ion</td>
<td>Anode</td>
<td>NOT_FOUND</td>
<td>NOT_FOUND</td>
<td>231</td>
<td>10</td>
<td>30</td>
<td>Fig. 3e</td>
<td>no</td>
<td>partially_supported</td>
<td>Layered 2H-phase Janus MoSeTe with ~0.41 nm d-spacing stores Na+ through multi-step intercalation forming NaxMoSeTe (~1.43–1.51 V and 1.01 V) followed by conversion to metallic Mo and Na4SeTe (~0.64 V, reversible oxidation at 1.65 V), but sluggish solid-state Na+ diffusion (~10^-14 cm2/s), irreversible lattice distortion from high in-plane stiffness during deep Na+ insertion, Na+ trapping, and electrolyte-degradation surface polarization drive a sharp rise in charge-transfer resistance and rapid capacity fade.</td>
</tr>
</tbody>
</table>
</div>
</details>

<details class="gold-table-details">
<summary>Spatial transcriptomics gold table</summary>

<div class="gold-table-scroll">
<table>
<thead>
<tr>
<th>row_id</th>
<th>row_index</th>
<th>Authors</th>
<th>Publication Year</th>
<th>Title</th>
<th>Journal</th>
<th>DOI</th>
<th>Spatial platform or method</th>
<th>Species</th>
<th>Tissue or disease context</th>
<th>Illumina sequencing platform</th>
<th>Section thickness (micrometer)</th>
<th>Spatial resolution (micrometer)</th>
<th>Deposited GEO accession</th>
<th>Uses UMI</th>
<th>Main analysis output</th>
<th>Key spatial domain or cell-type finding</th>
<th>Number of UMAP plot panels in Figure 1</th>
</tr>
</thead>
<tbody>
<tr>
<td>row_30ec69188019</td>
<td>0</td>
<td>Marie Schott; Daniel León-Periñán; Elena Splendiani; Leon Strenger; Jan Robin Licha; Tancredi Massimo Pentimalli; Simon Schallenberg; Jonathan Alles; Sarah Samut Tagliaferro; Anastasiya Boltengagen; Sebastian Ehrig; Stefano Abbiati; Steffen Dommerich; Massimiliano Pagani; Elisabetta Ferretti; Giuseppe Macino; Nikos Karaiskos; Nikolaus Rajewsky</td>
<td>2024</td>
<td>Open-ST: High-resolution spatial transcriptomics in 3D</td>
<td>Cell</td>
<td>10.1016/j.cell.2024.05.055</td>
<td>Open-ST</td>
<td>human, mouse</td>
<td>embryonic mouse head, mouse hippocampus, human HNSCC, human lymph node</td>
<td>NovaSeq 6000; NextSeq 2000</td>
<td>10</td>
<td>0.6</td>
<td>GSE251926; GSE263498</td>
<td>yes</td>
<td>high-resolution 3D virtual tissue blocks and cell-type/gene-expression maps</td>
<td>LYZ+ CXCL9+ CXCL10+ macrophages and cholesterol-biosynthesis activity localize at the tumor-lymphoid boundary</td>
<td>0</td>
</tr>
<tr>
<td>row_879daa0869e0</td>
<td>1</td>
<td>Andrew J. C. Russell; Jackson A. Weir; Naeem M. Nadaf; Matthew Shabet; Vipin Kumar; Sandeep Kambhampati; Ruth Raichur; Giovanni J. Marrero; Sophia Liu; Karol S. Balderrama; Charles R. Vanderburg; Vignesh Shanmugam; Luyi Tian; J. Bryan Iorgulescu; Charles H. Yoon; Catherine J. Wu; Evan Z. Macosko; Fei Chen</td>
<td>2024</td>
<td>Slide-tags enables single-nucleus barcoding for multimodal spatial genomics</td>
<td>Nature</td>
<td>10.1038/s41586-023-06837-4</td>
<td>Slide-tags</td>
<td>human, mouse</td>
<td>mouse hippocampus, human cortex, human tonsil, human melanoma</td>
<td>NextSeq 1000; NovaSeq</td>
<td>20</td>
<td>10</td>
<td>GSE244355</td>
<td>yes</td>
<td>spatially mapped single-nucleus multimodal profiles</td>
<td>TFH cells are enriched in light zones of human tonsil germinal centers with CD40-CD40LG spatial interactions</td>
<td>1</td>
</tr>
<tr>
<td>row_482ec82011d5</td>
<td>2</td>
<td>Sanja Vickovic; Gökcen Eraslan; Fredrik Salmén; Johanna Klughammer; Linnea Stenbeck; Denis Schapiro; Tarmo Äijö; Richard Bonneau; Ludvig Bergenstråhle; José Fernandéz Navarro; Joshua Gould; Gabriel K. Griffin; Åke Borg; Mostafa Ronaghi; Jonas Frisén; Joakim Lundeberg; Aviv Regev; Patrik L Ståhl</td>
<td>2020</td>
<td>High-definition spatial transcriptomics for in situ tissue profiling</td>
<td>Nature Methods</td>
<td>10.1038/s41592-019-0548-y</td>
<td>HDST</td>
<td>human, mouse</td>
<td>mouse olfactory bulb, human breast cancer</td>
<td>NextSeq 500</td>
<td>10, 16</td>
<td>2</td>
<td>GSE130682</td>
<td>yes</td>
<td>high-resolution spatial expression patterns and cell-type assignments</td>
<td>HDST maps olfactory-bulb morphological layers and enriches layer-specific cell types</td>
<td>0</td>
</tr>
<tr>
<td>row_599ac1f595b9</td>
<td>3</td>
<td>Samuel G. Rodriques; Robert R. Stickels; Aleksandrina Goeva; Carly A. Martin; Evan Murray; Charles R. Vanderburg; Joshua Welch; Linlin M. Chen; Fei Chen; Evan Z. Macosko</td>
<td>2020</td>
<td>Slide-seq: A Scalable Technology for Measuring Genome-Wide Expression at High Spatial Resolution</td>
<td>Science</td>
<td>10.1126/science.aaw1219</td>
<td>Slide-seq</td>
<td>human, mouse</td>
<td>mouse hippocampus, mouse cerebellum, mouse traumatic brain injury</td>
<td>NOT_FOUND</td>
<td>10</td>
<td>10</td>
<td>NOT_FOUND</td>
<td>NOT_FOUND</td>
<td>cell-type maps and spatial gene-expression patterns</td>
<td>Slide-seq identifies spatially defined Purkinje-layer gene-expression bands in mouse cerebellum</td>
<td>0</td>
</tr>
<tr>
<td>row_996e4f59cad1</td>
<td>4</td>
<td>Grant Kinsler; Caitlin Fagan; Haiyin Li; Jessica Kaster; Maggie Dunne; Robert J. Vander Velde; Ryan H. Boe; Sydney Shaffer; Meenhard Herlyn; Arjun Raj; Yael Heyman</td>
<td>2025</td>
<td>SpaceBar enables clone tracing in spatial transcriptomic data</td>
<td>bioRxiv</td>
<td>10.1101/2025.02.10.637514</td>
<td>SpaceBar</td>
<td>human, mouse</td>
<td>melanoma xenograft tumor</td>
<td>NOT_FOUND</td>
<td>8</td>
<td>subcellular</td>
<td>NOT_FOUND</td>
<td>no</td>
<td>clone-resolved high-resolution spatial gene-expression patterns</td>
<td>MITF is enriched near the tumor edge while VEGFA is enriched toward the tumor interior</td>
<td>0</td>
</tr>
</tbody>
</table>
</div>
</details>

<details class="gold-table-details">
<summary>Single-cell transcriptomics gold table</summary>

<div class="gold-table-scroll">
<table>
<thead>
<tr>
<th>row_id</th>
<th>row_index</th>
<th>Title</th>
<th>Authors</th>
<th>Publication Year</th>
<th>DOI</th>
<th>Target Claim</th>
<th>Tissue or model system</th>
<th>Single-cell technology</th>
<th>Reported transcriptome cells (N)</th>
<th>Reported cell clusters or types (N)</th>
<th>Mean or median genes per cell</th>
<th>Median UMI count per cell</th>
<th>Data accession ID</th>
<th>Primary embedding figure</th>
<th>Target methodological claim verdict</th>
<th>Key biological or technical finding</th>
</tr>
</thead>
<tbody>
<tr>
<td>row_ffa43ae09e05</td>
<td>0</td>
<td>Vascularized human cortical organoids (vOrganoids) model cortical development in vivo</td>
<td>Shi Y; Sun L; Wang M; Liu J; Zhong S; Li R; Li P; Guo L; Fang A; Chen R; Ge WP; Wu Q; Wang X</td>
<td>2020</td>
<td>10.1371/journal.pbio.3000705</td>
<td>Coculturing human pluripotent stem cells with HUVECs generated vascularized cortical organoids profiled across 57,180 single cells at days 65 and 100.</td>
<td>Cortical organoids</td>
<td>10x Genomics</td>
<td>57180</td>
<td>11</td>
<td>2762</td>
<td>NOT_FOUND</td>
<td>GSE131094</td>
<td>Fig. 2A</td>
<td>supported</td>
<td>Single-cell RNA-seq of 57,180 cells across day-65 and day-100 human cortical organoids and HUVEC-vascularized vOrganoids resolved 11 major cell clusters and showed accelerated neurogenesis and functional maturation.</td>
</tr>
<tr>
<td>row_b4824211354f</td>
<td>1</td>
<td>Identification of functionally distinct fibro-inflammatory and adipogenic stromal subpopulations in visceral adipose tissue of adult mice</td>
<td>Hepler C; Shan B; Zhang Q; Henry GH; Shao M; Vishvanath L; Ghaben AL; Mobley AB; Strand D; Hon GC; Gupta RK</td>
<td>2018</td>
<td>10.7554/eLife.39636</td>
<td>All Pdgfrb-expressing perivascular cells in mouse gonadal visceral white adipose tissue were uniformly committed adipocyte precursors lacking pro-inflammatory subpopulations.</td>
<td>Visceral adipose tissue</td>
<td>10x Genomics</td>
<td>1045</td>
<td>4</td>
<td>3278</td>
<td>10879</td>
<td>GSE111588</td>
<td>Fig. 1B</td>
<td>contradicted</td>
<td>scRNA-seq of 1,045 Pdgfrb+ mural cells from adult mouse gonadal visceral WAT resolved distinct LY6C+ fibro-inflammatory progenitors (FIPs) and LY6C-CD9- adipocyte precursor cells (APCs) with opposing functional roles.</td>
</tr>
<tr>
<td>row_c07d0c47c946</td>
<td>2</td>
<td>Single cell transcriptomics identifies a unique adipose lineage cell population that regulates bone marrow environment</td>
<td>Zhong L; Yao L; Tower RJ; Wei Y; Miao Z; Park J; Shrestha R; Wang L; Yu W; Holdreith N; Huang X; Zhang Y; Tong W; Gong Y; Ahn J; Susztak K; Dyment N; Li M; Long F; Chen C; Seale P; Qin L</td>
<td>2020</td>
<td>10.7554/eLife.54695</td>
<td>Single-cell ATAC-seq chromatin accessibility profiling of Col2-Cre bone marrow cells identified enhancer motifs driving marrow adipogenic lineage precursors.</td>
<td>Bone marrow</td>
<td>10x Genomics</td>
<td>7585</td>
<td>9</td>
<td>2686</td>
<td>12215</td>
<td>GSE145477</td>
<td>Fig. 1B</td>
<td>not_addressed</td>
<td>scRNA-seq of 7,585 Col2-lineage endosteal bone marrow mesenchymal cells identified 9 subpopulations including marrow adipogenic lineage precursors (MALPs) that maintain marrow vasculature and suppress osteogenesis.</td>
</tr>
<tr>
<td>row_c7db19bf816a</td>
<td>3</td>
<td>Single-cell transcriptomes and whole-brain projections of serotonin neurons in the mouse dorsal and median raphe nuclei</td>
<td>Ren J; Isakova A; Friedmann D; Zeng J; Grutzner SM; Pun A; Zhao GQ; Kolluru SS; Wang R; Lin R; Li P; Li A; Raymond JL; Luo Q; Luo M; Quake SR; Luo L</td>
<td>2019</td>
<td>10.7554/eLife.49424</td>
<td>Smart-seq2 transcriptomics resolved 11 serotonin neuron clusters across the dorsal and median raphe nuclei, and every cluster showed strictly sex-specific gene expression segregating male and female neurons into separate clusters.</td>
<td>Raphe nuclei</td>
<td>Smart-seq2</td>
<td>999</td>
<td>11</td>
<td>10000</td>
<td>NOT_FOUND</td>
<td>GSE135132</td>
<td>Fig. 1B</td>
<td>partially_supported</td>
<td>Smart-seq2 profiling of 999 serotonin neurons (709 from MR/pDR/cDR plus 290 from pDR) across mouse dorsal and median raphe nuclei identified 11 anatomically organized transcriptomic clusters linked to distinct whole-brain projection patterns.</td>
</tr>
<tr>
<td>row_58325affe655</td>
<td>4</td>
<td>Generation of Vascularized Brain Organoids to Study Neurovascular Interactions</td>
<td>Sun XY; Ju XC; Li Y; Zeng PM; Wu J; Zhou YY; Shen LB; Dong J; Chen YJ; Luo ZG</td>
<td>2022</td>
<td>10.7554/eLife.76707</td>
<td>Fusing mesoderm-derived vessel organoids with brain organoids produced vascularized brain organoids containing microglia-like immune cells that respond to lipopolysaccharide stimulation.</td>
<td>Brain organoids</td>
<td>10x Genomics</td>
<td>7000</td>
<td>9</td>
<td>NOT_FOUND</td>
<td>NOT_FOUND</td>
<td>SRP338043</td>
<td>Fig. 2A</td>
<td>supported</td>
<td>scRNA-seq of approximately 7,000 vessel-organoid cells resolved 9 major cell types, and fusion with cerebral organoids yielded vascularized brain organoids with blood-brain-barrier traits and functional microglia.</td>
</tr>
</tbody>
</table>
</div>
</details>
