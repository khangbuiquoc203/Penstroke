"""One company queues 300 questions at once. Measure how long another company's questions wait.

The same again with a queue that takes the oldest question first, to see what the rule is worth.
"""

from __future__ import annotations

import statistics
import sys
import uuid
from concurrent.futures import ProcessPoolExecutor

from proofs.fairness.measure import AT_ONCE, FLOOD, MODEL_SECONDS, run_alone
from proofs.report import Report
from proofs.throwaway import remove_server, start_server

WANTED = 1.0  # seconds in the median


def main() -> int:
    """Return 0 only if the median is under a second, and is not without the rule."""
    server = start_server(name := f"penstroke-fairness-{uuid.uuid4().hex[:8]}")
    try:
        with ProcessPoolExecutor(2) as pool:
            with_rule = pool.submit(run_alone, server, fair=True)
            without = pool.submit(run_alone, server, fair=False)
            waits, control = sorted(with_rule.result()), sorted(without.result())
    finally:
        remove_server(name)
    median, control_median = statistics.median(waits), statistics.median(control)
    passed = median < WANTED <= control_median
    report = Report(
        name="fairness",
        passed=passed,
        conditions={"questions_queued_by_one_company": FLOOD, "questions_at_once": AT_ONCE,
                    "model": f"a stand-in that takes {MODEL_SECONDS} s for each of two calls"},
        sample_size=len(waits),
        results={
            "median_seconds": round(median, 3), "longest_seconds": round(waits[-1], 3),
            "control_oldest_first": {"median_seconds": round(control_median, 3),
                                     "longest_seconds": round(control[-1], 3)},
        },
    )  # fmt: skip
    print(f"median {median:.2f} s, longest {waits[-1]:.2f} s")
    print(f"oldest first: median {control_median:.2f} s, longest {control[-1]:.2f} s")
    print(f"Saved to {report.save()}")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
