## OAI Copilot Usage Reporter

This workspace contains small scripts to aggregate **oaicopilot** JSONL logs into a single usage/cost report and to visualize the result.

* `usage_report_from_folder.py` aggregates all matching JSONL log files in a folder.
* `visualize_usage_report.py` turns a generated `usage-report.json` into an interactive HTML chart.

Usage cost calculation is based on `usage.report` events only (failed requests are not charged).

---

## Install dependencies

```powershell
uv sync
```

This repo uses `pyproject.toml` (including `plotly` for the charts). The recommended way to install is `uv sync`.

---

## Pricing JSON format

Provide prices in **USD per 1,000,000 tokens**.

The file may either contain a top-level `models` mapping (preferred) or be a direct model->price mapping. A `*` entry is used as a fallback.

Example (`pricing.json` in this repo):

```json
{
	"models": {
		"gpt-5.4-nano": {
			"input_per_million": 0.2,
			"cached_input_per_million": 0.02,
			"output_per_million": 1.25
		},
		"*": {
			"input_per_million": 0.0,
			"cached_input_per_million": 0.0,
			"output_per_million": 0.0
		}
	}
}
```

Field meanings:

* `input_per_million`: non-cached prompt tokens (`prompt_tokens - cached_tokens`)
* `cached_input_per_million`: cached prompt tokens
* `output_per_million`: completion tokens

---

## Generate `usage-report.json`

Aggregate all JSONL logs in your Copilot logs folder:

```powershell
uv run -- python usage_report.py --logs-dir "$env:USERPROFILE\.copilot\oaicopilot\logs" --output out/usage-report.json --pricing pricing.json
```

### Options

Hourly instead of daily:

```powershell
uv run usage_report.py --logs-dir "$env:USERPROFILE\.copilot\oaicopilot\logs" --interval hourly --output out/usage-report.json --pricing pricing.json
```

Use a different log filename pattern (default: `*.log`):

```powershell
uv run usage_report.py --logs-dir "$env:USERPROFILE\.copilot\oaicopilot\logs" --output out/usage-report.json --pattern "oaicopilot-*.log" --pricing pricing.json
```

If you omit `--pricing`, costs in the report are `0`, but token usage is still computed.

---

## Visualize as interactive HTML

```powershell
uv run visualize_usage_report.py out/usage-report.json --output out/usage-report.html
```

The script opens the generated HTML in your browser.

---

## Output

The JSON report contains:

* `usage_records`: per time bucket + per model token counts and costs
* `totals`: aggregated totals across all records
* `request_starts` and `failed_requests` (failed requests are not included in billable usage)
