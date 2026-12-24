"""Per-invocation counters. Never persist model messages or credentials."""

from dataclasses import asdict, dataclass
import json


@dataclass
class Metrics:
    calls: int = 0
    retries: int = 0
    cached_batches: int = 0
    classified_blocks: int = 0
    review_blocks: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    reasoning_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    reported_tokens: int = 0
    calls_missing_usage: int = 0

    def record_usage(self, output):
        if isinstance(output, bytes):
            output = output.decode("utf-8", errors="replace")
        seen = set()
        incomplete = False
        for line in (output or "").splitlines():
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if not isinstance(event, dict) or event.get("type") != "step_finish":
                continue
            part = event.get("part") or {}
            if not isinstance(part, dict):
                incomplete = True
                continue
            key = part.get("id") or len(seen)
            if key in seen:
                continue
            seen.add(key)
            tokens = part.get("tokens")
            if not isinstance(tokens, dict) or not isinstance(tokens.get("cache", {}), dict):
                incomplete = True
                continue
            cache = tokens.get("cache", {})
            counts = (tokens.get("input", 0), tokens.get("output", 0), tokens.get("reasoning", 0),
                      cache.get("read", 0), cache.get("write", 0))
            if not all(type(value) is int and value >= 0 for value in counts):
                incomplete = True
                continue
            total = tokens.get("total")
            if type(total) is not int or total <= 0:
                total = sum(counts)
            if not total:
                incomplete = True
            self.input_tokens += counts[0]
            self.output_tokens += counts[1]
            self.reasoning_tokens += counts[2]
            self.cache_read_tokens += counts[3]
            self.cache_write_tokens += counts[4]
            self.reported_tokens += total
        if not seen or incomplete:
            self.calls_missing_usage += 1

    def summary(self, seconds):
        rate = self.review_blocks / self.classified_blocks if self.classified_blocks else None
        return {**asdict(self), "elapsed_seconds": round(seconds, 3),
                "review_rate": rate, "total_tokens": None if self.calls_missing_usage else self.reported_tokens}

    @classmethod
    def combine(cls, awards):
        total = cls()
        for metrics in awards:
            for key, value in vars(metrics).items():
                setattr(total, key, getattr(total, key) + value)
        return total
