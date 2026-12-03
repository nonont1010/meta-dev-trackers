from metatrack import model

# --- TC-H06: opus 1_000_000 input, 0 cache, 0 output -> estCostUsd 15.0 ---


def test_opus_cost_pinned():
    sample = {"agent": "a", "input": 1_000_000, "cacheRead": 0, "output": 0, "model": "claude-opus-4"}
    stats = model.token_stats(sample, "sonnet")
    assert stats["tier"] == "opus"
    assert stats["contextWindow"] == 200000
    assert stats["estCostUsd"] == 15.0


def test_pricing_table_pinned():
    assert model.MODEL_PRICING["pro"] == {"in": 1.25, "cache": 0.3125, "out": 10.00}
    assert model.MODEL_PRICING["flash_lite"] == {"in": 0.10, "cache": 0.025, "out": 0.40}
    assert model.MODEL_PRICING["flash"] == {"in": 0.30, "cache": 0.075, "out": 2.50}
    assert model.MODEL_PRICING["opus"] == {"in": 15.00, "cache": 1.50, "out": 75.00}
    assert model.MODEL_PRICING["sonnet"] == {"in": 3.00, "cache": 0.30, "out": 15.00}
    assert model.MODEL_PRICING["haiku"] == {"in": 0.80, "cache": 0.08, "out": 4.00}
    assert model.MODEL_PRICING["fable"] == {"in": 3.00, "cache": 0.30, "out": 15.00}
    assert model.MODEL_PRICING["gpt_oss"] == {"in": 0.15, "cache": 0.0375, "out": 0.60}


def test_sonnet_cost():
    sample = {"agent": "a", "input": 1_000_000, "cacheRead": 1_000_000, "output": 1_000_000, "model": "sonnet"}
    stats = model.token_stats(sample, "sonnet")
    expected = round((1_000_000 * 3.00 + 1_000_000 * 0.30 + 1_000_000 * 15.00) / 1e6, 4)
    assert stats["estCostUsd"] == expected
    assert stats["contextWindow"] == 200000


def test_gpt_oss_context_window():
    sample = {"agent": "a", "input": 100, "cacheRead": 0, "output": 0, "model": "gpt-oss-120b"}
    stats = model.token_stats(sample, "")
    assert stats["tier"] == "gpt_oss"
    assert stats["contextWindow"] == 128000


def test_unknown_model_context_window_and_flash_tier():
    sample = {"agent": "a", "input": 100, "cacheRead": 0, "output": 0, "model": "some-random-thing"}
    stats = model.token_stats(sample, "")
    assert stats["tier"] == "flash"
    assert stats["contextWindow"] == 1000000


def test_context_used_defaults_to_input_plus_cache():
    sample = {"agent": "a", "input": 10, "cacheRead": 5, "output": 2, "model": "sonnet"}
    stats = model.token_stats(sample, "")
    assert stats["contextUsed"] == 15


def test_context_used_explicit_is_kept():
    sample = {"agent": "a", "input": 10, "cacheRead": 5, "output": 2, "contextUsed": 999, "model": "sonnet"}
    stats = model.token_stats(sample, "")
    assert stats["contextUsed"] == 999


def test_cache_hit_pct():
    sample = {"agent": "a", "input": 50, "cacheRead": 50, "output": 0, "model": "sonnet"}
    stats = model.token_stats(sample, "")
    assert stats["cacheHitPct"] == 50.0


def test_cache_hit_pct_zero_denominator():
    sample = {"agent": "a", "input": 0, "cacheRead": 0, "output": 0, "model": "sonnet"}
    stats = model.token_stats(sample, "")
    assert stats["cacheHitPct"] == 0


def test_resolve_tier_gpt_oss_variants():
    assert model.resolve_tier("gpt-oss-20b", "") == "gpt_oss"
    assert model.resolve_tier("gpt_oss_20b", "") == "gpt_oss"


def test_resolve_tier_flash_lite_variants():
    assert model.resolve_tier("flash-lite", "") == "flash_lite"
    assert model.resolve_tier("gemini-flash-lite", "") == "flash_lite"


def test_resolve_tier_pro_neon():
    assert model.resolve_tier("gemini-pro", "") == "pro"
    assert model.resolve_tier("neon-model", "") == "pro"


def test_token_summary_structure():
    agents = [
        {
            "id": "a", "phase": "p1", "role": "backend",
            "tokens": model.token_stats({"agent": "a", "input": 100, "cacheRead": 0, "output": 0, "model": "sonnet"}, ""),
        },
        {
            "id": "b", "phase": "p1", "role": "backend",
            "tokens": None,
        },
    ]
    summary = model.token_summary(agents)
    assert set(summary.keys()) == {"totals", "byModel", "byTask", "byPhase", "byRole"}
    assert summary["totals"]["input"] == 100
    assert "cacheHitPct" in summary["totals"]
    assert summary["byTask"]["a"]["input"] == 100
    assert "b" not in summary["byTask"]
    assert summary["byPhase"]["p1"]["input"] == 100
    assert summary["byRole"]["backend"]["input"] == 100
