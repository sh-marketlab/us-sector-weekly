"""流動性模組的純計算函式（不碰網路，方便測試）。

單位一律：十億美元（B）、百分比（%）、基點（bp）。
"""
from __future__ import annotations

import math
from typing import Iterable, Optional

import pandas as pd

LEVELS = ["正常", "注意", "警告"]          # ● ▲ ■
ICON = {"正常": "●", "注意": "▲", "警告": "■", "方向": "○", "解讀": "○"}


def r(x, n: int = 2):
    if x is None:
        return None
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    if math.isnan(x) or math.isinf(x):
        return None
    return round(x, n)


def last_on_or_before(s: pd.Series, d) -> Optional[float]:
    if s is None or not len(s):
        return None
    s = s.dropna()
    sub = s[s.index <= pd.Timestamp(d)]
    return float(sub.iloc[-1]) if len(sub) else None


def pct_rank(hist: Iterable[float], v: float) -> Optional[float]:
    """一年位置＝歷史值中「不高於目前值」的比例（0–100）。"""
    h = [float(x) for x in hist if x is not None and not pd.isna(x)]
    if not h or v is None or pd.isna(v):
        return None
    return round(100.0 * sum(1 for x in h if x <= v) / len(h), 0)


def quantile(hist: Iterable[float], q: float) -> Optional[float]:
    h = pd.Series([x for x in hist if x is not None and not pd.isna(x)], dtype=float)
    return float(h.quantile(q)) if len(h) else None


def worse(*levels: Optional[str]) -> Optional[str]:
    lv = [x for x in levels if x in LEVELS]
    return max(lv, key=LEVELS.index) if lv else None


def pct_signal(p: Optional[float], bad: str) -> Optional[str]:
    """★ 一年分布判定：較差方向第 80 百分位▲、第 95 百分位■（低為差則用 20／5）。邊界歸較差側。"""
    if p is None or bad not in ("high", "low"):
        return None
    if bad == "high":
        return "警告" if p >= 95 else "注意" if p >= 80 else "正常"
    return "警告" if p <= 5 else "注意" if p <= 20 else "正常"


def fixed_signal(v: Optional[float], warn_at=None, alert_at=None, bad: str = "high") -> Optional[str]:
    """☆ 固定門檻判定。bad=high：v≥warn_at 注意、v≥alert_at 警告；bad=low 反向。"""
    if v is None:
        return None
    if bad == "high":
        if alert_at is not None and v >= alert_at:
            return "警告"
        if warn_at is not None and v >= warn_at:
            return "注意"
        return "正常"
    if alert_at is not None and v <= alert_at:
        return "警告"
    if warn_at is not None and v <= warn_at:
        return "注意"
    return "正常"


def waterfall(items, d_reserves=None):
    """準備金變化分解（週平均變化）。

    items：[(名稱, 對準備金的影響)]，正值＝使準備金增加（吸收項請先取負號）。
    若給 d_reserves，差額另列「其他（四捨五入差）」，並附合計列，保證加總＝準備金變化。
    """
    out = [{"name": n, "impact": r(v, 1)} for n, v in items]
    known = sum(v for _, v in items if v is not None)
    if d_reserves is not None:
        gap = d_reserves - known
        if abs(gap) >= 0.05:
            out.append({"name": "其他（差額）", "impact": r(gap, 1)})
        out.append({"name": "合計 準備金", "impact": r(d_reserves, 1), "total": True})
    return out


def tga_scenarios(tga_now, reserves_now, reserves_hist, qra: dict | None):
    """TGA 情境 A／B／C：假設其他因素不變，TGA 增減一對一反映到準備金。"""
    if tga_now is None or reserves_now is None:
        return []
    t = (qra or {}).get("tga", {})
    end = t.get("end_dec_assumption_b") or 850
    peak = (t.get("peak_b") or 1025) + (t.get("peak_band_b") or 50)
    sc = [("A 過峰後下降", f"降至財政部年底假設 {end:,.0f}", end),
          ("B 繼續累積", f"升至財政部高峰估計上緣 {peak:,.0f}", peak),
          ("C 橫盤", "維持目前水準", tga_now)]
    out = []
    for name, path, target in sc:
        dt = target - tga_now
        res = reserves_now - dt
        p = pct_rank(reserves_hist, res)
        out.append({"name": name, "path": path, "tga_change": r(dt, 1), "reserves_end": r(res, 1),
                    "pct": p, "signal": pct_signal(p, "low")})
    return out


def direction_check(wed_change, avg_change):
    if wed_change is None or avg_change is None:
        return None
    same = (wed_change >= 0) == (avg_change >= 0)
    return "方向一致" if same else "方向不同，趨勢以週平均判讀"


def bid_to_cover_band(btc):
    """☆ 自訂顏色：>3 綠、2.5–3 黃、<2.5 橘。"""
    if btc is None:
        return None
    return "強" if btc > 3 else "普通" if btc >= 2.5 else "偏弱"


# ============================================================ RMP 準備金管理購債
def _d(x):
    return pd.Timestamp(x).normalize() if x else None


def rmp_summary(ops: list[dict], schedule: dict, today, h41_week=None, h41_prev_week=None,
                ust_chg_wed=None, bills_chg_wed=None, mbs_chg_wed=None, sofr_iorb_bp=None) -> dict:
    """把紐約聯準銀行每筆購債結果對照月度計畫（RMP＋MBS 本金再投資）。

    ops：[{date, settle, type, accepted_b, submitted_b}]，只放買進（P）。
    schedule：{"periods": [{start, end, rmp_b, reinv_b}]}，依紐約聯準銀行 operational details 頁手動維護。
    每筆操作不分 RMP 或再投資，所以「執行量」是兩者合計；RMP 只能從計畫額與資產負債表淨增推估。
    """
    today = _d(today)
    periods = sorted(schedule.get("periods") or [], key=lambda p: p["start"])
    hist, prev_rmp = [], None
    for p in periods:
        rmp = p.get("rmp_b") or 0.0
        if prev_rmp is None:
            move = "開始"
        elif rmp > prev_rmp:
            move = "上調"
        elif rmp < prev_rmp:
            move = "暫停" if rmp == 0 else "下調"
        else:
            move = "持平"
        hist.append({"start": p["start"], "end": p["end"], "rmp_b": r(rmp, 1), "reinv_b": r(p.get("reinv_b"), 1),
                     "total_b": r(rmp + (p.get("reinv_b") or 0), 1), "move": move})
        prev_rmp = rmp
    started = [h for h in hist if _d(h["start"]) <= today]
    cur = next((h for h in started if _d(h["start"]) <= today <= _d(h["end"])), started[-1] if started else None)
    out: dict = {"history": hist, "schedule_updated": schedule.get("updated"),
                 "cum_rmp_b": r(sum(h["rmp_b"] or 0 for h in started), 1),
                 "schedule_stale": bool(started) and today > _d(started[-1]["end"])}
    ops = sorted(ops, key=lambda o: o["date"])
    if cur:
        s, e = _d(cur["start"]), _d(cur["end"])
        in_p = [o for o in ops if s <= _d(o["date"]) <= e]
        done = sum(o.get("accepted_b") or 0 for o in in_p)
        span = (e - s).days + 1
        elapsed = max(0, min(span, (today - s).days + 1))
        pct_done = 100 * done / cur["total_b"] if cur["total_b"] else None
        pct_time = 100 * elapsed / span if span else None
        pace = None
        if pct_done is not None and pct_time is not None:
            pace = "超前" if pct_done > pct_time + 25 else "落後" if pct_done < pct_time - 25 else "如期"
        out["current"] = {**cur, "executed_b": r(done, 2), "ops": len(in_p), "pct_done": r(pct_done, 0),
                          "pct_time": r(pct_time, 0), "pace": pace}
    if h41_week and h41_prev_week:
        a, b = _d(h41_prev_week), _d(h41_week)
        settled = sum(o.get("accepted_b") or 0 for o in ops if o.get("settle") and a < _d(o["settle"]) <= b)
        net = None if ust_chg_wed is None or mbs_chg_wed is None else ust_chg_wed + mbs_chg_wed
        out["h41_check"] = {"week": h41_week, "settled_b": r(settled, 2), "bills_chg_wed": r(bills_chg_wed, 1),
                            "ust_chg_wed": r(ust_chg_wed, 1), "mbs_chg_wed": r(mbs_chg_wed, 1), "net_proxy_b": r(net, 1),
                            "note": "net_proxy＝公債週三變化＋MBS 週三變化（計算），近似 RMP 讓資產負債表淨增的部分；"
                                    "再投資只是 MBS 換成 Bills，不會讓總量增加。TIPS 通膨調整與溢折價攤銷會造成小誤差。"}
    out["recent"] = [{"date": o["date"], "settle": o.get("settle"), "type": o.get("type"), "accepted_b": r(o.get("accepted_b"), 2),
                      "submitted_b": r(o.get("submitted_b"), 2),
                      "cover": r((o.get("submitted_b") or 0) / o["accepted_b"], 2) if o.get("accepted_b") else None}
                     for o in ops[-12:]][::-1]
    # ☆ 自訂：計畫上調且 SOFR−IORB ≥5bp → 注意（聯準會在回應資金偏緊）；其餘只記方向
    sig = "方向"
    if cur and cur["move"] == "上調" and sofr_iorb_bp is not None and sofr_iorb_bp >= 5:
        sig = "注意"
    out["signal"] = sig
    out["signal_note"] = "○ 計畫額只記方向；☆ 計畫上調且 SOFR−IORB ≥5bp 時▲（聯準會在回應資金偏緊）"
    return out
