import argparse
import json
import webbrowser
from pathlib import Path
from typing import Any

import plotly.graph_objects as go
from plotly.subplots import make_subplots


TOKEN_COST_FIELDS = {
	"Input": "cost_input_usd",
	"Cached": "cost_cached_usd",
	"Output": "cost_output_usd",
}

TOKEN_COUNT_FIELDS = {
	"Input": "prompt_tokens_minus_cached",
	"Cached input": "cached_tokens",
	"Output": "completion_tokens",
}


def load_report(path: Path) -> dict[str, Any]:
	"""Load and minimally validate a usage report JSON file."""
	data = json.loads(path.read_text(encoding="utf-8"))
	if not isinstance(data, dict) or not isinstance(data.get("usage_records"), list):
		raise ValueError("The report must contain a usage_records list")
	if data.get("interval") not in {"hourly", "daily"}:
		raise ValueError("The report interval must be 'hourly' or 'daily'")
	return data


def make_periods(records: list[dict[str, Any]]) -> list[str]:
	"""Return all periods in sorted order, including zero-cost gaps."""
	return sorted({str(record["period_start"]) for record in records})


def values_by_period(
	records: list[dict[str, Any]], periods: list[str], model: str | None, field: str
) -> list[float]:
	"""Get a complete time series for one model/field, filling gaps with zero."""
	def extract(record: dict[str, Any]) -> float:
		if field == "prompt_tokens_minus_cached":
			prompt = float(record.get("prompt_tokens", 0) or 0)
			cached = float(record.get("cached_tokens", 0) or 0)
			return max(prompt - cached, 0.0)
		return float(record.get(field, 0) or 0)

	values = {
		(str(record["period_start"]), str(record["model"])): extract(record)
		for record in records
	}
	return [sum(values.get((period, model_name), 0.0) for model_name in [model]) if model else 0.0 for period in periods]


def build_figure(report: dict[str, Any]) -> go.Figure:
	records = report["usage_records"]
	periods = make_periods(records)
	models = sorted({str(record["model"]) for record in records})
	interval = str(report["interval"])

	figure = make_subplots(
		rows=3,
		cols=1,
		vertical_spacing=0.14,
		subplot_titles=(
			f"Cost by model ({interval} buckets)",
			"Cost by token type for selected model",
			"Token count by type for selected model",
		),
	)

	for model in models:
		figure.add_trace(
			go.Bar(
				x=periods,
				y=values_by_period(records, periods, model, "cost_usd"),
				name=model,
				hovertemplate="%{x}<br>%{y:.8f} USD<extra>" + model + "</extra>",
			),
			row=1,
			col=1,
		)

	# Add hidden cost and token-count charts for every model. The dropdown below
	# makes the selected model's pair visible.
	for model_index, model in enumerate(models):
		for label, field in TOKEN_COST_FIELDS.items():
			figure.add_trace(
				go.Bar(
					x=periods,
					y=values_by_period(records, periods, model, field),
					name=label,
					legendgroup=f"token-{model}",
					showlegend=True,
					visible=model_index == 0,
					hovertemplate="%{x}<br>%{y:.8f} USD<extra>"
						+ f"{label} — {model}</extra>",
				),
				row=2,
				col=1,
			)
		for label, field in TOKEN_COUNT_FIELDS.items():
			figure.add_trace(
				go.Bar(
					x=periods,
					y=values_by_period(records, periods, model, field),
					name=label,
					legendgroup=f"token-count-{model}",
					showlegend=False,
					visible=model_index == 0,
					hovertemplate="%{x}<br>%{y:,} tokens<extra>"
						+ f"{label} — {model}</extra>",
				),
				row=3,
				col=1,
			)

	model_trace_count = len(models)
	per_model_trace_count = len(TOKEN_COST_FIELDS) + len(TOKEN_COUNT_FIELDS)
	buttons = []
	for model_index, model in enumerate(models):
		visible = [True] * model_trace_count + [False] * (len(models) * per_model_trace_count)
		start = model_trace_count + model_index * per_model_trace_count
		visible[start : start + per_model_trace_count] = [True] * per_model_trace_count
		buttons.append(
			{
				"label": model,
				"method": "update",
				"args": [
					{"visible": visible},
					{"title": f"VS Code usage costs and tokens — {model}"},
				],
			}
		)

	figure.update_layout(
		title=f"VS Code usage costs and tokens — {models[0] if models else 'No model data'}",
		height=1050,
		barmode="stack",
		hovermode="x unified",
		bargap=0.15,
		template="plotly_white",
		margin={"t": 75, "b": 70, "l": 75, "r": 30},
		updatemenus=[
			{
				"buttons": buttons,
				"direction": "down",
				"x": 0.0,
				"xanchor": "left",
				"y": 1.08,
				"yanchor": "top",
				"showactive": True,
			}
		],
		annotations=[
			{
				"text": "Select model:",
				"showarrow": False,
				"x": 0.0,
				"y": 1.12,
				"xref": "paper",
				"yref": "paper",
				"xanchor": "left",
				"yanchor": "top",
			}
		],
	)
	for row in (1, 2, 3):
		figure.update_xaxes(title_text="Period (UTC)", row=row, col=1)
	figure.update_yaxes(title_text="Cost (USD)", tickformat="$,.6f", row=1, col=1)
	figure.update_yaxes(title_text="Cost (USD)", tickformat="$,.6f", row=2, col=1)
	figure.update_yaxes(title_text="Tokens", tickformat=",d", row=3, col=1)
	return figure


def main() -> None:
	parser = argparse.ArgumentParser(description="Visualize a VS Code usage report")
	parser.add_argument("report", type=Path, nargs="?", default=Path("usage-report.json"))
	parser.add_argument("-o", "--output", type=Path, default=Path("usage-report.html"))
	args = parser.parse_args()

	figure = build_figure(load_report(args.report))
	
	if args.output.parent and not args.output.parent.exists():
		args.output.parent.mkdir(parents=True, exist_ok=True)
 
	figure.write_html(args.output, include_plotlyjs=True, full_html=True)
	webbrowser.open(args.output.resolve().as_uri())
	print(f"Interactive report written to {args.output}")


if __name__ == "__main__":
	main()

