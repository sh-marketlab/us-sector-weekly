import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from liqcalc import (direction_check, fixed_signal, pct_rank, pct_signal, tga_scenarios,  # noqa: E402
                     waterfall, worse)


def test_pct_rank_and_signal():
    h = list(range(1, 101))
    assert pct_rank(h, 10) == 10
    assert pct_signal(10, "low") == "注意"
    assert pct_signal(5, "low") == "警告"
    assert pct_signal(98, "high") == "警告"
    assert pct_signal(50, "high") == "正常"


def test_fixed_and_worse():
    assert fixed_signal(9.5, 5, 15) == "注意"
    assert fixed_signal(0.2, 100, None, bad="low") == "注意"
    assert worse("正常", "警告", None) == "警告"


def test_waterfall_sums():
    # Word 檔 10/28 當週：供給 −1.1、TGA +47.7、RRP +3.1、現金 −1.8、準備金 −68.8
    w = waterfall([("供給", -1.091), ("TGA", -47.725), ("其他存款等", -15.818), ("現金", 1.757),
                   ("逆回購", -3.146), ("其他負債與資本", -2.814)], -68.837)
    parts = [x["impact"] for x in w if not x.get("total")]
    assert abs(sum(parts) - (-68.8)) < 0.15
    assert w[-1]["impact"] == -68.8


def test_tga_scenarios():
    hist = [2850 + i for i in range(0, 330, 5)]
    sc = tga_scenarios(1015.6, 2895.2, hist, {"tga": {"end_dec_assumption_b": 850, "peak_b": 1025, "peak_band_b": 50}})
    assert sc[0]["tga_change"] == -165.6 and sc[0]["reserves_end"] == 3060.8
    assert sc[1]["reserves_end"] == 2835.8 and sc[2]["tga_change"] == 0


def test_direction():
    assert direction_check(-74.3, -68.8) == "方向一致"
    assert direction_check(-8.3, 3.2).startswith("方向不同")


def test_rmp_summary_progress_and_moves():
    from liqcalc import rmp_summary
    sch = {"periods": [
        {"start": "2026-10-15", "end": "2026-11-13", "rmp_b": 0, "reinv_b": 14.6},
        {"start": "2026-11-16", "end": "2026-12-11", "rmp_b": 0, "reinv_b": 14.0},
        {"start": "2026-12-14", "end": "2027-01-14", "rmp_b": 10, "reinv_b": 12.4}]}
    ops = [{"date": "2026-12-10", "settle": "2026-12-11", "type": "Outright Bill Purchase", "accepted_b": 3.0, "submitted_b": 30.0},
           {"date": "2026-12-15", "settle": "2026-12-16", "type": "Outright Bill Purchase", "accepted_b": 2.0, "submitted_b": 20.0},
           {"date": "2026-12-17", "settle": "2026-12-18", "type": "Outright Bill Purchase", "accepted_b": 2.8, "submitted_b": 33.396}]
    s = rmp_summary(ops, sch, "2026-12-18", "2026-12-16", "2026-12-09", ust_chg_wed=4.3, bills_chg_wed=4.2, mbs_chg_wed=-0.2,
                    sofr_iorb_bp=3)
    assert [h["move"] for h in s["history"]] == ["開始", "持平", "上調"]
    assert s["current"]["executed_b"] == 4.8 and s["current"]["ops"] == 2 and s["current"]["total_b"] == 22.4
    assert s["h41_check"]["settled_b"] == 5.0 and s["h41_check"]["net_proxy_b"] == 4.1
    assert s["recent"][0]["cover"] == 11.93 and s["signal"] == "方向" and s["cum_rmp_b"] == 10
    assert rmp_summary(ops, sch, "2026-12-18", sofr_iorb_bp=6)["signal"] == "注意"
    assert rmp_summary(ops, sch, "2027-01-20")["schedule_stale"] is True


def test_rmp_block_parses_nyfed_json(monkeypatch):
    import liquidity

    class R:
        def json(self):
            return {"treasury": {"auctions": [
                {"operationId": "OR 121726 1", "auctionStatus": "Results", "operationType": "Outright Bill Purchase",
                 "operationDate": "2026-12-17", "settlementDate": "2026-12-18", "maturityRangeStart": "2027-04-22",
                 "maturityRangeEnd": "2027-11-26", "operationDirection": "P", "totalParAmtSubmitted": 33396000000,
                 "totalParAmtAccepted": 2800000000, "details": []},
                {"operationId": "S1", "auctionStatus": "Results", "operationType": "Outright Bill Sale",
                 "operationDate": "2026-12-16", "settlementDate": "2026-12-17", "operationDirection": "S",
                 "totalParAmtSubmitted": 1, "totalParAmtAccepted": 1}]}}
    monkeypatch.setattr(liquidity, "get", lambda *a, **k: R())
    ops = liquidity.nyfed_tsy_ops()
    assert len(ops) == 1 and ops[0]["accepted_b"] == 2.8 and abs(ops[0]["submitted_b"] - 33.396) < 1e-9
    out = liquidity.rmp_block({"week": "2026-12-16", "prev_week": "2026-12-09",
                               "rows": [{"key": "ust", "chg_wed": 4.3}, {"key": "bills", "chg_wed": 4.2}, {"key": "mbs", "chg_wed": -0.2}]}, 3.0)
    assert out["history"] and out["h41_check"]["net_proxy_b"] == 4.1 and out["source_url"].startswith("https://www.newyorkfed.org")
