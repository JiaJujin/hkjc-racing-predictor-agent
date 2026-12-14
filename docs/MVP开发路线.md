# MVP 开发路线

## 1. MVP 目标

第一版先做“半自动分析工具”，不急着全自动抓取所有网站数据。

MVP 的目标是：

1. 用户输入或粘贴一场赛事资料。
2. 系统整理为结构化数据。
3. 系统按五层框架生成分析。
4. 系统输出正路、值博、冷门、防热门和投注思路。
5. 系统明确提示哪些资料缺失。

这版先验证分析逻辑是否好用，再做自动抓取。

## 2. 推荐技术路线

优先建议：

- 后端：Python
- 数据格式：JSON / CSV
- 第一版界面：命令行或简单网页
- 后续网页：FastAPI + React 或 Streamlit

如果想最快看到效果，建议先用 Streamlit：

- 输入表格方便
- 展示报告方便
- 开发速度快
- 适合赛前临场快速分析

如果想后续做正式系统，建议：

- FastAPI 做数据和分析 API
- React 做前端
- SQLite / PostgreSQL 存赛事数据和赔率快照

## 3. 第一版目录结构

```text
赌马/
  docs/
    智能体逻辑规格.md
    MVP开发路线.md
  data/
    sample/
      race_sample.json
  src/
    hkjc_agent/
      __init__.py
      models.py
      scoring.py
      pace.py
      market.py
      report.py
      analyzer.py
  tests/
    test_scoring.py
    test_report.py
  app.py
```

## 4. 核心数据模型

### 4.1 Race

```python
class Race:
    race_date: str
    race_no: int
    venue: str
    surface: str
    rail_position: str
    distance: int
    class_level: str
    going: str
    race_name: str | None
    entries: list[HorseEntry]
```

### 4.2 HorseEntry

```python
class HorseEntry:
    horse_no: int
    horse_name: str
    draw: int | None
    rating: int | None
    weight: int | None
    jockey: str | None
    trainer: str | None
    recent_runs: list[str]
    course_distance_record: str | None
    distance_record: str | None
    surface_record: str | None
    body_weight: int | None
    body_weight_change: int | None
    class_change: str | None
    distance_change: str | None
    equipment_change: str | None
    barrier_trials: str | None
    trackwork: str | None
    vet_record: str | None
    last_race_incidents: list[str]
    running_style: str | None
    win_odds: float | None
    place_odds: float | None
```

### 4.3 HorseAnalysis

```python
class HorseAnalysis:
    horse_no: int
    horse_name: str
    win_score: float
    place_score: float
    value_score: float
    risk_score: float
    positive_tags: list[str]
    risk_tags: list[str]
    short_reason: str
```

## 5. 分析流程

```text
load_race_data
  -> validate_missing_fields
  -> analyze_race_context
  -> analyze_each_horse
  -> infer_pace
  -> apply_jockey_trainer_adjustment
  -> apply_market_value
  -> rank_horses
  -> generate_report
```

## 6. MVP 评分规则

第一版用规则评分，不直接上机器学习。

原因：

- 香港赛马判断需要可解释性
- 用户要知道为什么选这匹
- 初期数据量不足，不适合黑盒模型

### 6.1 加分规则

- 有同场同程好成绩：+8 到 +12
- 回到合适路程：+6 到 +10
- 降班且近绩不差：+6 到 +10
- 上仗受阻可原谅：+4 到 +8
- 档位配合跑法：+4 到 +8
- 负磅有利：+3 到 +6
- 试闸或晨操支持：+3 到 +6
- 骑师留骑或换强配：+2 到 +5
- 马房近期手风顺：+2 到 +4
- 赔率合理且未过热：+4 到 +8

### 6.2 扣分规则

- 路程明显不合：-8 到 -15
- 场地转换无根据：-6 到 -12
- 升班压力大：-5 到 -10
- 外档且跑法容易被迫走外叠：-4 到 -8
- 负磅偏重：-3 到 -6
- 上仗无借口大败：-5 到 -10
- 赔率过热：-4 到 -8
- 只靠名气骑师支撑：-3 到 -6

## 7. 报告生成逻辑

报告必须分为六段：

1. 赛事底
2. 初筛马匹
3. 形势判断
4. 骑师马房加减分
5. 最终排序
6. 投注思路

系统要额外输出：

- 资料缺失项
- 风险提示
- 每匹重点马的入选理由

## 8. 测试样例要求

第一版至少准备一个 `race_sample.json`，包括：

- 8 至 14 匹马
- 至少 3 匹有完整近绩
- 至少 2 匹有上仗事件
- 至少 1 匹降班马
- 至少 1 匹热门但有隐患
- 至少 1 匹冷门但有反弹理由

用这个样例测试：

- 是否能生成初筛
- 是否能识别资料缺失
- 是否能分开“最稳”和“最值博”
- 是否能指出不宜高追热门

## 9. 自动抓取阶段预留

MVP 暂时不做全自动抓取，但代码结构要预留：

```text
src/hkjc_agent/scrapers/
  entries.py
  odds.py
  results.py
  incidents.py
```

后续抓取优先级：

1. 排位表
2. 独赢和位置赔率
3. 近绩
4. 赛后报告
5. 退出和易配
6. 试闸、晨操、新闻

## 10. 下一次开工建议

建议下一步直接做代码骨架：

1. 建立 Python 项目目录。
2. 写 `models.py` 数据结构。
3. 写 `scoring.py` 规则评分。
4. 写 `report.py` 中文报告模板。
5. 写一个 `race_sample.json`。
6. 用 `app.py` 跑出第一份模拟分析。

