#!/usr/bin/env python3
"""运行安全整改责任、逐工位解释、保单与签账的验收演示，保存事实记录。"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from demo_lib import Recorder  # noqa: E402

STATE = ROOT / "state" / "liability-demo"
BOOK_STATE = ROOT / "state" / "liability-book"
OUT = ROOT / "records" / "liability-demo.md"


def load_state(state_dir: Path) -> dict:
    return json.loads((state_dir / "controller-state.json").read_text(encoding="utf-8"))


def main() -> int:
    rec = Recorder(
        "整改责任演示：精确 Shapley 归属、逐工位责任、保单与受限签账",
        "本记录由 `scripts/liability_demo.py` 实际执行生成。所有数字均为精确分数，"
        "来自可复核的责任单 JSON。",
    )
    shutil.rmtree(STATE, ignore_errors=True)
    shutil.rmtree(BOOK_STATE, ignore_errors=True)

    # 1. 主案：两件都在役；验封工位只取最高。甲 12、乙 6。
    rec.run(["liability", "cases/seal-main.json"], state_dir=STATE,
            note="主案责任单：甲记 12、乙记 6，保单免赔 10，本次发 2")
    rec.run(["explain-station", "cases/seal-main.json", "--station", "seal-check", "--order", "jia>yi"],
            state_dir=STATE, note="指定加入次序 jia→yi：新增 6、18")
    rec.run(["explain-station", "cases/seal-main.json", "--station", "seal-check", "--order", "yi>jia"],
            state_dir=STATE, note="指定加入次序 yi→jia：新增 0、18")

    # 2. 退回旧槽：旧槽只触发甲的 6，不再按双件补助。
    rec.run(["liability", "cases/seal-rollback.json"], state_dir=STATE,
            note="退回旧槽：仅甲 6 分，免赔 10 → 本次发 0")

    # 3. 恢复两件在役，仅把甲免赔改为 12 → 仍不发。
    rec.run(["liability", "cases/seal-deductible-12.json"], state_dir=STATE,
            note="恢复两件、甲免赔 12：责任 12，本次发 0")

    # 4. 未获认可归属：整单退回待补，命令以退出码 4 结束。
    rec.run(["liability", "cases/seal-pending.json"], state_dir=STATE, expect=4,
            note="条款涉及的实装件归属未获认可：整张责任单退回待补")

    # 5. 合成件（两行）+ 新条款：不同工位相加，合成件由两方平分。
    rec.run(["liability", "cases/composite.json"], state_dir=STATE,
            note="两次不同供应行号的合成件 + 新归档条款")

    # 6. 正式签账 + 受限查账。
    rec.run(["book", "cases/booking-composite.json"], state_dir=BOOK_STATE,
            note="把合成件责任单和新条款送入正式签账流程")
    rec.run(["fetch-ledger", "BOOK-COMPOSITE-001", "--supplier", "jia", "--key", "access-key-jia-7f3a"],
            state_dir=BOOK_STATE, note="甲凭自己的查账钥领取获准的账")
    rec.run(["fetch-ledger", "BOOK-COMPOSITE-001", "--supplier", "yi", "--key", "access-key-yi-9c21"],
            state_dir=BOOK_STATE, note="乙凭自己的查账钥领取获准的账")
    rec.run(["fetch-ledger", "BOOK-COMPOSITE-001", "--supplier", "yi", "--key", "access-key-jia-7f3a"],
            state_dir=BOOK_STATE, expect=2,
            note="乙用甲的钥查询：被拒绝，客户只能领取自己获准的账")
    rec.run(["book", "cases/booking-pending.json"], state_dir=BOOK_STATE,
            note="待补批次同样入签账流程，但退回待补、不分配金额")

    # 7. 控制器集成：按原安装单复算、说明上次为何回退、运行槽/备槽区分。
    rec.run(["init", "--force"], state_dir=STATE, note="建立控制器同一起点")
    rec.run(["context", "M1"], state_dir=STATE,
            note="甲机：现役 b 槽第 6 代，旧 a 槽按备槽排除")
    rec.run(["install", "orders/M3-gen6.json"], state_dir=STATE,
            note="丙机安装第六代到 b 试启槽（尚未接班）")
    rec.run(["context", "M3"], state_dir=STATE,
            note="丙机：运行槽仍是 a 第 5 代，b 试启槽被排除")
    rec.run(["boot", "M3", "--result", "fail", "--note", "外设探针失败"],
            state_dir=STATE, note="丙机试启失败，按条件原地回退第五代")
    rec.run(["context", "M3"], state_dir=STATE,
            note="丙机回退后：现役回到 a 第 5 代，失败试启槽按备槽排除并解释回退原因")

    data = load_state(STATE)
    m3 = data["machines"]["M3"]
    rec.check("丙机试启失败后回退到第五代", m3["state"] == "rolled_back_gen5" and m3["active_slot"] == "a")
    rec.check("失败试启槽保留为备槽、不计入在役", m3["slots"]["b"]["status"] == "failed")

    rec.write(OUT)
    print(f"wrote {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
