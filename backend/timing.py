"""How long each step takes in total, printed at the end of a pipeline."""

from collections import Counter
from contextlib import contextmanager
from time import perf_counter

seconds: Counter[str] = Counter()


@contextmanager
def timed(step: str):
    start = perf_counter()
    try:
        yield
    finally:
        seconds[step] += perf_counter() - start


def report() -> str:
    """ "photo model 412s, Gemini 38s". Steps overlap, so they add up to more than the total."""
    return ", ".join(f"{step} {total:.0f}s" for step, total in seconds.most_common())
