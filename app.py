import streamlit as st
import yfinance as yf
import pandas_ta as ta
import plotly.graph_objects as go
import pandas as pd

# 画面設定
st.set_page_config(page_title="株・FXシグナル判定", layout="wide")
st.title("📈 株・FXシグナル判定アプリ")

# 投資信託の代わりに見る指数（yfinance で取得できるティッカー）
# currency が USD のものは「円換算」をONにすると USDJPY を掛けて投信の基準価額に近い動きにする
PROXY_INDEXES = {
    "全世界株式（オルカン）": {"ticker": "ACWI", "currency": "USD", "note": "MSCI ACWI 連動ETF（eMAXIS Slim 全世界株式などの代替）"},
    "米国株式（S&P500）": {"ticker": "^GSPC", "currency": "USD", "note": "S&P500 指数"},
    "NASDAQ100": {"ticker": "^NDX", "currency": "USD", "note": "NASDAQ100 指数"},
    "日経平均": {"ticker": "^N225", "currency": "JPY", "note": "日経225 指数"},
    "TOPIX": {"ticker": "1306.T", "currency": "JPY", "note": "TOPIX 連動ETF"},
}
DEFAULT_FUNDS = ["全世界株式（オルカン）"]

# サイドバー設定（シグナル判定タブ用）
symbol = st.sidebar.text_input("銘柄コード (例: USDJPY=X, AAPL, 7203.T)", value="USDJPY=X")
interval = st.sidebar.selectbox("時間足", ["1h", "15m", "1d"], index=0)


def flatten_columns(df):
    """日本株などの多重階層データを修正"""
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    return df


@st.cache_data
def load_data(ticker, interval):
    try:
        data = yf.download(ticker, period="3mo", interval=interval, auto_adjust=True)
        return data
    except Exception:
        return None


@st.cache_data(ttl=3600)
def load_daily_close(ticker, period="2y"):
    try:
        data = yf.download(ticker, period=period, interval="1d", auto_adjust=True, progress=False)
        if data is None or data.empty:
            return None
        return flatten_columns(data)["Close"].dropna()
    except Exception:
        return None


def to_yen(close_usd, usdjpy):
    """米国の終値に同日（なければ直近）のドル円を掛けて円換算する"""
    fx = usdjpy.reindex(close_usd.index.union(usdjpy.index)).sort_index().ffill()
    return (close_usd * fx.reindex(close_usd.index)).dropna()


def pct_change_over(close, days):
    """約 days 日前（暦日）からの騰落率"""
    past = close[close.index <= close.index[-1] - pd.Timedelta(days=days)]
    if past.empty:
        return None
    return (close.iloc[-1] / past.iloc[-1] - 1) * 100


def index_position(close):
    """指数の位置を表す各種数値を計算"""
    last = float(close.iloc[-1])
    one_year = close[close.index > close.index[-1] - pd.Timedelta(days=365)]
    high52, low52 = float(one_year.max()), float(one_year.min())
    sma200 = close.rolling(200).mean()
    last_sma200 = float(sma200.iloc[-1]) if pd.notnull(sma200.iloc[-1]) else None
    return {
        "last": last,
        "high52": high52,
        "low52": low52,
        "range_pos": (last - low52) / (high52 - low52) * 100 if high52 > low52 else None,
        "from_high": (last / high52 - 1) * 100,
        "sma200": sma200,
        "sma200_gap": (last / last_sma200 - 1) * 100 if last_sma200 else None,
        "ret_1m": pct_change_over(close, 30),
        "ret_3m": pct_change_over(close, 91),
        "ret_1y": pct_change_over(close, 365),
    }


def position_label(range_pos):
    if range_pos is None:
        return "—"
    if range_pos >= 80:
        return "🔴 高値圏"
    if range_pos >= 50:
        return "🟡 やや高め"
    if range_pos >= 20:
        return "🟢 やや安め"
    return "🔵 安値圏"


def fmt_pct(v):
    return "—" if v is None else f"{v:+.1f}%"


def render_signal_tab(symbol, interval):
    df = load_data(symbol, interval)

    if df is None or df.empty or len(df) < 50:
        st.warning("データを取得できませんでした。コード（AAPLや7203.Tなど）を確認してください。")
        return

    df = flatten_columns(df)

    # テクニカル指標計算
    df['SMA20'] = ta.sma(df['Close'], length=20)
    df['SMA50'] = ta.sma(df['Close'], length=50)
    psar = ta.psar(df['High'], df['Low'], df['Close'])

    # パラボリック列の取得
    psar_col = [c for c in psar.columns if "PSARl" in c]
    df['PSAR'] = psar[psar_col[0]] if psar_col else None

    # 最新データの取得（エラー回避のためfloat変換）
    last_price = float(df['Close'].iloc[-1])
    last_sma20 = float(df['SMA20'].iloc[-1])
    last_sma50 = float(df['SMA50'].iloc[-1])
    last_psar = float(df['PSAR'].iloc[-1]) if 'PSAR' in df.columns and pd.notnull(df['PSAR'].iloc[-1]) else None

    # 判定ロジック
    is_buy = False
    if last_psar and last_sma20 > last_sma50 and last_price > last_psar:
        is_buy = True

    # 結果表示
    c1, c2 = st.columns(2)
    c1.metric("現在価格", f"{last_price:.2f}")
    if is_buy:
        c2.success("🚀 買いシグナル点灯中！")
    else:
        c2.info("💤 条件未合致（待機中）")

    # チャート作成
    fig = go.Figure(data=[go.Candlestick(x=df.index, open=df['Open'], high=df['High'], low=df['Low'], close=df['Close'], name='価格')])
    fig.add_trace(go.Scatter(x=df.index, y=df['SMA20'], name='SMA20', line=dict(color='orange')))
    fig.add_trace(go.Scatter(x=df.index, y=df['SMA50'], name='SMA50', line=dict(color='blue')))
    if 'PSAR' in df.columns:
        fig.add_trace(go.Scatter(x=df.index, y=df['PSAR'], name='PSAR', mode='markers', marker=dict(size=4, color='green')))

    fig.update_layout(xaxis_rangeslider_visible=False, height=600, margin=dict(l=0, r=0, t=0, b=0))
    st.plotly_chart(fig, use_container_width=True)


def render_index_tab():
    st.caption("投資信託は直接データを取れないため、連動する指数（またはETF）で現在の位置を確認します。")

    c1, c2 = st.columns([3, 1])
    funds = c1.multiselect("保有ファンド（代替指数）", list(PROXY_INDEXES.keys()), default=DEFAULT_FUNDS)
    yen = c2.toggle("円換算", value=True, help="米ドル建ての指数にドル円を掛け、円建て投信の基準価額に近い動きにします")

    if not funds:
        st.info("ファンドを選択してください。")
        return

    usdjpy = load_daily_close("JPY=X") if yen else None

    for name in funds:
        info = PROXY_INDEXES[name]
        close = load_daily_close(info["ticker"])
        if close is None or len(close) < 30:
            st.warning(f"{name}（{info['ticker']}）のデータを取得できませんでした。")
            continue

        unit = info["currency"]
        if yen and info["currency"] == "USD":
            if usdjpy is None or usdjpy.empty:
                st.warning("ドル円を取得できなかったため、ドル建てで表示します。")
            else:
                close = to_yen(close, usdjpy)
                unit = "円換算"

        p = index_position(close)

        st.subheader(f"{name}　{position_label(p['range_pos'])}")
        st.caption(f"代替指数: {info['ticker']}（{info['note']}） / 表示: {unit}")

        m = st.columns(4)
        m[0].metric("52週レンジ内の位置", "—" if p["range_pos"] is None else f"{p['range_pos']:.0f}%",
                    help="0% = 52週安値、100% = 52週高値")
        m[1].metric("52週高値から", fmt_pct(p["from_high"]))
        m[2].metric("200日線からの乖離", fmt_pct(p["sma200_gap"]))
        m[3].metric("1年騰落率", fmt_pct(p["ret_1y"]),
                    help=f"1ヶ月 {fmt_pct(p['ret_1m'])} / 3ヶ月 {fmt_pct(p['ret_3m'])}")

        if p["range_pos"] is not None:
            st.progress(min(max(p["range_pos"] / 100, 0.0), 1.0),
                        text=f"52週安値 {p['low52']:,.2f}　←　現在 {p['last']:,.2f}　→　52週高値 {p['high52']:,.2f}")

        fig = go.Figure()
        fig.add_trace(go.Scatter(x=close.index, y=close, name="終値", line=dict(color="#1f77b4")))
        fig.add_trace(go.Scatter(x=close.index, y=p["sma200"], name="200日線", line=dict(color="orange", dash="dot")))
        fig.add_hline(y=p["high52"], line=dict(color="red", width=1, dash="dash"), annotation_text="52週高値")
        fig.add_hline(y=p["low52"], line=dict(color="green", width=1, dash="dash"), annotation_text="52週安値")
        fig.update_layout(height=350, margin=dict(l=0, r=0, t=10, b=0), legend=dict(orientation="h"))
        st.plotly_chart(fig, use_container_width=True, key=f"idx_{info['ticker']}")


tab_signal, tab_index = st.tabs(["📊 シグナル判定", "🌐 指数の位置（投信）"])

with tab_signal:
    try:
        render_signal_tab(symbol, interval)
    except Exception as e:
        st.error(f"エラーが発生しました: {e}")

with tab_index:
    try:
        render_index_tab()
    except Exception as e:
        st.error(f"エラーが発生しました: {e}")
