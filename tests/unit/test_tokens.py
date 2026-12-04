import pytest

from metatrack import model

# --- TC-H06: opus 1_000_000 input, 0 cache, 0 output -> priced at the opus row ---


def test_opus_cost_pinned():
    sample = {"agent": "a", "input": 1_000_000, "cacheRead": 0, "output": 0, "model": "claude-opus-4"}
    stats = model.token_stats(sample, "sonnet")
    assert stats["tier"] == "opus-4"
    assert stats["contextWindow"] == 200000
    assert stats["estCostUsd"] == 15.0
    assert stats["priceUnverified"] is False


def test_pricing_table_pinned():
    assert model.MODEL_PRICING["pro"] == {"in": 1.25, "cache": 0.3125, "out": 10.00}
    assert model.MODEL_PRICING["flash_lite"] == {"in": 0.10, "cache": 0.025, "out": 0.40}
    assert model.MODEL_PRICING["flash"] == {"in": 0.30, "cache": 0.075, "out": 2.50}
    assert model.MODEL_PRICING["gpt_oss"] == {"in": 0.15, "cache": 0.0375, "out": 0.60}
    claude = {
        "sonnet-5-5": (2, 0.10, 10), "sonnet-5": (2, 0.10, 10),
        "opus-5-5": (4, 0.20, 20),
        "opus-5": (5, 0.50, 25), "opus-4-6": (5, 0.50, 25), "opus-4-7": (5, 0.50, 25), "opus-4-8": (5, 0.50, 25),
        "opus-4-5": (5, 0.50, 25),
        "fable-5-2": (8, 0.20, 40), "mythos-5-2": (8, 0.20, 40),
        "fable-5": (10, 1.00, 50), "fable-5-1": (10, 1.00, 50),
        "sonnet-4-6": (3, 0.30, 15),
        "haiku-5-5": (0.10, 0.01, 0.50), "haiku-4-5": (1, 0.10, 5),
        "opus-4-1": (15, 1.50, 75), "opus-4": (15, 1.50, 75), "opus-3": (15, 1.50, 75),
        "sonnet-4-5": (3, 0.30, 15), "sonnet-4": (3, 0.30, 15), "sonnet-3-7": (3, 0.30, 15), "sonnet-3-5": (3, 0.30, 15),
        "haiku-3-5": (0.80, 0.08, 4), "haiku-3": (0.25, 0.03, 1.25),
    }
    for key, (i, c, o) in claude.items():
        assert model.MODEL_PRICING[key] == {"in": i, "cache": c, "out": o}, key
    assert set(model.MODEL_PRICING) == set(claude) | {"pro", "flash_lite", "flash", "gpt_oss"}


def test_sonnet_cost():
    sample = {"agent": "a", "input": 1_000_000, "cacheRead": 1_000_000, "output": 1_000_000, "model": "sonnet"}
    stats = model.token_stats(sample, "sonnet")
    assert stats["tier"] == "sonnet-5-5"
    assert stats["estCostUsd"] == round(2.00 + 0.10 + 10.00, 4)
    assert stats["contextWindow"] == 1000000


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


# --- Claude version-aware tier resolution ---


@pytest.mark.parametrize(
    "model_id,tier",
    [
        ("claude-sonnet-5-5", "sonnet-5-5"),
        ("claude-sonnet-5", "sonnet-5"),
        ("claude-opus-5-5", "opus-5-5"),
        ("claude-opus-4-7", "opus-4-7"),
        ("claude-fable-5-1", "fable-5-1"),
        ("claude-mythos-5-2", "mythos-5-2"),
        ("claude-haiku-4-5-20251001", "haiku-4-5"),
        ("claude-sonnet-5-5[1m]", "sonnet-5-5"),
        ("claude-opus-4-6[1m]", "opus-4-6"),
        ("us.anthropic.claude-opus-4-6-v1:0", "opus-4-6"),
        ("anthropic/claude-fable-5-2", "fable-5-2"),
        ("claude-opus-4-6@20260101", "opus-4-6"),
        ("CLAUDE-SONNET-4-6", "sonnet-4-6"),
        ("claude-3-5-sonnet-20241022", "sonnet-3-5"),
        ("claude-3-7-sonnet-20250219", "sonnet-3-7"),
        ("claude-3-haiku-20240307", "haiku-3"),
        ("claude-3-opus-20240229", "opus-3"),
        ("claude-sonnet-4-20250514", "sonnet-4"),
        ("sonnet", "sonnet-5-5"),
        ("opus", "opus-5-5"),
        ("haiku", "haiku-5-5"),
        ("fable", "fable-5-2"),
        ("mythos", "mythos-5-2"),
        ("claude-sonnet-4-5", "sonnet-4-5"),
        ("claude-opus-4-1", "opus-4-1"),
    ],
)
def test_claude_tier_resolution(model_id, tier):
    assert model.resolve_tier(model_id, "") == tier
    assert model.price_unverified(model_id, "") is False


@pytest.mark.parametrize(
    "model_id,tier",
    [
        ("claude-opus-9", "opus-5-5"),
        ("claude-opus-5-1", "opus-5-5"),
        ("claude-sonnet-6", "sonnet-5-5"),
        ("claude-sonnet-4-2", "sonnet-5-5"),
        ("claude-haiku-2", "haiku-5-5"),
        ("claude-fable-5-3", "fable-5-2"),
        ("claude-mythos-6", "mythos-5-2"),
    ],
)
def test_unlisted_version_priced_as_newest_and_unverified(model_id, tier):
    assert model.resolve_tier(model_id, "") == tier
    stats = model.token_stats({"agent": "a", "input": 1, "model": model_id}, "")
    assert stats["tier"] == tier
    assert stats["priceUnverified"] is True


def test_opus_4_1_cost():
    sample = {"agent": "a", "input": 1_000_000, "cacheRead": 0, "output": 1_000_000, "model": "claude-opus-4-1-20250805"}
    stats = model.token_stats(sample, "")
    assert stats["tier"] == "opus-4-1"
    assert stats["estCostUsd"] == 90.0
    assert stats["priceUnverified"] is False


def test_opus_9_cost_and_summary_flag():
    sample = {"agent": "a", "input": 1_000_000, "cacheRead": 0, "output": 1_000_000, "model": "claude-opus-9"}
    stats = model.token_stats(sample, "")
    assert stats["estCostUsd"] == 24.0
    ok = model.token_stats({"agent": "b", "input": 1, "model": "claude-opus-4-1"}, "")
    summary = model.token_summary([{"id": "a", "tokens": stats}, {"id": "b", "tokens": ok}])
    assert summary["totals"]["priceUnverifiedCount"] == 1


def test_unknown_claude_model_has_no_price():
    stats = model.token_stats({"agent": "a", "input": 100, "cacheRead": 0, "output": 0, "model": "claude-unknown"}, "")
    assert stats["tier"] is None
    assert stats["estCostUsd"] is None
    assert stats["contextWindow"] == 200000


def test_unknown_claude_model_falls_back_to_plan_model():
    assert model.resolve_tier("claude-unknown", "opus") == "opus-5-5"


def test_token_summary_marks_unknown_cost():
    agents = [
        {"id": "a", "tokens": model.token_stats({"agent": "a", "input": 1_000_000, "model": "claude-x"}, "")},
        {"id": "b", "tokens": model.token_stats({"agent": "b", "input": 1_000_000, "model": "sonnet"}, "")},
    ]
    summary = model.token_summary(agents)
    assert summary["totals"]["estCostUsd"] == 2.0
    assert summary["totals"]["costUnknown"] is True
    assert summary["byTask"]["a"]["costUnknown"] is True
    assert "costUnknown" not in summary["byTask"]["b"]


# --- cache reads and cache writes ---


def test_cache_read_priced_per_row():
    stats = model.token_stats({"agent": "a", "input": 0, "cacheRead": 1_000_000, "output": 0, "model": "claude-opus-5-5"}, "")
    assert stats["estCostUsd"] == 0.2


def test_cache_write_default_multiplier_is_1h():
    # input includes cacheWrite: 400k plain input + 600k cache write at sonnet-5-5 ($2 in).
    sample = {"agent": "a", "input": 1_000_000, "cacheWrite": 600_000, "cacheRead": 0, "output": 0, "model": "claude-sonnet-5-5"}
    stats = model.token_stats(sample, "")
    assert stats["cacheWrite"] == 600_000
    assert stats["estCostUsd"] == round((400_000 * 2 + 600_000 * 2 * 2.0) / 1e6, 4)


def test_cache_write_5m_multiplier():
    sample = {"agent": "a", "input": 1_000_000, "cacheWrite": 600_000, "cacheRead": 0, "output": 0, "model": "claude-sonnet-5-5"}
    stats = model.token_stats(sample, "", cache_write_mult=model.cache_write_multiplier("5m"))
    assert stats["estCostUsd"] == round((400_000 * 2 + 600_000 * 2 * 1.25) / 1e6, 4)


def test_cache_write_full_formula():
    sample = {"agent": "a", "input": 2_000_000, "cacheWrite": 1_000_000, "cacheRead": 3_000_000, "output": 500_000, "model": "claude-opus-4-6"}
    stats = model.token_stats(sample, "")
    assert stats["estCostUsd"] == round((1_000_000 * 5 + 1_000_000 * 5 * 2.0 + 3_000_000 * 0.5 + 500_000 * 25) / 1e6, 4)


def test_cache_write_exceeding_input_clamps_plain_input():
    sample = {"agent": "a", "input": 100, "cacheWrite": 1_000_000, "output": 0, "model": "claude-haiku-4-5"}
    stats = model.token_stats(sample, "")
    assert stats["estCostUsd"] == 2.0


@pytest.mark.parametrize("ttl,mult", [("5m", 1.25), ("5M", 1.25), ("1h", 2.0), (None, 2.0), ("", 2.0), ("junk", 2.0)])
def test_cache_write_multiplier_env_values(ttl, mult):
    assert model.cache_write_multiplier(ttl) == mult


def test_parser_counts_cache_creation_input_tokens():
    sample = {"agent": "a", "input": 1_000_000, "cache_creation_input_tokens": 1_000_000, "output": 0, "model": "claude-haiku-5-5"}
    stats = model.token_stats(sample, "")
    assert stats["cacheWrite"] == 1_000_000
    assert stats["estCostUsd"] == 0.2


@pytest.mark.parametrize("bad", [-5, "12", True, None, [1]])
def test_bad_cache_write_is_zero(bad):
    sample = {"agent": "a", "input": 1_000_000, "cacheWrite": bad, "output": 0, "model": "claude-sonnet-5-5"}
    stats = model.token_stats(sample, "")
    assert stats["cacheWrite"] == 0
    assert stats["estCostUsd"] == 2.0


# --- context windows ---


@pytest.mark.parametrize(
    "model_id,window",
    [
        ("claude-sonnet-5-5", 1000000),
        ("claude-haiku-5-5", 1000000),
        ("claude-fable-5", 1000000),
        ("claude-mythos-5-2", 1000000),
        ("claude-opus-4-6", 1000000),
        ("claude-sonnet-4-6[1m]", 1000000),
        ("sonnet", 1000000),
        ("haiku", 1000000),
        ("claude-haiku-4-5", 200000),
        ("claude-sonnet-4-5", 200000),
        ("claude-3-5-sonnet-20241022", 200000),
        ("claude-unknown", 200000),
    ],
)
def test_claude_context_window(model_id, window):
    stats = model.token_stats({"agent": "a", "input": 1, "model": model_id}, "")
    assert stats["contextWindow"] == window
