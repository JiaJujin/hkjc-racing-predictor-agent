# 🏇 HKJC Racing Predictor — 香港赛马 AI 预测系统

基于多因子评分模型 + 大语言模型的香港赛马预测系统。自动抓取多源数据 → 多维因子评分 → LLM 生成可读预测报告 → 赛后复盘自动调优，形成持续迭代的预测闭环。

---

## 🤖 LLM / Prompt Engineering

系统在三个环节集成了大语言模型：

### 1. 预测报告生成（海鸥模式）

`src/hkjc_agent/report_llm.py`

- 将多因子评分结果序列化为结构化 JSON（马匹画像、正/负面标签、赔率、步速推演、值博检测）
- System Prompt 角色化（"马房阿伯"人格：看了四十年马的香港马评人），约束输出风格与格式
- 输出结构：赛事定性 → 每匹马逐只评 → 阿伯心水（前四 + 首选/值博/冷门/不宜高追）→ 投注思路
- 两种模式：`haiou`（生成结构化数据供上游 AI 消费）与 `openai`（直接调 LLM API 出可读报告）
- 生成参数：`temperature=0.7`，`max_tokens=4000`，`response_format=json_object`

### 2. 对话式分析助手

`src/hkjc_agent/chatbot.py`

- 关键词意图识别：排序查询 / 投注建议 / 赔率分析 / 冷门防守 / 风险预警 / 复盘追问
- 上下文压缩：将赛事数据、评分、赔率快照、复盘统计压缩后送入 LLM
- 多级降级：海鸥模式 → OpenAI API → 本地规则引擎
- System Prompt 约束：「基于系统数据回答，不编造排名，资料不足时明确说明」

### 3. AI 辅助赔率提取

`src/hkjc_agent/scrapers/ai_odds.py`

- HKJC 赔率经 JS 渲染，采用 HTML→Text + Playwright 渲染双路提取
- 将渲染结果构造为结构化提取 Prompt（含 race_date / venue / race_no 校验 + output_schema）
- OpenAI Responses API / Chat Completions API 自动降级
- 输出硬约束：`{"win": {horse_no: odds}, "place": {horse_no: odds}, "notes": "..."}`
- 含 5 分钟缓存层 + 页面校验（日期/场地/场次匹配检查）

---

## 📊 多因子评分引擎

核心是一个可解释的多维评分模型（`src/hkjc_agent/scoring.py`，1072 行）：

| 维度 | 数据来源 | 说明 |
|------|----------|------|
| 近绩 | HKJC 排位表 | 最近四场名次、负磅、班次变化、意外标注 |
| 往绩 | racing.db (SQLite) | 同程同班同磅历史统计 |
| 骑练 | racing.db | 骑师/练马师组合胜率、场地专长 |
| 赔率 | HKJC + 天喜 | 独赢/位置赔率市场信号 |
| 档位 | HKJC 排位表 | 闸位优劣（按跑道/途程差异化） |
| 跑法 | 机器学习分类 | 放头/跟前/中置/留后 + 步速适配 |
| 步速 | 实时推算 | 预计步速形态下的受益/风险马判定 |
| 成对 | 骑练内战/交锋 | 成对判别因子（分差 <8 分触发） |
| 天喜 | 天喜数据库 | 试闸表现、晨操评分、兽医记录 |

权重由 `data/scoring_weights.json` 管理，赛后复盘自动调优。

---

## 🔄 评测—迭代—验证闭环

```
赛前预测 ──→ 赛后复盘 ──→ 权重调优 ──→ 回测验证 ──→ 下一赛日
```

- **赛后复盘** (`scripts/post_race_pipeline.py`)：对比预测与实际赛果，逐场打分
- **ROI 追踪**：独赢 / 位置 Q / 单 T 三项独立计算 (`calc_roi.py`, `calc_qp_roi.py`, `calc_trio_roi.py`)
- **权重自动调优** (`scripts/tune_weights.py`)：基于复盘误差调因子权重
- **回测框架** (`backtest_new.py`, `scripts/backtest_v7.py`)：历史数据回归验证
- **消融实验** (`data/walk_forward_results*.json`)：验证剔除赔率/调优/统计数据的影响

---

## 🔗 多源数据整合

```
HKJC 官网 ──┐
ONCC 马经 ──┼──→ 结构化数据层 ──→ 评分引擎 ──→ LLM 报告生成
天喜数据库 ─┘
```

- **HKJC**：排位表（马匹体重、装备变动、晨操评语）、实时赔率、赛果
- **ONCC**：试闸成绩、晨操打分、马评人贴士
- **天喜** ([tianxi-racing](https://github.com/sleepingarhat/tianxi-racing))：2023 年起完整赛果、兽医记录、赛事事件
- 数据经 `src/hkjc_agent/enrichment.py` 补全清洗后进入评分管线

---

## 🚀 生产化部署

- **定时调度**：DSH 定时任务 — 赛前预缓存排位表 / 开跑前 5 分钟触发预测 / 赛后自动复盘
- **Web 看板** (`web/`)：React 前端，展示赛事分析结果
- **CLI** (`cli.py`)：统一命令行入口，支持单场/批量/JSON 输出

---

## 项目结构

```
├── src/hkjc_agent/        # 核心库
│   ├── analyzer.py        # 预测入口: predict_race()
│   ├── scoring.py         # 多因子评分引擎
│   ├── report_llm.py      # LLM 报告生成 (海鸥 + OpenAI)
│   ├── chatbot.py         # LLM 对话助手
│   ├── scrapers/
│   │   ├── ai_odds.py     # AI 辅助赔率提取
│   │   ├── racecard.py    # HKJC 排位表抓取
│   │   ├── odds.py        # 传统赔率抓取
│   │   └── results.py     # 赛果抓取
│   ├── scoring_tuner.py   # 权重自动调优
│   ├── review.py          # 赛后复盘
│   ├── backtest.py        # 回测框架
│   └── racing_db.py       # SQLite 历史数据库
├── scripts/               # 运维脚本
│   ├── post_race_pipeline.py  # 复盘→调优→ROI 流水线
│   ├── tune_weights.py        # 权重调优
│   └── calc_roi.py            # ROI 计算
├── cli.py                 # CLI 统一入口
├── pre_race_predict.py    # 赛前预测调度
├── auto_pipeline.py       # 全自动流水线
├── web/                   # Web 看板 (React)
├── data/                  # 数据文件
├── docs/                  # 技术文档
└── tests/                 # 单元测试
```

## 快速开始

```bash
git clone https://github.com/JiaJujin/hkjc-racing-predictor-agent.git
cd hkjc-racing-predictor-agent
cp .env.example .env  # 配置 OPENAI_API_KEY

# 常用命令
python cli.py races --date 2026-12-13 --course ST       # 查看赛事
python cli.py analyze --race 4 --date 2026-12-13 --course ST  # 单场分析
python pre_race_predict.py --date 2026-12-13 --course ST       # 赛前预测
python scripts/post_race_pipeline.py 2026-12-13 ST             # 赛后复盘
```

## 技术栈

`Python` `LLM (OpenAI/DeepSeek)` `Prompt Engineering` `SQLite` `React` `Playwright`

## 免责声明

本工具仅供数据分析和研究参考，不构成任何投注建议。赛马结果受众多不可控因素影响，过往表现不保证未来结果。