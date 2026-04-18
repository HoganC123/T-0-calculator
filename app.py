import streamlit as st
import json
from datetime import datetime, date
from pathlib import Path

st.set_page_config(page_title="A股 T+0 辅助计算器", layout="wide")

# ── 样式 ──────────────────────────────────────────────────────────────────────
st.markdown("""
<style>
/* A股涨红跌绿 */
[data-testid="stMetricDelta"] > div[style*="color: rgb(9, 171, 59)"],
[data-testid="stMetricDelta"] > div[style*="color: rgb(14, 203, 129)"] { color: #ff4b4b !important; }
[data-testid="stMetricDelta"] > div[style*="color: rgb(255, 43, 43)"],
[data-testid="stMetricDelta"] > div[style*="color: rgb(255, 75, 75)"] { color: #21c55d !important; }

/* 盈亏卡片 */
.pnl-card  { background:rgba(255,255,255,0.04); border-radius:8px; padding:12px 16px; margin-bottom:4px; }
.pnl-label { font-size:0.82rem; color:rgba(250,250,250,0.55); margin:0 0 3px 0; }
.pnl-value { font-size:1.55rem; font-weight:700; margin:0; }
.pnl-red   { color:#ff4b4b; }
.pnl-green { color:#21c55d; }
.pnl-gray  { color:rgba(250,250,250,0.7); }

/* 保本价格框 */
.be-box {
    border: 2px solid #ff4b4b;
    border-radius: 8px;
    padding: 14px 18px;
    margin: 10px 0;
}
.be-box-buy {
    border: 2px solid #21c55d;
    border-radius: 8px;
    padding: 14px 18px;
    margin: 10px 0;
}
.be-title { font-size:0.82rem; color:rgba(250,250,250,0.55); margin:0 0 3px 0; }
.be-price-red   { font-size:1.8rem; font-weight:800; color:#ff4b4b; margin:0; }
.be-price-green { font-size:1.8rem; font-weight:800; color:#21c55d; margin:0; }
.be-note  { font-size:0.78rem; color:rgba(250,250,250,0.45); margin:4px 0 0 0; }

/* 移动端 */
@media (max-width:640px) {
    [data-testid="column"] { min-width:100% !important; flex:1 1 100% !important; }
    .stTabs [data-baseweb="tab"] { font-size:13px !important; padding:6px 10px !important; }
    [data-testid="stMetricValue"] { font-size:1.3rem !important; }
    [data-testid="stMetricLabel"] { font-size:0.78rem !important; }
    .pnl-value { font-size:1.25rem !important; }
    .be-price-red, .be-price-green { font-size:1.4rem !important; }
    h1 { font-size:1.35rem !important; }
}
</style>
""", unsafe_allow_html=True)

st.title("📊 A股 T+0 辅助计算器")


# ══════════════════════════════════════════════════════════════════════════════
# 工具函数
# ══════════════════════════════════════════════════════════════════════════════

def pnl_card(col, label: str, amount: float, unit: str = "元", decimals: int = 2):
    """A股配色盈亏卡片（正红负绿）"""
    sign = "+" if amount > 0 else ""
    css  = "pnl-red" if amount > 0 else ("pnl-green" if amount < 0 else "pnl-gray")
    col.markdown(
        f'<div class="pnl-card">'
        f'<p class="pnl-label">{label}</p>'
        f'<p class="pnl-value {css}">{sign}{amount:,.{decimals}f} {unit}</p>'
        f'</div>',
        unsafe_allow_html=True,
    )


def calc_fees(buy_amount: float, sell_amount: float) -> dict:
    """计算手续费，佣金最低5元/笔"""
    buy_comm  = max(buy_amount  * 0.0003, 5.0) if buy_amount  > 0 else 0.0
    sell_comm = max(sell_amount * 0.0003, 5.0) if sell_amount > 0 else 0.0
    stamp_tax = sell_amount * 0.001
    total     = buy_comm + sell_comm + stamp_tax
    return {"buy_comm": buy_comm, "sell_comm": sell_comm,
            "stamp_tax": stamp_tax, "total": total}


def fee_expander(fees: dict, gross_profit: float):
    """手续费明细折叠面板"""
    with st.expander("💰 手续费明细（点击展开）"):
        f1, f2, f3, f4 = st.columns(4)
        f1.metric("买入佣金",   f"{fees['buy_comm']:.2f} 元",
                  help="买入金额 × 万分之三（最低5元/笔）")
        f2.metric("卖出佣金",   f"{fees['sell_comm']:.2f} 元",
                  help="卖出金额 × 万分之三（最低5元/笔）")
        f3.metric("印花税",     f"{fees['stamp_tax']:.2f} 元",
                  help="卖出金额 × 0.1%，仅卖出时收取")
        f4.metric("合计手续费", f"{fees['total']:.2f} 元")
        net = gross_profit - fees["total"]
        sign = "+" if net > 0 else ""
        st.caption(
            f"毛利润 {'+' if gross_profit>0 else ''}{gross_profit:.2f} 元　"
            f"− 手续费 {fees['total']:.2f} 元　"
            f"= **税后实际盈利 {sign}{net:.2f} 元**"
        )


def be_box_sell(price: float, label: str, note: str):
    """保本卖出价（红框）"""
    st.markdown(
        f'<div class="be-box">'
        f'<p class="be-title">{label}</p>'
        f'<p class="be-price-red">{price:.3f} 元</p>'
        f'<p class="be-note">{note}</p>'
        f'</div>',
        unsafe_allow_html=True,
    )


def be_box_buy(price: float, label: str, note: str):
    """保本回补价（绿框，低于此价才有利）"""
    st.markdown(
        f'<div class="be-box-buy">'
        f'<p class="be-title">{label}</p>'
        f'<p class="be-price-green">{price:.3f} 元</p>'
        f'<p class="be-note">{note}</p>'
        f'</div>',
        unsafe_allow_html=True,
    )


# ── 历史记录 ──────────────────────────────────────────────────────────────────
HISTORY_FILE = Path(__file__).parent / "history.json"

def _load() -> list:
    if HISTORY_FILE.exists():
        try:
            return json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
        except Exception:
            return []
    return []

def _save(records: list):
    HISTORY_FILE.write_text(
        json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8"
    )

def add_record(tab: str, summary: str, details: dict):
    records = _load()
    records.append({
        "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "tab": tab, "summary": summary, "details": details,
    })
    _save(records)
    st.toast("已记录 ✓", icon="📌")


# ── 侧边栏 ────────────────────────────────────────────────────────────────────
with st.sidebar:
    st.header("📋 操作记录")
    records   = _load()
    today_str = date.today().strftime("%Y-%m-%d")
    today_recs = [r for r in records if r["time"].startswith(today_str)]

    if not today_recs:
        st.caption("今天还没有记录。\n计算完成后点击「📌 记录」保存。")
    else:
        st.markdown(f"**今日已记录 {len(today_recs)} 次**")
        for r in reversed(today_recs):
            with st.expander(f"{r['time'][11:16]}  {r['tab']}  {r['summary']}"):
                for k, v in r["details"].items():
                    st.markdown(f"- **{k}**：{v}")

    st.divider()
    all_dates = sorted(set(r["time"][:10] for r in records), reverse=True)[:7]
    if all_dates:
        st.caption("近7日统计")
        for d in all_dates:
            cnt   = sum(1 for r in records if r["time"].startswith(d))
            label = "今天" if d == today_str else d[5:]
            st.caption(f"{label}：{cnt} 次")
        st.divider()

    if today_recs and st.button("🗑️ 清空今日记录", use_container_width=True):
        _save([r for r in records if not r["time"].startswith(today_str)])
        st.rerun()


# ── Tabs ──────────────────────────────────────────────────────────────────────
tab3, tab1, tab2 = st.tabs(["正T", "反T", "反向计算"])


# ══════════════════════════════════════════════════════════════════════════════
# 正T（机动仓做T：先买后卖）
# ══════════════════════════════════════════════════════════════════════════════
with tab3:
    st.subheader("输入区")
    c1, c2, c3 = st.columns(3)
    with c1:
        jd_holding  = st.number_input("原有持仓数量（股）",     min_value=0,    value=10000, step=100,    key="jd_h")
        jd_avg_cost = st.number_input("原有持仓均价/成本（元）", min_value=0.01, value=10.00, step=0.01,  format="%.3f", key="jd_a")
    with c2:
        jd_funds  = st.number_input("机动仓可用资金（元）", min_value=0.0,  value=50000.0, step=1000.0, format="%.2f", key="jd_f")
        jd_buy_px = st.number_input("计划买入价格（元）",   min_value=0.01, value=9.70,   step=0.01,   format="%.3f", key="jd_bp")
    with c3:
        jd_sell_px  = st.number_input("计划卖出价格（元）", min_value=0.01, value=10.00, step=0.01, format="%.3f", key="jd_sp")
        max_by_fund = int(jd_funds // jd_buy_px // 100) * 100
        jd_buy_qty  = st.number_input(
            f"买入数量（股，资金上限 {max_by_fund:,} 股）",
            min_value=0, max_value=max(max_by_fund, 0),
            value=min(1000, max_by_fund), step=100, key="jd_q",
        )

    jd_n = (jd_buy_qty // 100) * 100   # 实际买入量（整手）

    st.divider()
    st.subheader("计算结果")

    if jd_n == 0:
        st.info("请输入有效的买入数量（至少100股）。")
    else:
        buy_amt  = jd_n * jd_buy_px
        sell_amt = jd_n * jd_sell_px
        fees     = calc_fees(buy_amt, sell_amt)
        gross    = sell_amt - buy_amt
        net      = gross - fees["total"]

        total_old_cost  = jd_holding * jd_avg_cost if jd_holding > 0 else 0
        cost_dilution   = net / jd_holding if jd_holding > 0 else 0
        new_avg_success = jd_avg_cost - cost_dilution if jd_holding > 0 else jd_avg_cost

        # 保本卖出价（含所有手续费）
        # n·p_be·(1 - 0.001 - 0.0003) = buy_amt + buy_comm  →  p_be = (buy_amt+buy_comm)/(n·0.9987)
        be_sell = (buy_amt + fees["buy_comm"]) / (jd_n * 0.9987)

        st.markdown("#### ✅ 顺利完成T（买入后成功卖出）")
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("实际动用资金（元）", f"{buy_amt:,.2f}")
        pnl_card(m2, "本次T净盈利（税后）", net)
        m3.metric("原持仓成本摊薄（元/股）", f"{cost_dilution:+.4f}",
                  delta=f"{cost_dilution:+.4f}", delta_color="inverse",
                  help="净盈利折算到原有持仓每股的成本降低")
        m4.metric("操作后综合均价（元）", f"{new_avg_success:.3f}",
                  delta=f"{(new_avg_success - jd_avg_cost):+.3f}", delta_color="inverse")

        # 手续费明细
        fee_expander(fees, gross)

        # 保本价格
        bc1, bc2 = st.columns(2)
        with bc1:
            be_box_sell(be_sell,
                        "保本卖出价（正T）",
                        f"卖出价至少达到此价格，才能覆盖买入成本及全部手续费（买入佣金{fees['buy_comm']:.2f}元）。")
        with bc2:
            st.markdown(
                f'<div class="pnl-card" style="margin-top:10px">'
                f'<p class="pnl-label">当前计划卖出价 vs 保本价</p>'
                f'<p class="pnl-value {"pnl-red" if jd_sell_px >= be_sell else "pnl-green"}">'
                f'{"▲ 高于保本价" if jd_sell_px >= be_sell else "▼ 低于保本价，将亏损"}'
                f'　{abs(jd_sell_px - be_sell):.3f} 元</p>'
                f'</div>',
                unsafe_allow_html=True,
            )

        st.divider()

        # 风险情景
        total_qty_stuck = jd_holding + jd_n
        new_avg_stuck   = (total_old_cost + buy_amt) / total_qty_stuck if total_qty_stuck > 0 else 0
        st.markdown("#### ⚠️ 风险情景：机动仓被套，卖不掉")
        st.warning(
            f"若无法卖出，机动仓 **{jd_n:,} 股** 并入原仓，"
            f"总持仓 **{total_qty_stuck:,} 股**，"
            f"综合均价 **{jd_avg_cost:.3f}** → **{new_avg_stuck:.3f} 元**。"
        )
        rk1, rk2, rk3 = st.columns(3)
        for col, pct, label in [(rk1,0.03,"跌3%"),(rk2,0.05,"跌5%"),(rk3,0.10,"跌10%")]:
            drop_px   = jd_buy_px * (1 - pct)
            float_pnl = (drop_px - new_avg_stuck) * total_qty_stuck
            pnl_card(col, f"较买入价{label}（{drop_px:.3f}元）新增浮亏", float_pnl)

        if jd_sell_px <= jd_buy_px:
            st.error("卖出价不高于买入价，扣除手续费后本次T必然亏损！")

        st.divider()
        if st.button("📌 记录本次正T", key="save_jd"):
            add_record("正T", f"净盈利 {'+' if net>=0 else ''}{net:.2f}元", {
                "买入价": f"{jd_buy_px:.3f} 元", "卖出价": f"{jd_sell_px:.3f} 元",
                "买入数量": f"{jd_n:,} 股", "净盈利（税后）": f"{net:+.2f} 元",
                "手续费合计": f"{fees['total']:.2f} 元",
                "保本卖出价": f"{be_sell:.3f} 元",
                "成本摊薄": f"{cost_dilution:+.4f} 元/股",
                "新均价": f"{new_avg_success:.3f} 元",
            })


# ══════════════════════════════════════════════════════════════════════════════
# 反T（先卖后买）
# ══════════════════════════════════════════════════════════════════════════════
with tab1:
    st.subheader("输入区")
    col1, col2 = st.columns(2)
    with col1:
        holding_qty = st.number_input("当前持仓数量（股）", min_value=0, value=10000, step=100)
        avg_cost    = st.number_input("持仓均价/成本（元）", min_value=0.0, value=10.00, step=0.01, format="%.3f")
        sell_qty    = st.number_input("计划卖出数量（股）",  min_value=0, value=1000, step=100)
    with col2:
        sell_price       = st.number_input("卖出价格（元）",           min_value=0.0, value=10.50, step=0.01, format="%.3f")
        target_rebuy     = st.number_input("目标回补价格（元，可选）", min_value=0.0, value=10.00, step=0.01, format="%.3f")
        use_target_rebuy = st.checkbox("启用目标回补价格", value=True)

    st.divider()
    st.subheader("计算结果")

    if holding_qty == 0 or sell_qty == 0:
        st.info("请输入有效的持仓和卖出数量。")
    elif sell_qty > holding_qty:
        st.error("卖出数量不能大于持仓数量。")
    else:
        remaining_qty = holding_qty - sell_qty
        sell_amt_t1   = sell_qty * sell_price

        # 卖出手续费（回补佣金在启用回补时加入）
        sell_comm_t1 = max(sell_amt_t1 * 0.0003, 5.0)
        stamp_tax_t1 = sell_amt_t1 * 0.001
        net_sell_t1  = sell_amt_t1 - sell_comm_t1 - stamp_tax_t1

        # 保本回补价：net_sell = n·p_be·(1+0.0003)  →  p_be = net_sell/(n·1.0003)
        be_rebuy = net_sell_t1 / (sell_qty * 1.0003)

        # 毛利 & 含回补费用的净盈利
        gross_t1  = sell_qty * (sell_price - avg_cost)
        if use_target_rebuy:
            rebuy_amt_t1  = sell_qty * target_rebuy
            rebuy_comm_t1 = max(rebuy_amt_t1 * 0.0003, 5.0)
            fees_t1 = {"buy_comm": rebuy_comm_t1, "sell_comm": sell_comm_t1,
                       "stamp_tax": stamp_tax_t1, "total": rebuy_comm_t1+sell_comm_t1+stamp_tax_t1}
            round_trip_gross = sell_qty * (sell_price - target_rebuy)
            round_trip_net   = round_trip_gross - fees_t1["total"]
        else:
            fees_t1 = {"buy_comm": 0, "sell_comm": sell_comm_t1,
                       "stamp_tax": stamp_tax_t1, "total": sell_comm_t1+stamp_tax_t1}
            round_trip_gross = gross_t1
            round_trip_net   = gross_t1 - fees_t1["total"]

        res1, res2, res3 = st.columns(3)
        pnl_card(res1, "T盈利（毛，未回补费用）", gross_t1)
        res2.metric("若不回补：持仓均价",
                    f"{avg_cost:.3f}" if remaining_qty > 0 else "—（全部卖出）",
                    help="卖出后剩余筹码均价不变")
        res3.metric("剩余持仓数量", f"{remaining_qty:,} 股")

        # 手续费 & 保本价
        st.divider()
        fee_expander(fees_t1, round_trip_gross)

        bx1, bx2 = st.columns(2)
        with bx1:
            be_box_buy(be_rebuy,
                       "保本回补价（反T）",
                       f"回补价不超过此价格，则本次卖出操作至少不亏（卖出手续费 {sell_comm_t1+stamp_tax_t1:.2f} 元已含）。")
        with bx2:
            if use_target_rebuy:
                diff = be_rebuy - target_rebuy
                st.markdown(
                    f'<div class="pnl-card" style="margin-top:10px">'
                    f'<p class="pnl-label">计划回补价 vs 保本回补价</p>'
                    f'<p class="pnl-value {"pnl-red" if target_rebuy <= be_rebuy else "pnl-green"}">'
                    f'{"✓ 低于保本价，有利润空间" if target_rebuy <= be_rebuy else "✗ 高于保本价，将亏损"}'
                    f'　{abs(diff):.3f} 元</p>'
                    f'</div>',
                    unsafe_allow_html=True,
                )

        if remaining_qty > 0:
            st.divider()
            st.markdown("#### ⚠️ 若股价继续上涨、无法回补")
            cost_increase = sell_qty * (sell_price - avg_cost) / remaining_qty
            ca, cb = st.columns(2)
            ca.metric("失去的筹码（股）", f"{sell_qty:,}")
            cb.metric("剩余持仓成本抬高（元/股）", f"{cost_increase:.3f}",
                      delta=f"{cost_increase:+.3f}", delta_color="inverse")

        if use_target_rebuy:
            st.divider()
            st.markdown("#### ✅ 回补后综合成本")
            new_avg    = target_rebuy if remaining_qty == 0 else \
                         (remaining_qty * avg_cost + sell_qty * target_rebuy) / holding_qty
            cost_delta = new_avg - avg_cost
            c1, c2, c3 = st.columns(3)
            c1.metric("新综合均价（元）", f"{new_avg:.3f}",
                      delta=f"{cost_delta:+.3f}", delta_color="inverse")
            pnl_card(c2, "本次T净盈利（税后）", round_trip_net)
            c3.metric("成本变化（元/股）", f"{cost_delta:+.3f}",
                      delta=f"{cost_delta:+.3f}", delta_color="inverse")

            if target_rebuy > sell_price:
                st.warning("回补价高于卖出价，本次T+0将亏损！")
            if target_rebuy > be_rebuy:
                st.error(f"计划回补价（{target_rebuy:.3f}）高于保本回补价（{be_rebuy:.3f}），回补后将净亏损！")

            st.divider()
            if st.button("📌 记录本次反T", key="save_t1"):
                add_record("反T", f"净盈利 {'+' if round_trip_net>=0 else ''}{round_trip_net:.2f}元", {
                    "卖出价": f"{sell_price:.3f} 元",
                    "回补价": f"{target_rebuy:.3f} 元",
                    "操作数量": f"{sell_qty:,} 股",
                    "保本回补价": f"{be_rebuy:.3f} 元",
                    "手续费合计": f"{fees_t1['total']:.2f} 元",
                    "净盈利（税后）": f"{round_trip_net:+.2f} 元",
                    "新综合均价": f"{new_avg:.3f} 元",
                    "成本变化": f"{cost_delta:+.3f} 元/股",
                })


# ══════════════════════════════════════════════════════════════════════════════
# 反向计算（降低成本）
# ══════════════════════════════════════════════════════════════════════════════
with tab2:
    mode = st.radio(
        "计算模式",
        ["卖出降成本（先卖后回补）", "买入摊薄（直接加仓）"],
        horizontal=True, key="tab2_mode",
    )
    st.divider()

    # ── 子模式 A：卖出降成本 ──────────────────────────────────────────────────
    if mode == "卖出降成本（先卖后回补）":
        st.subheader("我想卖出一部分再低价回补，让成本降低 X 元")
        c1, c2, c3 = st.columns(3)
        with c1:
            rv_holding  = st.number_input("当前持仓（股）", min_value=1,    value=10000, step=100,  key="rv_h")
            rv_avg_cost = st.number_input("当前均价（元）", min_value=0.01, value=10.00, step=0.01, format="%.3f", key="rv_a")
        with c2:
            rv_reduce = st.number_input("目标降低成本（元/股）", min_value=0.001, value=0.10, step=0.01, format="%.3f", key="rv_r")
            rv_rebuy  = st.number_input("计划回补价格（元）",    min_value=0.01,  value=9.80, step=0.01, format="%.3f", key="rv_b")
        with c3:
            rv_sell_price = st.number_input("卖出价格（元）", min_value=0.01, value=10.50, step=0.01, format="%.3f", key="rv_sp")

        st.divider()

        gap = rv_avg_cost - rv_rebuy
        if gap <= 0:
            st.error("回补价格必须低于当前均价，否则操作会抬高成本。")
        elif rv_reduce <= 0:
            st.info("请输入正数的降低幅度。")
        else:
            n_sell   = round(rv_holding * rv_reduce / gap / 100) * 100
            act_red  = n_sell * gap / rv_holding if rv_holding > 0 else 0
            new_avg  = rv_avg_cost - act_red

            sell_amt_rv  = n_sell * rv_sell_price
            rebuy_amt_rv = n_sell * rv_rebuy
            fees_rv      = calc_fees(rebuy_amt_rv, sell_amt_rv)
            gross_rv     = n_sell * (rv_sell_price - rv_rebuy)
            net_rv       = gross_rv - fees_rv["total"]

            # 保本回补价（同反T逻辑）
            sell_c_rv  = max(sell_amt_rv * 0.0003, 5.0)
            stamp_rv   = sell_amt_rv * 0.001
            net_sell_rv = sell_amt_rv - sell_c_rv - stamp_rv
            be_rebuy_rv = net_sell_rv / (n_sell * 1.0003) if n_sell > 0 else 0

            r1, r2, r3, r4 = st.columns(4)
            r1.metric("需卖出股数（股）", f"{n_sell:,.0f}", help="已取整至最近整手")
            r2.metric("实际可降成本（元/股）", f"{act_red:.3f}")
            r3.metric("操作后新均价（元）", f"{new_avg:.3f}",
                      delta=f"{(new_avg-rv_avg_cost):+.3f}", delta_color="inverse")
            pnl_card(r4, "T净盈利（税后）", net_rv)

            fee_expander(fees_rv, gross_rv)

            bx1, bx2 = st.columns(2)
            with bx1:
                be_box_buy(be_rebuy_rv, "保本回补价（卖出降成本）",
                           f"回补价不超过此价格时，本次T操作至少保本（卖出手续费{sell_c_rv+stamp_rv:.2f}元已含）。")
            with bx2:
                diff_rv = be_rebuy_rv - rv_rebuy
                st.markdown(
                    f'<div class="pnl-card" style="margin-top:10px">'
                    f'<p class="pnl-label">计划回补价 vs 保本回补价</p>'
                    f'<p class="pnl-value {"pnl-red" if rv_rebuy <= be_rebuy_rv else "pnl-green"}">'
                    f'{"✓ 低于保本价，有利润空间" if rv_rebuy <= be_rebuy_rv else "✗ 高于保本价，将亏损"}'
                    f'　{abs(diff_rv):.3f} 元</p>'
                    f'</div>',
                    unsafe_allow_html=True,
                )

            if n_sell > rv_holding:
                st.error(f"需卖出 {n_sell:,.0f} 股，超过持仓！请降低目标降幅或提高回补价格。")
            else:
                pct = n_sell / rv_holding * 100
                st.success(
                    f"卖出 **{n_sell:,} 股**（占持仓 {pct:.1f}%），"
                    f"在 **{rv_rebuy:.3f} 元** 回补后，"
                    f"均价从 **{rv_avg_cost:.3f}** 降至 **{new_avg:.3f} 元**。"
                )
                if st.button("📌 记录", key="save_rv_a"):
                    add_record("反向-卖出降成本", f"降低 {act_red:.3f} 元/股", {
                        "卖出数量": f"{n_sell:,} 股", "卖出价": f"{rv_sell_price:.3f} 元",
                        "回补价": f"{rv_rebuy:.3f} 元", "保本回补价": f"{be_rebuy_rv:.3f} 元",
                        "手续费合计": f"{fees_rv['total']:.2f} 元",
                        "净盈利（税后）": f"{net_rv:+.2f} 元", "新均价": f"{new_avg:.3f} 元",
                    })

    # ── 子模式 B：买入摊薄 ────────────────────────────────────────────────────
    else:
        st.subheader("我想通过额外买入来摊薄成本，降低 X 元/股")
        c1, c2, _ = st.columns(3)
        with c1:
            bi_holding  = st.number_input("当前持仓数量（股）", min_value=1,    value=10000, step=100,  key="bi_h")
            bi_avg_cost = st.number_input("当前持仓均价（元）", min_value=0.01, value=10.00, step=0.01, format="%.3f", key="bi_a")
        with c2:
            bi_reduce = st.number_input("目标成本降低幅度（元/股）", min_value=0.001, value=0.20, step=0.01, format="%.3f", key="bi_r")
            bi_buy_px = st.number_input("计划买入价格（元）",        min_value=0.01,  value=9.50, step=0.01, format="%.3f", key="bi_bp")

        st.divider()

        gap_bi = bi_avg_cost - bi_buy_px
        if gap_bi <= 0:
            st.error("买入价格必须低于当前均价，否则不能摊薄成本。")
        elif bi_reduce <= 0:
            st.info("请输入正数的降低幅度。")
        elif bi_reduce >= gap_bi:
            st.error(f"目标降幅（{bi_reduce:.3f}）不能超过均价与买入价之差（{gap_bi:.3f}），否则需无限加仓。")
        else:
            n_buy         = int(bi_holding * bi_reduce / (gap_bi - bi_reduce) // 100 + 1) * 100
            act_new_avg   = (bi_holding * bi_avg_cost + n_buy * bi_buy_px) / (bi_holding + n_buy)
            act_red_bi    = bi_avg_cost - act_new_avg
            req_capital   = n_buy * bi_buy_px
            new_total_qty = bi_holding + n_buy
            new_total_val = new_total_qty * act_new_avg

            buy_amt_bi  = n_buy * bi_buy_px
            fees_bi     = calc_fees(buy_amt_bi, 0)   # 只买不卖，无印花税和卖出佣金
            # 保本卖出价：若未来想卖掉这批新买的股票至少不亏
            # n·p_be·(1-0.0013) = buy_amt + buy_comm  →  p_be = (buy_amt+buy_comm)/(n·0.9987)
            be_sell_bi  = (buy_amt_bi + fees_bi["buy_comm"]) / (n_buy * 0.9987)

            st.markdown("#### ✅ 核心结果")
            r1, r2, r3, r4 = st.columns(4)
            r1.metric("需买入数量（股）", f"{n_buy:,}", help="已向上取整至整手")
            r2.metric("实际可降成本（元/股）", f"{act_red_bi:.3f}")
            r3.metric("操作后新均价（元）", f"{act_new_avg:.3f}",
                      delta=f"{(act_new_avg-bi_avg_cost):+.3f}", delta_color="inverse")
            r4.metric("需动用资金（元）", f"{req_capital:,.2f}")

            # 手续费（买入部分）
            with st.expander("💰 手续费明细（点击展开）"):
                f1, f2 = st.columns(2)
                f1.metric("买入佣金", f"{fees_bi['buy_comm']:.2f} 元",
                          help="买入金额 × 万分之三（最低5元/笔）")
                f2.metric("印花税", "0.00 元", help="仅卖出时收取，本次无")
                st.caption(f"买入手续费 {fees_bi['buy_comm']:.2f} 元，实际动用资金 {req_capital+fees_bi['buy_comm']:,.2f} 元（含佣金）。")

            # 保本价格
            bx1, bx2 = st.columns(2)
            with bx1:
                be_box_sell(be_sell_bi,
                            "保本卖出价（新买入部分）",
                            f"若之后需要卖出这 {n_buy:,} 股，卖出价至少达到此价格才不亏（含买入佣金{fees_bi['buy_comm']:.2f}元及卖出手续费）。")
            with bx2:
                st.markdown(
                    f'<div class="pnl-card" style="margin-top:10px">'
                    f'<p class="pnl-label">摊薄后新均价 vs 保本卖出价</p>'
                    f'<p class="pnl-value pnl-gray">'
                    f'新均价 {act_new_avg:.3f} 元　保本价 {be_sell_bi:.3f} 元</p>'
                    f'</div>',
                    unsafe_allow_html=True,
                )

            st.success(
                f"买入 **{n_buy:,} 股**（{bi_buy_px:.3f} 元），"
                f"均价从 **{bi_avg_cost:.3f}** 降至 **{act_new_avg:.3f} 元**，"
                f"实际降低 **{act_red_bi:.3f} 元/股**。"
            )

            st.divider()
            st.markdown("#### ⚠️ 风险提示：买入后若股价继续下跌")
            st.warning(
                f"买入后总持仓 **{new_total_qty:,} 股**，"
                f"总市值约 **{new_total_val:,.2f} 元**（按新均价计）。"
            )
            rk1, rk2, rk3 = st.columns(3)
            for col, pct, label in [(rk1,0.03,"跌3%"),(rk2,0.05,"跌5%"),(rk3,0.10,"跌10%")]:
                drop_px   = bi_buy_px * (1 - pct)
                new_float = (drop_px - bi_buy_px) * n_buy
                pnl_card(col, f"较买入价{label}（{drop_px:.3f}元）新增浮亏", new_float)

            st.divider()
            if st.button("📌 记录", key="save_rv_b"):
                add_record("反向-买入摊薄", f"降低 {act_red_bi:.3f} 元/股", {
                    "买入数量": f"{n_buy:,} 股", "买入价": f"{bi_buy_px:.3f} 元",
                    "买入佣金": f"{fees_bi['buy_comm']:.2f} 元",
                    "保本卖出价": f"{be_sell_bi:.3f} 元",
                    "新均价": f"{act_new_avg:.3f} 元",
                    "动用资金（含佣金）": f"{req_capital+fees_bi['buy_comm']:,.2f} 元",
                })


st.caption("本工具仅用于辅助计算，不构成投资建议。佣金按万分之三计算，最低5元/笔；印花税0.1%仅卖出时收取。")
