# 🏇 HKJC 赛马预测系统

基于多因子评分的香港赛马预测工具，支持赛前预测、赛后复盘、权重自动调优和 ROI 跟踪。

## 功能概览

- **赛前预测** — 自动抓取 HKJC 排位表与赔率，多因子评分输出前四名 + 位置Q配对推荐
- **赛后复盘** — 对比预测与实际赛果，计算独赢/位置Q/单T 的 ROI
- **权重调优** — 基于复盘结果自动调整评分因子权重
- **定时调度** — 赛前自动预缓存排位表、开跑前 5 分钟触发预测、赛后自动复盘
- **CLI 工具** — 单场分析、批量预测、回测验证等命令行入口
- **天喜数据库** — 集成 [tianxi-racing](https://github.com/sleepingarhat/tianxi-racing) 历史赛果、试闸、晨操、兽医数据

## 项目结构

```
├── src/hkjc_agent/        # 核心库
│   ├── analyzer.py        # 预测入口：predict_race()
│   ├── scoring.py         # 多因子评分引擎
│   ├── qp_scorer.py       # 位置Q配对推荐
│   ├── head_to_head.py    # 成对判别因子
│   ├── pace_stats.py      # 步速分析
│   ├── form_analyzer.py   # 近绩分析
│   ├── history_analyzer.py # 骑练组合/场地往绩
│   ├── market.py          # 赔率分析
│   ├── enrichment.py      # 数据补全（天喜）
│   ├── running_style.py   # 跑法分类
│   ├── models.py          # 数据模型
│   ├── review.py          # 赛后复盘
│   ├── scoring_tuner.py   # 权重调优
│   ├── racing_db.py       # SQLite 历史数据库
│   └── scrapers/          # HKJC / ONCC / 天喜 抓取
├── scripts/               # 运维脚本
│   ├── post_race_pipeline.py  # 复盘→调优→ROI 一键流水线
│   ├── tune_weights.py        # 权重调优
│   ├── calc_roi.py            # ROI 计算
│   └── ...
├── cli.py                 # CLI 统一入口
├── pre_race_predict.py    # 赛前预测调度脚本
├── auto_pipeline.py       # 全自动流水线
├── web/                   # Web 看板 (React)
├── data/                  # 数据文件（权重、统计、数据库）
├── docs/                  # 文档
└── tests/                 # 测试
```

## 快速开始

### 环境要求

- Python 3.10+
- Node.js 18+（Web 看板）

### 安装

```bash
git clone <repo-url>
cd 赌马

# Python 依赖（纯标准库，无额外 pip 依赖）
# 如需安装可选依赖：
pip install -r requirements.txt

# Web 看板
npm install
```

### 配置

```bash
cp .env.example .env
# 编辑 .env，填写 API key 等配置
```

### 使用

```bash
# 查看赛日列表
python cli.py meetings

# 查看某日赛事
python cli.py races --date 2026-12-13 --course ST

# 分析单场（第4场）
python cli.py analyze --race 4 --date 2026-12-13 --course ST

# 赛前预测全部场次
python pre_race_predict.py --date 2026-12-13 --course ST

# 赛后复盘
python scripts/post_race_pipeline.py 2026-12-13 ST

# 全自动流水线
python auto_pipeline.py full --date 2026-12-13 --course ST
```

## 评分框架

系统采用多因子加权评分，核心维度包括：

| 维度 | 说明 |
|------|------|
| 近绩 | 最近四场名次、负磅、班次变化 |
| 往绩 | 同程同班同磅历史表现 |
| 骑练 | 骑师/练马师组合、场地专长 |
| 赔率 | 独赢/位置赔率市场信号 |
| 档位 | 闸位优劣（按跑道/途程） |
| 跑法 | 放头/跟前/中置/留后分类 + 步速适配 |
| 步速 | 预计步速下的受益/风险马 |
| 成对 | 骑练内战、交锋记录、赔率比价 |
| 天喜 | 试闸表现、晨操评分、兽医记录 |

权重由 `data/scoring_weights.json` 管理，赛后复盘自动调优。

## 输出格式

每场预测输出：
- **首选 / 次选 / 三选 / 四选** — 综合评分前四名
- **位置Q 推荐** — 基于入位分排序 + 跑法互补加分的配对推荐
- **步速推演** — 预计步速形态及受益/风险马

## 数据源

- [HKJC 官网](https://racing.hkjc.com) — 排位表、赔率、赛果
- [ONCC 马经](https://racing.on.cc) — 晨操、试闸、评语
- [天喜赛马数据库](https://github.com/sleepingarhat/tianxi-racing) — 历史赛果、兽医记录

## 免责声明

本工具仅供数据分析和研究参考，不构成任何投注建议。赛马结果受众多不可控因素影响，过往表现不保证未来结果。