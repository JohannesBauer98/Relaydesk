# Standard USD per million tokens, short and long context respectively.
# https://developers.openai.com/api/docs/pricing (2026-12-20)
# Each tuple lists uncached input, cached input and output.
_RATES = {
    "gpt-6.2-sol": ((2, 0.10, 10), (4, 0.20, 15)),
    "gpt-6.1-terra": ((1, 0.05, 5), (2, 0.10, 7.5)),
    "gpt-6-luna": ((0.10, 0.01, 0.50), (0.20, 0.02, 0.75)),
    "gpt-6.3-astra": ((8, 0.40, 40), (16, 0.80, 60)),
}


def _estimate_cost(metadata):
    rates = _RATES.get(metadata["model"])
    if not rates or "output_tokens" not in metadata:
        return
    inputs = metadata["input_tokens"]
    cached = metadata["cached_input_tokens"]
    regular, discounted, output = rates[inputs > 272_000]
    metadata["estimated_cost_usd"] = {
        "input": round(((inputs - cached) * regular + cached * discounted) / 1e6, 8),
        "output": round(metadata["output_tokens"] * output / 1e6, 8),
    }
