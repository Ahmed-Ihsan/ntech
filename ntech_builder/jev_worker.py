"""Score news items with the local Jev model; runs under its own interpreter.

Reads a JSON array of records on stdin and prints one JSON verdict per line, so that
a caller which gives up part way still keeps the finished ones.
"""

import json
import sys

# The rejection thresholds were measured against this exact wording.
QUESTIONS = [
    {"t": "noul", "ins": "This item is about technology.", "crit": None},
    {
        "t": "noul",
        "ins": "This item is an advertisement, a sales deal, or self-promotion rather than "
        "news or an informative article.",
        "crit": None,
    },
]


def main() -> None:
    model_dir = sys.argv[1]
    # Replaces the script's directory so package modules cannot shadow the runtime's imports.
    sys.path[0] = model_dir
    from jev_style_decision_gguf import JevStyleDecisionGGUF

    records = json.load(sys.stdin)
    # CPU only: a language model kept loaded for other work usually fills the GPU.
    model = JevStyleDecisionGGUF(
        model_dir, quant="Q4_K_M", n_gpu_layers=0, threads=8, many_mode="batched"
    )
    try:
        for record in records:
            state = {key: record[key] for key in ("title", "summary", "source")}
            try:
                tech, promo = model.decide_many(state, QUESTIONS)
            # One item the runtime cannot score must not leave the rest unjudged.
            except (ValueError, ArithmeticError, RuntimeError) as exc:
                print(f"{record['url']}: {exc}", file=sys.stderr)
                continue
            verdict = {
                "url": record["url"],
                "tech": tech["probabilities"]["true"],
                "promo": promo["probabilities"]["true"],
            }
            print(json.dumps(verdict), flush=True)
    finally:
        model.close()


if __name__ == "__main__":
    main()
