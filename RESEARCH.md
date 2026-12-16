# 研究计划 · 课题 6.2 面向空间巡天候选体筛选与后随观测规划的天文科学智能体

立项日期：2026-12-15。本文只分已验证和未验证两类，不把计划写成结论。

## 要回答的问题

- RQ1：候选体筛选的查准/查全在有限机时下如何权衡？
- RQ2：后随观测规划策略的收益如何量化？
- RQ3：数据不均衡和罕见类误筛的主要来源是什么？

## 已经验证的

- 官网课题信息：课题名、方向、Mentor 和摘要来自赛事主页 https://modelscope.cn/active/AIHT2027（2026-12-14 读取）。
- 本地管线：标准库环境探针和单元测试在本仓可跑，探针只报告缺件。
  本机具体缺哪些包、命令、数据和算力，以 `python3 src/env_probe.py --output results/env_probe.json` 的输出为准。

## 未验证的（不能引用为结论）

- 核心方法在本课题的真实数据、真实硬件和真实负载上是否成立：未知。
- 任何性能、准确率、收益数字：本仓目前没有实测数字，对外引用时不得编造。

第一步（先做什么）：

- 先定候选体标注口径和机时预算模型
- 基线筛选策略离线评测
- 规划策略与筛选策略分开验收

## 数据需求

| 数据 | 用途 | 状态 |
| --- | --- | --- |
| 本地探针与配置 | 量清缺件，排开工顺序 | 已有（`src/env_probe.py`、`topic_config.json`） |
| 上游代码或公开数据 | 复现基线、做最小对照 | 待选型并固定版本，未确认前不写死名字之外的参数 |
| 赛事真实数据或算力环境 | 本课题要求的正式评测 | 待向 Mentor 确认获取方式 |

`topic_config.json` 里的 `required_paths` 是开工前要就位的本地路径，探针会逐项报缺。

## 算力需求

- 巡天数据与望远镜机时约束待向 Mentor 确认

原则：没有确认的算力不写死型号和额度；本机资源只够标准库探针和小规模冒烟时，文档会明说，不外推正式结论。

## 里程碑与截止（官网：报名截止 2027-01-10，最终提交 2027 年 3 月上旬）

1. 2026-12：立项仓 + 环境探针 + 研究计划（本仓当前状态）。
2. 2027-01：确认真实数据、算力和硬件获取途径；拿到后先复现基线并存原始数字。
3. 2027-02：完成核心原型最小闭环，同口径对照并记录失败案例。
4. 2027-03 上旬：交付可运行、可复现的开源件（代码、文档、测试、复现脚本、结果），同步发魔搭社区与 GitHub，课题交付形态以官网该题详情为准。

## 放弃条件（预先写死，避免沉没成本）

- 若真实数据或算力在报名窗口内拿不到：结论只能停在本地冒烟级别，明确标注不可外推，不冒充完成课题。
- 若最小闭环的对照数字不成立：保留证伪记录并转次优方案，不换评测口径凑正结论。
- 若某项前置依赖（上游、硬件、授权）确认不可得：及时与 Mentor 沟通降级范围并写进仓库，不静默拖延。

## 风险

- 课题真实数据、算力或硬件可能只在赛事环境内可得，本地节奏会被报名审核和资源排队卡住。
- 上游版本变化会导致基线漂移，开工后必须固定 commit 和环境并存原始输出。
- 本机同时跑多项重任务时墙钟会明显变长，跑数时选空闲时段并记录机器状态。

## 深入研究结论（2026-12-16 回写）

- 分档：A-部分（离线基线）/ 金标准待确认。
- 最小切口：公开可用 ZTF 告警（IRSA/Fink/ALeRCE/Lasair）与 Rubin brokers 生态；离线子集上星表交叉+亮度/运动特征筛选基线，与机时预算排序规划仿真分开验收（按时间切分、星表版本固定）。
- 判据硬门：筛选不赢星表交叉+简单阈值证伪复杂筛选声称；规划不赢贪心/随机排序基线证伪规划收益；无可信标注停冒烟级不外推。
- 当前阻塞/下一步：系外行星与休眠黑洞候选分属两条数据链，ZTF 暂现流不能等同；候选定义、标注来源与机时参数无公开口径，待 Mentor 确认。
- 依据：本地五簇深挖档案 `aiht2027-research/dossiers/science-cluster.md §2.2`（外部数字仅引用其中已核验标注者，未核实项不得引用）。本节是研究设计回写，不代表核心原型已完成。

## 本轮实测（2026-12-16 全做批次二）

- 取数尝试（限时）：web_search 核验后 curl 实测——ZTF 公开存档索引可达、单夜 tar.gz 约 12.5GB（`Content-Length` 实测），流式可列首批 `.avro` 文件名，但 Avro 解码不在「标准库+numpy」约束内且无金标准标签；ALeRCE `ztf/v1/objects` 接口两次超时空响应；Fink 数据传输需认证客户端、Lasair 需 token，按派单跳过。
- **降级合成**：`DATA_NATURE=SYNTHETIC` 告警流生成器（star/variable/transient/moving 混合 0.62/0.23/0.07/0.08，特征分布与星表版本 `SYNTHETIC-CATALOG-v1-20261216` 在 `src/screening.py` 显式声明），全程标注合成、不得冒充真实候选。
- 管线：星表交叉硬过滤（版本不符抛错）+ 阈值基线；声称组=星表过滤+手写逻辑回归（无 sklearn）。时间切分（cut_night=14）：train 2487 条、test 393 条、跨界天体剔除 186、两集天体零重叠（断言）。
- 筛选（天体级，test）：基线 P=0.45/R=0.90/F1=0.600；声称组 P=1.0/R=0.40/F1=0.571 → **`screening_claim_established=false`「筛选声称未成立」**（逻辑回归在该合成分布上以精度换召回，F1 未赢基线）。分层：基线对 variable 误筛率 0.333、对 transient 召回 0.90；声称组 transient 召回 0.40、其余三类误筛 0。
- 规划（与筛选分开验收，night>=18 入选池、预算 240 分钟/夜）：贪心按概率序单位机时有效 0.786 vs 随机 20 次均值 0.961（用时 229/240 分）→ **`planning_claim_established=false`「规划收益声称未成立」**（高概率暂现源偏暗、曝光长，按概率贪心不等于按效率）。两组证伪字段均如实输出，未凑正结论。
- 验收：`python3 -m unittest discover -s tests -v` 12 tests OK（新增时间切分无跨集/星表版本固定/预算不超/证伪构造例）；`python3 scripts/run_demo.py` 落盘 `results/demo.json`（含取数尝试记录、切分、双验收与证伪字段）。未做 git commit/push。
- 未验证：真实分布、金标准标注、真实机时参数均待 Mentor；合成数字不得外推为科学结论。

## 真实 ZTF 样本接入（2026-12-16 目标轮次 4）

- 取数结论（实测）：公开索引 https://ztf.uw.edu/alerts/public/ 只有整夜 tar.gz（3127 条目，无单个 .avro 直链/子目录）；单文件经流式抽取 tar 头部成员取得（该夜包 Content-Length=6947114781，成员每条约 63~75KB，无需下整包）。完整解出 12 条，交付统计用按成员顺序前 3 条（未按结果挑选），来源 URL 与 sha256 见 `results/ztf_real_demo.json`，样本文件在 `tests/fixtures/`。
- 解码：隔离 venv（/tmp/opencode/avro-venv）apache-avro 1.12.2 成功解码，每文件 1 条记录。实测顶层字段 objectId/candid/candidate/prv_candidates/cutout*；candidate 含 jd/magpsf/rb/drb/distnr/magnr/classtar/ssdistnr/ssmagnr/ndethist/isdiffpos 等（任务书的 sssistnr 实测不存在，为 ssdistnr，-999=无小行星近邻哨兵）。映射表、缺失置 None、星表代理口径与原因码见 `src/ztf_ingest.py` 模块 docstring。
- 星表口径：仓内 SYNTHETIC-CATALOG 与真实坐标不可比，真实星表交叉不可得，明示降级为告警内嵌 distnr/magnr 近邻代理（CATALOG_PROXY_FROM_ALERT），不冒充合成星表交叉。
- 裁决实证（无金标准标签，只做管线实证，不报 Precision/Recall）：3 条样本全部 REJECT_CATALOG_PROXY（distnr 0.66/1.19/0.76 arcsec，classtar≈0.99，均为近邻恒星样；公开流头部样本以近邻恒星污染为主）。color=None（单历元无颜色）、motion=None（prv 历史 ra/dec 实测为 null，如实置 MOTION_UNAVAILABLE，运动维由 ssdistnr 规则承担）。阈值与合成基线同数值者经源码对齐自检（scripts/run_ztf_demo.py），rb_min=0.5 为常规过滤口径非本仓调优。
- 验收：`/tmp/opencode/avro-venv/bin/python scripts/run_ztf_demo.py` 落盘 `results/ztf_real_demo.json`；系统解释器 `python3 -m unittest discover -s tests -v` 共 23 tests OK（既有 12 不回归，新增映射/裁决 10 条纯标准库通过，真样本解码类因系统解释器缺 avro 包 skip 并注明安装命令；venv 下该类真跑通过）。未做 git commit/push。
- 下一步：Fink broker API 需认证客户端、Lasair 需 token；真实星表交叉需落盘真实 Gaia/PS1 星表（当前以告警内嵌代理代行）；扩样与后随规划在真实样本上的验证待 Mentor 标注口径，仍不外推精度。
- CI 补强：`.github/workflows/tests.yml` 增加 `avro` 依赖安装，真实 avro 样本解码测试在 CI 中不再 skip（本地系统解释器缺 avro 时该测试仍 skip，安装命令见测试注释）。
