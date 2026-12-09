"""從各期週報解讀檔（docs/data/commentary/*.json）的 mmf 欄位匯出 MMF 資料。

輸出（供 liquidity-dashboard 等外部頁面讀取，固定網址）：
  docs/data/mmf/latest.json   最新一週
  docs/data/mmf/history.json  依週別排序的全部歷史

週別取自 mmf.source 中的「截至 YYYY/M/D」或「截至 M/D」（年份取自檔名）。
同一週別出現在多個檔案時，以檔名較新的為準。只收錄含「總計」列的資料。
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMMENTARY = ROOT / "docs" / "data" / "commentary"
OUT = ROOT / "docs" / "data" / "mmf"

KEYS = {
    "政府型 合計": "gov_total", "政府型 散戶": "gov_retail", "政府型 機構": "gov_inst",
    "優先型 合計": "prime_total", "優先型 散戶": "prime_retail", "優先型 機構": "prime_inst",
    "免稅型 合計": "taxexempt_total", "免稅型 散戶": "taxexempt_retail", "免稅型 機構": "taxexempt_inst",
    "總計": "total", "散戶 合計": "retail", "機構 合計": "inst",
}

RE_FULL = re.compile(r"截至\s*(\d{4})[/-](\d{1,2})[/-](\d{1,2})")
RE_SHORT = re.compile(r"截至\s*(\d{1,2})/(\d{1,2})")


def week_ending(source: str, file_year: int) -> str | None:
    m = RE_FULL.search(source)
    if m:
        y, mo, d = map(int, m.groups())
        return f"{y:04d}-{mo:02d}-{d:02d}"
    m = RE_SHORT.search(source)
    if m:
        mo, d = map(int, m.groups())
        return f"{file_year:04d}-{mo:02d}-{d:02d}"
    return None


def build() -> list[dict]:
    by_week: dict[str, dict] = {}
    for f in sorted(COMMENTARY.glob("*.json")):
        try:
            mmf = json.loads(f.read_text(encoding="utf-8")).get("mmf")
        except (json.JSONDecodeError, OSError):
            continue
        if not isinstance(mmf, dict):
            continue
        rows = mmf.get("rows") or []
        values = {}
        for r in rows:
            key = KEYS.get(str(r.get("type", "")).strip())
            if key and isinstance(r.get("assets"), (int, float)):
                values[key] = {"assets": r["assets"], "chg": r.get("chg")}
        if "total" not in values:
            continue
        source = str(mmf.get("source", ""))
        week = week_ending(source, int(f.name[:4]))
        if not week:
            continue
        by_week[week] = {  # 檔名排序較新者覆蓋
            "week_ending": week,
            "source": source,
            "commentary_file": f.name,
            **values,
        }
    return [by_week[w] for w in sorted(by_week)]


def main() -> None:
    hist = build()
    OUT.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    (OUT / "history.json").write_text(
        json.dumps({"generated_at": now, "unit": "B", "weeks": hist}, ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8")
    latest = {"generated_at": now, "unit": "B", **(hist[-1] if hist else {})}
    (OUT / "latest.json").write_text(json.dumps(latest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"exported {len(hist)} weeks; latest={latest.get('week_ending')}")


if __name__ == "__main__":
    main()
