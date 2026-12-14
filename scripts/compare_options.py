"""三个方案的详细对比：削峰 / 补谷 / 双管齐下。
模拟三匹典型马：热门马、冷门有底气、纯冷门
"""
import sys
sys.path.insert(0, 'src')

# ── 构建三类典型马的分数 trace ──

# 假设值（基于真实的 11/25 HV 场景）
# 跑马地 1200m, C+3 栏

class SimHorse:
    def __init__(self, **kw):
        for k, v in kw.items():
            setattr(self, k, v)
    def __getattr__(self, name):
        return None  # absent fields return None

def make_horse(no, name, draw, weight, jockey, trainer, recent, 
               cd_record, dist_change, class_change, equip_change,
               barrier_trials, trackwork, vet, age, rating_change, wt_change, days_since,
               jockey_sig, combo_wr, jc_rate, tc_rate, 
               jockey_win_rate, trainer_win_rate, win_odds):
    h = SimHorse(
        horse_no=no, horse_name=name,
        draw=draw, weight=weight, jockey=jockey, trainer=trainer,
        recent_runs=recent, course_distance_record=cd_record,
        distance_change=dist_change, class_change=class_change,
        equipment_change=equip_change,
        barrier_trials=barrier_trials, trackwork=trackwork,
        vet_record=vet, age=age,
        rating_change=rating_change, body_weight_change=wt_change,
        days_since_run=days_since,
        win_odds=win_odds, place_odds=None,
        surface=None, last_race_incidents=[],
        _jockey_win_rate=jockey_win_rate, _trainer_win_rate=trainer_win_rate,
        _trackwork_score=0,
    )
    return h, jockey_sig, combo_wr, jc_rate, tc_rate

def trace_all(label, horses):
    """Trace scoring for all horses."""
    print(f"\n{'='*60}")
    print(f"  {label}")
    print(f"{'='*60}")
    
    for name, h, jockey_sig, combo_wr, jc_rate, tc_rate in horses:
        score = 35.0
        lines = [f"{'因子':<24s} {'加分':>6s}  {'累计':>6s}"]
        lines.append("-"*40)
        
        def add(factor, pts):
            nonlocal score
            score += pts
            lines.append(f"{factor:<24s} {pts:>+6.1f}  {score:>6.1f}")
        
        # Draw
        draw_adj = 0
        if h.draw is not None:
            # 跑马地 1200m, C+3 rail → mult=0.5
            if h.draw <= 4:
                draw_adj = 7.0 * 0.5  # = 3.5
        if draw_adj > 0:
            add("档位配合跑法", draw_adj * 1.0)
        elif draw_adj < 0:
            add("档位有隐患", draw_adj * 1.5)
        
        # Weight
        if h.weight and h.weight <= 120:
            add("负磅有利", 1.42)
        elif h.weight and h.weight >= 132:
            add("负磅偏重", -1.71)
        
        # Jockey signature
        if jockey_sig:
            add("骑师强配", 2.5)   # was 3.96
        
        # Combo
        if combo_wr and combo_wr >= 0.25:
            add("骑练组合佳", 9.0)   # was 14.53
        elif combo_wr and combo_wr >= 0.4:  # place rate
            pass
        
        if jc_rate and jc_rate >= 0.2:
            add("骑师擅此程", 3.5)   # was 5.77
        if tc_rate and tc_rate >= 0.2:
            add("马房擅此程", 4.0)
        
        if h._jockey_win_rate and h._jockey_win_rate >= 0.25:
            add("骑师当旺", 2.0)
        if h._trainer_win_rate and h._trainer_win_rate >= 0.2:
            add("马房当旺", 2.0)
        
        # Recent form
        recent_good = sum(1 for r in h.recent_runs[:6] if str(r) in {"1","2","3","4"})
        if recent_good >= 3:
            add("近况稳定", 8.0)
        elif recent_good == 2:
            add("近绩有根基", 10.9)
        elif h.recent_runs:
            add("近绩未算硬净", -6.0)
        
        # Course distance record
        if h.course_distance_record and "胜" in str(h.course_distance_record):
            add("同场同程有根据", 5.0)   # was 7.56
        
        # Distance change
        if h.distance_change:
            if "回" in h.distance_change or "合适" in h.distance_change:
                add("回师合适路程", 18.58)
            elif "疑问" in h.distance_change:
                add("路程疑问", -2.0)
        
        # Class change
        if h.class_change:
            if "降班" in h.class_change:
                add("降班反弹", 3.37)
            elif "升班" in h.class_change:
                add("升班压力", -7.0)
        
        # Equipment
        if h.equipment_change:
            n = _count_equip(h.equipment_change)
            if n >= 3:
                add("配备大改可留意", 8.61)
                # Also partial override of penalty
                if "近绩未算硬净" in [l.split()[0] for l in lines]:
                    add("  →配备改抵消近绩罚", 3.0)
            elif n == 2:
                add("配备变化可留意", 8.01)
            else:
                add("配备变化可留意", 3.0)
        
        # Trials / trackwork
        if h.barrier_trials:
            add("试闸支持", 4.0)
        if h.trackwork:
            add("晨操有支持", 3.0)
        
        # Vet
        if h.vet_record:
            add("有兽医记录", -10.0)  # risk only, not score
        
        # Rating trend
        if h.rating_change is not None:
            if h.rating_change >= 2:
                add("评分上升中", 5.0)
            elif h.rating_change <= -3:
                add("评分下滑", -4.0)
        
        # Age
        if h.age and h.age <= 4:
            add("年轻有进", 3.0)
        elif h.age and h.age >= 8:
            add("年长马", -4.0)  # risk only
        
        # Market
        from hkjc_agent.market import compute_market_adjustment
        market = compute_market_adjustment(h, score, [])
        market_pts = market.adjustment * 0.6
        add(f"赔率调整({market.category})", market_pts)
        
        print(f"\n  [{name}] 最终分数: {score:.1f}")
        for l in lines:
            print(f"  {l}")


def _count_equip(s):
    return len([x for x in s.split('/') if x.strip()])


# ═══════════════════════════════════════════════════════════
# 构建三匹典型马
# ═══════════════════════════════════════════════════════════

# 热门马 A: 潘顿策骑, 好档, 近绩好, 有骑练组合
hot_h, hot_j, hot_c, hot_jc, hot_tc = make_horse(
    1, "HOT FAVORITE",
    draw=3, weight=125, jockey="Z Purton", trainer="J Size",
    recent=["1","2","2","3","4","1"],
    cd_record="2: 1-1-0",
    dist_change=None, class_change=None,
    equip_change="B/TT",  # 2 changes
    barrier_trials=True, trackwork=True,
    vet=None, age=5, rating_change=0, wt_change=5, days_since=21,
    jockey_sig=True, combo_wr=0.30, jc_rate=0.25, tc_rate=0.22,
    jockey_win_rate=0.28, trainer_win_rate=0.25, win_odds=3.0,
)

# 冷门有底气 B: 好档, 轻磅, 回师合适路程, 配备大改
cold_ok_h, cold_ok_j, cold_ok_c, cold_ok_jc, cold_ok_tc = make_horse(
    2, "COLD WITH VALUE",
    draw=2, weight=118, jockey="M F Poon", trainer="K L Man",
    recent=["6","8","3","5","7","4"],  # 1 good run
    cd_record=None,
    dist_change="回师合适路程", class_change=None,
    equip_change="V-/B2/TT",  # 3 changes
    barrier_trials=True, trackwork=True,
    vet=None, age=5, rating_change=1, wt_change=3, days_since=28,
    jockey_sig=False, combo_wr=0.10, jc_rate=0.12, tc_rate=0.15,
    jockey_win_rate=0.08, trainer_win_rate=0.10, win_odds=26.0,
)

# 纯冷门 C: 外档, 重磅, 差近绩, 没数据
cold_bad_h, cold_bad_j, cold_bad_c, cold_bad_jc, cold_bad_tc = make_horse(
    3, "PURE COLD",
    draw=11, weight=132, jockey="Apprentice", trainer="Small Stable",
    recent=["10","12","9","11","8","10"],  # 0 good
    cd_record=None,
    dist_change=None, class_change=None,
    equip_change=None,
    barrier_trials=False, trackwork=False,
    vet=None, age=9, rating_change=-4, wt_change=12, days_since=14,
    jockey_sig=False, combo_wr=None, jc_rate=0.05, tc_rate=0.08,
    jockey_win_rate=0.03, trainer_win_rate=0.05, win_odds=99.0,
)

horses = [
    ("热门马 HOT FAVORITE", hot_h, hot_j, hot_c, hot_jc, hot_tc),
    ("冷门有底气 COLD VALUE", cold_ok_h, cold_ok_j, cold_ok_c, cold_ok_jc, cold_ok_tc),
    ("纯冷门 PURE COLD", cold_bad_h, cold_bad_j, cold_bad_c, cold_bad_jc, cold_bad_tc),
]

trace_all("Fix 6 削峰后", horses)

print("\n\n" + "="*60)
print("  削峰改动总结")
print("="*60)
print("""
  骑师强配:      3.96 → 2.5  (-1.46)
  骑练组合佳:    14.53 → 9.0  (-5.53)
  骑师擅此程:    5.77 → 3.5  (-2.27)
  同场同程有根据: 7.56 → 5.0  (-2.56)
  ─────────────────────────────────
  热门马总削减:             -11.82

  冷门马不受影响（无这些热门专属因子）
""")