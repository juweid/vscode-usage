import argparse
import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


DEFAULT_LOGS_DIR = Path("~/.copilot/oaicopilot/logs").expanduser()


def parse_timestamp(value: str) -> datetime:
	"""Parse an ISO-8601 timestamp and normalize it to UTC."""
	return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def load_pricing(path: Path | None) -> dict[str, dict[str, float]]:
	"""Load prices in USD per one million tokens.

	The JSON may either be a model-to-price mapping or contain a top-level
	``models`` mapping. ``*`` is used as a fallback model price.
	"""
	if path is None:
		return {}
	data = json.loads(path.read_text(encoding="utf-8"))
	return data.get("models", data)


def price_for(model: str, pricing: dict[str, dict[str, float]]) -> dict[str, float]:
	return pricing.get(model, pricing.get("*", {}))


def bucket_start(timestamp: datetime, interval: str) -> datetime:
	if interval == "hourly":
		return timestamp.replace(minute=0, second=0, microsecond=0)
	return timestamp.replace(hour=0, minute=0, second=0, microsecond=0)


def aggregate(log_path: Path, interval: str, pricing: dict[str, dict[str, float]]) -> dict[str, Any]:
	records: dict[tuple[datetime, str], dict[str, Any]] = {}
	errors = 0
	request_starts = 0

	with log_path.open(encoding="utf-8") as log_file:
		for line_number, line in enumerate(log_file, 1):
			if not line.strip():
				continue
			try:
				event = json.loads(line)
			except json.JSONDecodeError as exc:
				raise ValueError(f"Invalid JSON in line {line_number}: {exc}") from exc

			tag = event.get("tag")
			data = event.get("data") or {}
			if tag == "request.start":
				request_starts += 1
			if tag == "request.error":
				errors += 1
			if tag != "usage.report" or not data.get("usage"):
				continue

			timestamp = parse_timestamp(event["ts"])
			model = str(data.get("modelId", "unknown"))
			usage = data["usage"]
			key = (bucket_start(timestamp, interval), model)
			if key not in records:
				records[key] = {
					"period_start": key[0].isoformat().replace("+00:00", "Z"),
					"model": model,
					"requests": 0,
					"prompt_tokens": 0,
					"cached_tokens": 0,
					"completion_tokens": 0,
					"total_tokens": 0,
					"cost_input_usd": 0.0,
					"cost_cached_usd": 0.0,
					"cost_output_usd": 0.0,
					"cost_usd": 0.0,
				}
			row = records[key]
			prompt = int(usage.get("prompt_tokens", 0) or 0)
			cached = int((usage.get("prompt_tokens_details") or {}).get("cached_tokens", 0) or 0)
			completion = int(usage.get("completion_tokens", 0) or 0)
			total = int(usage.get("total_tokens", prompt + completion) or 0)
			prices = price_for(model, pricing)
			input_rate = float(prices.get("input_per_million", 0))
			cached_rate = float(prices.get("cached_input_per_million", input_rate))
			output_rate = float(prices.get("output_per_million", 0))

			row["requests"] += 1
			row["prompt_tokens"] += prompt
			row["cached_tokens"] += cached
			row["completion_tokens"] += completion
			row["total_tokens"] += total
			row["cost_input_usd"] += ((prompt - cached) * input_rate) / 1_000_000
			row["cost_cached_usd"] += (cached * cached_rate) / 1_000_000
			row["cost_output_usd"] += (completion * output_rate) / 1_000_000
			row["cost_usd"] += ((prompt - cached) * input_rate + cached * cached_rate + completion * output_rate) / 1_000_000

	rows = sorted(records.values(), key=lambda item: (item["period_start"], item["model"]))
	for row in rows:
		row["cost_usd"] = round(row["cost_usd"], 8)
		row["cost_input_usd"] = round(row.get("cost_input_usd", 0.0), 8)
		row["cost_cached_usd"] = round(row.get("cost_cached_usd", 0.0), 8)
		row["cost_output_usd"] = round(row.get("cost_output_usd", 0.0), 8)
	return {
		"source": str(log_path),
		"interval": interval,
		"generated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
		"request_starts": request_starts,
		"failed_requests": errors,
		"usage_records": rows,
		"totals": totals(rows),
	}


def totals(rows: list[dict[str, Any]]) -> dict[str, Any]:
	result: dict[str, Any] = defaultdict(int)
	for row in rows:
		for field in (
			"requests",
			"prompt_tokens",
			"cached_tokens",
			"completion_tokens",
			"total_tokens",
		):
			result[field] += row[field]
		result["cost_usd"] += row["cost_usd"]
		result["cost_input_usd"] += row["cost_input_usd"]
		result["cost_cached_usd"] += row["cost_cached_usd"]
		result["cost_output_usd"] += row["cost_output_usd"]
	result["cost_usd"] = round(float(result["cost_usd"]), 8)
	result["cost_input_usd"] = round(float(result["cost_input_usd"]), 8)
	result["cost_cached_usd"] = round(float(result["cost_cached_usd"]), 8)
	result["cost_output_usd"] = round(float(result["cost_output_usd"]), 8)
	return dict(result)


def merge_usage_records(usage_records: list[dict[str, Any]]) -> list[dict[str, Any]]:
	index: dict[tuple[str, str], dict[str, Any]] = {}

	fields = (
		"requests",
		"prompt_tokens",
		"cached_tokens",
		"completion_tokens",
		"total_tokens",
		"cost_usd",
		"cost_input_usd",
		"cost_cached_usd",
		"cost_output_usd",
	)

	for row in usage_records:
		period_start = str(row["period_start"])
		model = str(row["model"])
		key = (period_start, model)

		if key not in index:
			index[key] = {
				"period_start": period_start,
				"model": model,
				"requests": 0,
				"prompt_tokens": 0,
				"cached_tokens": 0,
				"completion_tokens": 0,
				"total_tokens": 0,
				"cost_usd": 0.0,
				"cost_input_usd": 0.0,
				"cost_cached_usd": 0.0,
				"cost_output_usd": 0.0,
			}

		acc = index[key]
		for field in fields:
			acc[field] += row[field]

	rows = sorted(index.values(), key=lambda item: (item["period_start"], item["model"]))
	for row in rows:
		row["cost_usd"] = round(float(row["cost_usd"]), 8)
		row["cost_input_usd"] = round(float(row["cost_input_usd"]), 8)
		row["cost_cached_usd"] = round(float(row["cost_cached_usd"]), 8)
		row["cost_output_usd"] = round(float(row["cost_output_usd"]), 8)

	return rows


def main() -> None:
	parser = argparse.ArgumentParser(description="Aggregate multiple oaicopilot JSONL logs into one usage report")
	parser.add_argument("--logs-dir", type=Path, default=DEFAULT_LOGS_DIR, help="Directory with JSONL log files")
	parser.add_argument("-o", "--output", type=Path, default=Path("usage-report.json"), help="Output JSON file")
	parser.add_argument("--interval", choices=("hourly", "daily"), default="daily", help="Aggregation interval")
	parser.add_argument("--pricing", type=Path, help="JSON with prices in USD per 1 million tokens")
	parser.add_argument("--pattern", type=str, default="*.log", help="File name pattern in the folder (e.g. *.jsonl)")
	args = parser.parse_args()

	if not args.logs_dir.is_dir():
		raise SystemExit(f"Logs directory does not exist or is not a directory: {args.logs_dir}")

	files = sorted(p for p in args.logs_dir.glob(args.pattern) if p.is_file())
	if not files:
		raise SystemExit(f"No files found matching pattern '{args.pattern}' in {args.logs_dir}")

	pricing = load_pricing(args.pricing)

	request_starts_total = 0
	failed_requests_total = 0
	all_usage_records: list[dict[str, Any]] = []

	for log_path in files:
		report = aggregate(log_path, args.interval, pricing)
		request_starts_total += int(report["request_starts"])
		failed_requests_total += int(report["failed_requests"])
		all_usage_records.extend(report["usage_records"])

	usage_records = merge_usage_records(all_usage_records)
	final_totals = totals(usage_records)

	final_report: dict[str, Any] = {
		"source": {
			"logs_dir": str(args.logs_dir),
			"files": [str(p) for p in files],
		},
		"interval": args.interval,
		"generated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
		"request_starts": request_starts_total,
		"failed_requests": failed_requests_total,
		"usage_records": usage_records,
		"totals": final_totals,
	}

	if args.output.parent and not args.output.parent.exists():
		args.output.parent.mkdir(parents=True, exist_ok=True)
	args.output.write_text(
		json.dumps(final_report, ensure_ascii=False, indent=2) + "\n",
		encoding="utf-8",
	)
	print(f"Report written: {args.output} ({len(files)} log files, {len(usage_records)} period/model rows)")


if __name__ == "__main__":
	main()
