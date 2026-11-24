# Preflight And Run Commands

Once the app is installed, LM Studio is running, and `app/config.json` is ready, you can verify your setup and start extracting.

## Check Readiness First

Run preflight from the repository root to verify your config, inputs, and LM Studio connection before starting a long job:

```bash
python scripts/papers_to_table.py preflight --config app/config.json
```

This checks the config file, table/schema/PDF paths, output directory, provider settings, and whether the configured model is reachable in LM Studio.

## Start the Browser App

For interactive review with highlighted PDF evidence (the recommended workflow):

```bash
python scripts/papers_to_table.py review
```

Open the complete session URL printed in the terminal, including its `#` fragment. Each restart prints a fresh URL.

## Run Headless

For scripted or unattended runs without the browser UI:

```bash
python scripts/papers_to_table.py headless \
  --config app/config.json \
  --accept-all \
  --export
```

`--accept-all` explicitly opts into auto-accepting proposals without human review.
