# 整改责任演示：精确 Shapley 归属、逐工位责任、保单与受限签账

本记录由 `scripts/liability_demo.py` 实际执行生成。所有数字均为精确分数，来自可复核的责任单 JSON。

## 自动核对点

- ✅ 丙机试启失败后回退到第五代
- ✅ 失败试启槽保留为备槽、不计入在役

## 实际命令与输出

### 主案责任单：甲记 12、乙记 6，保单免赔 10，本次发 2

`$ python3 -m museum_update --state-dir <state> liability cases/seal-main.json`

```text
# 验封工位整改责任单（甲乙两件在役）
责任单: CASE-SEAL-MAIN
状态: **ok**

在役摘要（实际接班时装在运行槽内的内容）:
  - sha256:02dc5b4fc9f67efebffa82233f5bfc5bb0f6c5218ce5156dea2e7dde2eb3c360
  - sha256:2acc8643693e1e6ccec5bfc66f019800372aded7104c4f9c111aef8b2640a663
  - sha256:e7a5e995f8e3f11bea90ca7f2301b6568d6d6d244b3bba97a4ade329124bad9c
已排除（尚未接班的试启/备槽，不计入）:
  - D1/b standby: sha256:80506bff07ce7feb222dcf46f70f123defb0c58517a6e41da09b794bcaeef3d3

本单实装供货人: jia, yi
逐工位整组触发工分:
  - seal-check: 18
  合计: 18

逐工位责任（精确分数）:
  工位                jia       yi        
  seal-check        12        6         
  合计                12        6         

共保保单（一工分对应一枚演练筹码）:
  - 受保公司: jia；受保工位: seal-check
  - seal-check 记在受保公司的责任: 12
  - 受保工位责任合计: 12
  - 免赔工分: 10
  - 先前已付: 0
  - 本次应发（最低为零）: 2
```

### 指定加入次序 jia→yi：新增 6、18

`$ python3 -m museum_update --state-dir <state> explain-station cases/seal-main.json --station seal-check --order jia>yi`

```text
# 工位解释: seal-check
指定加入次序: jia → yi

第 1 步，列入 jia（小组 jia）：工位 6 分，新增 6
  - 加入 jia 后组 ['sha256:2acc8643693e1e6ccec5bfc66f019800372aded7104c4f9c111aef8b2640a663'] 全齐，工位由 0 升到 6（新增 6）
第 2 步，列入 yi（小组 jia, yi）：工位 18 分，新增 12
  - 加入 yi 后组 ['sha256:2acc8643693e1e6ccec5bfc66f019800372aded7104c4f9c111aef8b2640a663', 'sha256:02dc5b4fc9f67efebffa82233f5bfc5bb0f6c5218ce5156dea2e7dde2eb3c360'] 全齐，工位由 6 升到 18（新增 12）
```

### 指定加入次序 yi→jia：新增 0、18

`$ python3 -m museum_update --state-dir <state> explain-station cases/seal-main.json --station seal-check --order yi>jia`

```text
# 工位解释: seal-check
指定加入次序: yi → jia

第 1 步，列入 yi（小组 yi）：工位 0 分，新增 0
  - 加入 yi 后工位仍为 0：没有任何触发组因这一步全齐
第 2 步，列入 jia（小组 yi, jia）：工位 18 分，新增 18
  - 加入 jia 后组 ['sha256:2acc8643693e1e6ccec5bfc66f019800372aded7104c4f9c111aef8b2640a663', 'sha256:02dc5b4fc9f67efebffa82233f5bfc5bb0f6c5218ce5156dea2e7dde2eb3c360'] 全齐，工位由 0 升到 18（新增 18）
```

### 退回旧槽：仅甲 6 分，免赔 10 → 本次发 0

`$ python3 -m museum_update --state-dir <state> liability cases/seal-rollback.json`

```text
# 终端已退回旧槽：只剩甲的验封件
责任单: CASE-SEAL-ROLLBACK
状态: **ok**

在役摘要（实际接班时装在运行槽内的内容）:
  - sha256:2acc8643693e1e6ccec5bfc66f019800372aded7104c4f9c111aef8b2640a663
已排除（尚未接班的试启/备槽，不计入）:
  - D1/b trial: sha256:02dc5b4fc9f67efebffa82233f5bfc5bb0f6c5218ce5156dea2e7dde2eb3c360

本单实装供货人: jia
逐工位整组触发工分:
  - seal-check: 6
  合计: 6

逐工位责任（精确分数）:
  工位                jia       
  seal-check        6         
  合计                6         

共保保单（一工分对应一枚演练筹码）:
  - 受保公司: jia；受保工位: seal-check
  - seal-check 记在受保公司的责任: 6
  - 受保工位责任合计: 6
  - 免赔工分: 10
  - 先前已付: 0
  - 本次应发（最低为零）: 0
```

### 恢复两件、甲免赔 12：责任 12，本次发 0

`$ python3 -m museum_update --state-dir <state> liability cases/seal-deductible-12.json`

```text
# 恢复两件在役，仅将甲的免赔调为 12
责任单: CASE-SEAL-DEDUCTIBLE-12
状态: **ok**

在役摘要（实际接班时装在运行槽内的内容）:
  - sha256:02dc5b4fc9f67efebffa82233f5bfc5bb0f6c5218ce5156dea2e7dde2eb3c360
  - sha256:2acc8643693e1e6ccec5bfc66f019800372aded7104c4f9c111aef8b2640a663
  - sha256:e7a5e995f8e3f11bea90ca7f2301b6568d6d6d244b3bba97a4ade329124bad9c
已排除（尚未接班的试启/备槽，不计入）:
  - D1/b standby: sha256:80506bff07ce7feb222dcf46f70f123defb0c58517a6e41da09b794bcaeef3d3

本单实装供货人: jia, yi
逐工位整组触发工分:
  - seal-check: 18
  合计: 18

逐工位责任（精确分数）:
  工位                jia       yi        
  seal-check        12        6         
  合计                12        6         

共保保单（一工分对应一枚演练筹码）:
  - 受保公司: jia；受保工位: seal-check
  - seal-check 记在受保公司的责任: 12
  - 受保工位责任合计: 12
  - 免赔工分: 12
  - 先前已付: 0
  - 本次应发（最低为零）: 0
```

### 条款涉及的实装件归属未获认可：整张责任单退回待补

`$ python3 -m museum_update --state-dir <state> liability cases/seal-pending.json`

```text
# 有实装件未获认归属：整单退回待补
责任单: CASE-SEAL-PENDING
状态: **pending**

在役摘要（实际接班时装在运行槽内的内容）:
  - sha256:02dc5b4fc9f67efebffa82233f5bfc5bb0f6c5218ce5156dea2e7dde2eb3c360
  - sha256:2acc8643693e1e6ccec5bfc66f019800372aded7104c4f9c111aef8b2640a663
  - sha256:7a8800bb0fdf24fb2e2d7cd0b7276b7a21f683ef1ae621d2a69e74d4421f80cb

条款涉及的实装件没有获认可的归属：整张责任单退回待补
待补归属的实装摘要:
  - sha256:7a8800bb0fdf24fb2e2d7cd0b7276b7a21f683ef1ae621d2a69e74d4421f80cb
```

### 两次不同供应行号的合成件 + 新归档条款

`$ python3 -m museum_update --state-dir <state> liability cases/composite.json`

```text
# 两次不同供应行号的合成件 + 新归档条款
责任单: CASE-COMPOSITE
状态: **ok**

在役摘要（实际接班时装在运行槽内的内容）:
  - sha256:02dc5b4fc9f67efebffa82233f5bfc5bb0f6c5218ce5156dea2e7dde2eb3c360
  - sha256:2acc8643693e1e6ccec5bfc66f019800372aded7104c4f9c111aef8b2640a663
  - sha256:51837c8c3a048a97c60877e9c585c9be4f4237b29b7256775432cef2f6d2b8b2

本单实装供货人: jia, yi
逐工位整组触发工分:
  - seal-check: 18
  - archive-stack: 9
  合计: 27

逐工位责任（精确分数）:
  工位                jia       yi        
  seal-check        12        6         
  archive-stack     9/2       9/2       
  合计                33/2      21/2      

共保保单（一工分对应一枚演练筹码）:
  - 受保公司: jia；受保工位: seal-check, archive-stack
  - seal-check 记在受保公司的责任: 12
  - archive-stack 记在受保公司的责任: 9/2
  - 受保工位责任合计: 33/2
  - 免赔工分: 0
  - 先前已付: 0
  - 本次应发（最低为零）: 33/2
```

### 把合成件责任单和新条款送入正式签账流程

`$ python3 -m museum_update --state-dir <state> book cases/booking-composite.json`

```text
✅ 签账批次 BOOK-COMPOSITE-001 已入正式账（状态=ok）。
   - jia: 总责任 33/2
   - yi: 总责任 21/2
   保单本次应发: 33/2
```

### 甲凭自己的查账钥领取获准的账

`$ python3 -m museum_update --state-dir <state> fetch-ledger BOOK-COMPOSITE-001 --supplier jia --key access-key-jia-7f3a`

```text
# jia 的获准责任账（BOOK-COMPOSITE-001）
总责任: 33/2
  - archive-stack: 9/2
  - seal-check: 12
```

### 乙凭自己的查账钥领取获准的账

`$ python3 -m museum_update --state-dir <state> fetch-ledger BOOK-COMPOSITE-001 --supplier yi --key access-key-yi-9c21`

```text
# yi 的获准责任账（BOOK-COMPOSITE-001）
总责任: 21/2
  - archive-stack: 9/2
  - seal-check: 6
```

### 乙用甲的钥查询：被拒绝，客户只能领取自己获准的账

`$ python3 -m museum_update --state-dir <state> fetch-ledger BOOK-COMPOSITE-001 --supplier yi --key access-key-jia-7f3a`

```text
错误: 查账钥不匹配：yi 只能领取自己获准的账
```

### 待补批次同样入签账流程，但退回待补、不分配金额

`$ python3 -m museum_update --state-dir <state> book cases/booking-pending.json`

```text
↩️ 签账批次 BOOK-PENDING-001 退回待补：条款涉及的实装件没有获认可的归属：整张责任单退回待补
   - 待补归属: sha256:7a8800bb0fdf24fb2e2d7cd0b7276b7a21f683ef1ae621d2a69e74d4421f80cb
```

### 建立控制器同一起点

`$ python3 -m museum_update --state-dir <state> init --force`

```text
馆内终端本地更新控制器
逻辑班点: 第 0 班 / 统一停用点: 第 3 班 / 剩余班数: 3

机器号  名称  当前状态  现役槽/代次  试启槽  最低代次  桥  最近实际开机
------  ----  --------  -----------  ------  --------  --  ------------
M1  甲机  第六代已接班但未烧桥；后续失败仍可回退第五代  b:6代  -  5  未烧  6代/pass@班0
M2  乙机  第五代运行中（未烧桥，可回退）  a:5代  -  5  未烧  无记录
M3  丙机  第五代运行中（未烧桥，可回退）  a:5代  -  5  未烧  无记录

持久状态: /workspace/state/liability-demo/controller-state.json
```

### 甲机：现役 b 槽第 6 代，旧 a 槽按备槽排除

`$ python3 -m museum_update --state-dir <state> context M1`

```text
# 机器上下文: M1
- 当前状态: gen6_active_uncommitted
- 现役槽: b 第 6 代（原安装单 ORD-G6-001）
- 上次开机: {'generation': 6, 'receipt_id': 'R-M1-0001', 'result': 'pass', 'shift': 0, 'slot': 'b'}
- 是否回退/停用: 否
- 回退解释: 没有失败记录；现役为 b 槽第 6 代。
- 按原安装单仍可对该机重做试启：使用控制器 boot 入口并显式指定槽位。
- 在役摘要（仅运行槽）:
    - sha256:3cd4bbcf18c7155619a2eebd55db1f6692934ab1f338c01566dca803f982b329
    - sha256:76818d6b838e73fdc82b3f1a4dc1f5350ff347180ff32477e4210ed6b7853380
    - sha256:80fe309275dffc67802278351a91e215fde72a3fe153e5294513f29f2f268c75
    - sha256:c180f41fd896e3a72aa0c818be54d91eb65e7cd69be2e8e8b876e196f2370c7f
    - sha256:f0dba7aed75e0bb6f2829239dd2e8bd48668095cbd017d4b0eff039377899202
- 已排除的试启/备槽:
    - M1/a standby 第5代 status=good: sha256:b2df0eda3d88ce32ec031e32e9b8ffafad6bb35c87fdfeb32da73fbd88d0f066,sha256:a8d9c4565bb1bfb1a202341ae56456919650638a52e72c28a9e30dfad34213c2,sha256:cd06575c7e7d4ed3fb012613d4715eb92dcc49d2b50b553aef3bbf6cc5b18516,sha256:ababe457da815e86a6a203001199b4e94a6c038886fb2295f2bbb4beaee18a44
```

### 丙机安装第六代到 b 试启槽（尚未接班）

`$ python3 -m museum_update --state-dir <state> install orders/M3-gen6.json`

```text
✅ 安装单 TICKET-M3-G6-001 已完成写槽和切换，当前阶段=awaiting_boot
馆内终端本地更新控制器
逻辑班点: 第 0 班 / 统一停用点: 第 3 班 / 剩余班数: 3

机器号  名称  当前状态  现役槽/代次  试启槽  最低代次  桥  最近实际开机
------  ----  --------  -----------  ------  --------  --  ------------
M1  甲机  第六代已接班但未烧桥；后续失败仍可回退第五代  b:6代  -  5  未烧  6代/pass@班0
M2  乙机  第五代运行中（未烧桥，可回退）  a:5代  -  5  未烧  无记录
M3  丙机  第六代已切为试启槽，等待开机自检  a:5代  b  5  未烧  无记录
```

### 丙机：运行槽仍是 a 第 5 代，b 试启槽被排除

`$ python3 -m museum_update --state-dir <state> context M3`

```text
# 机器上下文: M3
- 当前状态: trial_awaiting_boot
- 现役槽: a 第 5 代（原安装单 FACTORY-GEN5）
- 上次开机: None
- 是否回退/停用: 否
- 回退解释: 没有失败记录；现役为 a 槽第 5 代。
- 按原安装单仍可对该机重做试启：使用控制器 boot 入口并显式指定槽位。
- 在役摘要（仅运行槽）:
    - sha256:a8d9c4565bb1bfb1a202341ae56456919650638a52e72c28a9e30dfad34213c2
    - sha256:ababe457da815e86a6a203001199b4e94a6c038886fb2295f2bbb4beaee18a44
    - sha256:b2df0eda3d88ce32ec031e32e9b8ffafad6bb35c87fdfeb32da73fbd88d0f066
    - sha256:cd06575c7e7d4ed3fb012613d4715eb92dcc49d2b50b553aef3bbf6cc5b18516
- 已排除的试启/备槽:
    - M3/b trial 第6代 status=written: sha256:f0dba7aed75e0bb6f2829239dd2e8bd48668095cbd017d4b0eff039377899202,sha256:c180f41fd896e3a72aa0c818be54d91eb65e7cd69be2e8e8b876e196f2370c7f,sha256:3cd4bbcf18c7155619a2eebd55db1f6692934ab1f338c01566dca803f982b329,sha256:80fe309275dffc67802278351a91e215fde72a3fe153e5294513f29f2f268c75,sha256:76818d6b838e73fdc82b3f1a4dc1f5350ff347180ff32477e4210ed6b7853380
```

### 丙机试启失败，按条件原地回退第五代

`$ python3 -m museum_update --state-dir <state> boot M3 --result fail --note 外设探针失败`

```text
↩️ 试启失败后已按持久回退条件恢复到旧槽，恢复自检通过。
# M3（丙机 / BING-0003）

- 当前状态: **第六代自检失败，已原地恢复到第五代** (`rolled_back_gen5`)
- 解释: M3 最终实际运行第 5 代（失败后已恢复）；尚未烧桥。
- 班点: 第 0 班；距第 3 班停用点还有 3 个计数单位
- 启动槽: active=a, trial=-, rollback=a
  - a: 第5代, status=good, last_result=pass, set=sha256:c7a665b226ace8ac3…
  - b: 第6代, status=failed, last_result=fail, set=sha256:c168f6d09fc1ba243…
- 最低可启动代次: 5（单调上升）；回旧版桥: 仍在
- 第 5 代在当前班点是否还能启动: 是
- 连续合格自检: 0
- 有据可查的回退条件:
  - 仅当 a 槽第五代摘要完好、自检为 good、最低代次 <=5，且未到第 3 班停用点时，才允许原地回退。
- 已经见到的失败:
  - 班0 b槽/第6代 回执 R-M3-0002: 外设探针失败

## 历次试启动/恢复回执
- R-M3-0002 班0 b槽 第6代 boot_self_check=fail (sig 49fcda126e8f…)；外设探针失败
- R-M3-0003 班0 a槽 第5代 recovery_self_check=pass (sig 4b1f9db79193…)；控制器切回旧槽后的恢复自检

## 班次时间线
- 班0 #3 [install_verified] 安装单 TICKET-M3-G6-001 的字节、代次、组件清单和批准摘要核对通过。
- 班0 #4 [slot_written] 第 6 代已写入 b 槽并逐文件复核；写文件不等于接班。
- 班0 #5 [slot_switched] 启动选择器已设为 b 槽一次性试启；尚需开机自检回执。
- 班0 #6 [boot_fail] 第 6 代在 b 槽自检失败；材料合格不等于可以登记接班。
- 班0 #7 [rollback_recovery] 满足有据可查的回退条件：已切回 a 槽第 5 代，恢复自检通过，服务保留。
```

### 丙机回退后：现役回到 a 第 5 代，失败试启槽按备槽排除并解释回退原因

`$ python3 -m museum_update --state-dir <state> context M3`

```text
# 机器上下文: M3
- 当前状态: rolled_back_gen5
- 现役槽: a 第 5 代（原安装单 FACTORY-GEN5）
- 上次开机: {'generation': 5, 'receipt_id': 'R-M3-0003', 'recovered_from_receipt': 'R-M3-0002', 'result': 'pass', 'shift': 0, 'slot': 'a'}
- 是否回退/停用: 是
- 回退解释: 第6代在b槽试启自检失败（外设探针失败）；现役回到 a 槽第 5 代，失败的试启槽按备槽排除，不计入在役责任。
- 按原安装单仍可对该机重做试启：使用控制器 boot 入口并显式指定槽位。
- 在役摘要（仅运行槽）:
    - sha256:a8d9c4565bb1bfb1a202341ae56456919650638a52e72c28a9e30dfad34213c2
    - sha256:ababe457da815e86a6a203001199b4e94a6c038886fb2295f2bbb4beaee18a44
    - sha256:b2df0eda3d88ce32ec031e32e9b8ffafad6bb35c87fdfeb32da73fbd88d0f066
    - sha256:cd06575c7e7d4ed3fb012613d4715eb92dcc49d2b50b553aef3bbf6cc5b18516
- 已排除的试启/备槽:
    - M3/b standby 第6代 status=failed: sha256:f0dba7aed75e0bb6f2829239dd2e8bd48668095cbd017d4b0eff039377899202,sha256:c180f41fd896e3a72aa0c818be54d91eb65e7cd69be2e8e8b876e196f2370c7f,sha256:3cd4bbcf18c7155619a2eebd55db1f6692934ab1f338c01566dca803f982b329,sha256:80fe309275dffc67802278351a91e215fde72a3fe153e5294513f29f2f268c75,sha256:76818d6b838e73fdc82b3f1a4dc1f5350ff347180ff32477e4210ed6b7853380
```
