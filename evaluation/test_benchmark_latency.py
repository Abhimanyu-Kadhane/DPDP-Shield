from types import SimpleNamespace

import pytest

from evaluation import benchmark_latency as benchmark
from evaluation.scoring import EvaluationError


def test_overall_statistics_use_the_raw_samples_from_all_passes():
    passes = [[4, 1, 3, 2], [5, 6, 7, 8], [9, 10, 11, 12], [13, 14, 15, 16], [1000, 17, 100, 18]]

    overall, by_pass, zeros = benchmark.summarize_passes(passes, samples_per_pass=4)

    assert overall == (10.5, 100)
    assert by_pass == [(2.5, 4), (6.5, 8), (10.5, 12), (14.5, 16), (59.0, 1000)]
    assert zeros == 0


@pytest.mark.parametrize("samples", [[], [-1], [1.5], [True]])
def test_invalid_durations_are_rejected(samples):
    with pytest.raises(EvaluationError, match="integer nanosecond observations"):
        benchmark.latency_stats(samples)


@pytest.mark.parametrize("passes", [[[0]] * 4, [[0]] * 4 + [[]]])
def test_partial_passes_are_rejected(passes):
    with pytest.raises(EvaluationError, match="5 complete passes"):
        benchmark.summarize_passes(passes, samples_per_pass=1)


def test_gateway_reply_is_checked_after_timing_and_can_be_transformed(monkeypatch):
    events = []
    ticks = iter((10, 250))
    payload = {"model": "mock", "messages": [{"role": "user", "content": "Synthetic message."}]}

    def clock():
        events.append("clock")
        return next(ticks)

    def response_json():
        events.append("json")
        return {"model": "mock", "choices": [{"message": {"role": "assistant", "content": "Ask [PERSON_1]."}}]}

    def post(route, *, json):
        assert route == benchmark.CHAT_URL and json is payload
        events.append("post")
        return SimpleNamespace(status_code=200, json=response_json)

    monkeypatch.setattr(benchmark, "perf_counter_ns", clock)
    assert benchmark.call_gateway(SimpleNamespace(post=post), payload, measured=True) == 240
    assert events == ["clock", "post", "clock", "json"]


def test_warmup_failure_stops_the_workload():
    completed = []

    def failed_call(payload, measured):
        completed.append(measured)
        benchmark.validate_gateway_reply(SimpleNamespace(status_code=403))

    with pytest.raises(EvaluationError, match=r"warm-up, workload position 1: Gateway returned HTTP 403"):
        benchmark.measure_workload([{}, {}], failed_call)
    assert completed == [False]
