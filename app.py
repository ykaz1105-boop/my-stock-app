import streamlit as st
import yfinance as yf
import pandas_ta as ta
import plotly.graph_objects as go
import pandas as pd

# 画面設定
st.set_page_config(page_title="株・FXシグナル判定", layout="wide")
st.title("📈 株・FXシグナル判定アプリ")

# サイドバー設定
symbol = st.sidebar.text_input("銘柄コード (例: USDJPY=X, AAPL, 7203.T)", value="USDJPY=X")
interval = st.sidebar.selectbox("時間足", ["1h", "15m", "1d"], index=0)

@st.cache_data
def load_data(ticker, interval):
    try:
        data = yf.download(ticker, period="3mo", interval=interval, auto_adjust=True)
        return data
    except:
        return None

try:
    df = load_data(symbol, interval)

    if df is None or df.empty or len(df) < 50:
        st.warning("データを取得できませんでした。コード（AAPLや7203.Tなど）を確認してください。")
    else:
        # 日本株などの多重階層データを修正
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)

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

except Exception as e:
    st.error(f"エラーが発生しました: {e}")