import streamlit as st
import yfinance as yf
import google.generativeai as genai
from groq import Groq
import cohere
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from tavily import TavilyClient
import pandas as pd
import pandas_ta as ta
import talib
import re
import edge_tts
import asyncio
import threading
import requests
import base64
import uuid
import datetime
import pytz
import finnhub
from streamlit_autorefresh import st_autorefresh

# ==========================================
# 1. PAGE CONFIGURATION
# ==========================================
st.set_page_config(page_title="READYMADE STOCKS PRO", layout="wide", page_icon="📈")

# ==========================================
# 2. SESSION STATE INITIALIZATION
# ==========================================
defaults = {
    "current_page": "Dashboard", "chat_history": [], "tech_history": [], "news_history": [], "fund_history": [],
    "current_stock": "", "processing_action": None, "watchlist": [], "journal": [], "refresh_speed": 10,
    "audio_rate": "+10%", "audio_autoplay": True, "audio_voice": "Female (Tanishaa)", "ai_detail": "Detailed",
    "default_chart": "1 Day Data (5m Candles)", "anim_enabled": True, "sl_pct": 2.0, "tgt_pct": 5.0,
    "tg_token": "7959659804:AAF01D5s94uqxFAlcnfkbFJtcHVKSlja4ZI", "finnhub_key": "d75a0a9r01qk56kbvsf0d75a0a9r01qk56kbvsfg",
    "ai_language": "Bengali", "ai_style": "Balanced", "alert_sound": True, "accent_color": "#81c995",
    "mentor_history": [], "custom_alerts": [], "capital": 100000.0, "risk_pct": 2.0
}
for k, v in defaults.items():
    if k not in st.session_state: 
        st.session_state[k] = v

# ==========================================
# 3. API KEYS & CLIENT SETUP
# ==========================================
GEMINI_API_KEY = "AIzaSyCaZ-bLT0jDe5nDvc_TOaMG2T52kiBgtTQ"
GROQ_API_KEY = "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"
COHERE_API_KEY = "WyqeBjKWcVa35h3O4YwiP0OcgJ6iQ9iWJivEXyEH"
TAVILY_API_KEY = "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"
FMP_API_KEY = "RjSxyfmG4XPoVLzfIbfWx6aST1qbJd2h"
FRED_API_KEY = "11ba4b5aa81c0ee8b751091fd356a892"

genai.configure(api_key=GEMINI_API_KEY)
groq_client = Groq(api_key=GROQ_API_KEY)
co_client = cohere.Client(COHERE_API_KEY)
tavily_client = TavilyClient(api_key=TAVILY_API_KEY)
finnhub_client = finnhub.Client(api_key=st.session_state.finnhub_key)

# ==========================================
# 4. UTILITY FUNCTIONS & DATA FETCHING
# ==========================================
def trigger_alert(msg="Analysis Complete"):
    if st.session_state.alert_sound: 
        st.toast(f"🔔 {msg}")

def format_large_number(num):
    if not num: return "N/A"
    try:
        n = float(num)
        if n >= 1e12: return f"{n/1e12:.2f}T"
        elif n >= 1e9: return f"{n/1e9:.2f}B"
        elif n >= 1e6: return f"{n/1e6:.2f}M"
        else: return f"{n:,.0f}"
    except: return "N/A"

@st.cache_data(ttl=86400, show_spinner=False)
def get_company_logo_b64(ticker, web):
    s = ticker.split('.')[0].upper()
    def f(url):
        try:
            r = requests.get(url, headers={'User-Agent':'Mozilla/5.0'}, timeout=3)
            return f"data:{r.headers['Content-Type']};base64,{base64.b64encode(r.content).decode()}" if r.status_code==200 and "image" in r.headers.get("Content-Type","") else None
        except: return None
    b = f(f"https://financialmodelingprep.com/image-stock/{ticker}.png")
    d = web.split('//')[-1].split('/')[0].replace('www.','') if web and web!='none' else f"{s.lower()}.com"
    return b or f(f"https://logo.clearbit.com/{d}") or f(f"https://ui-avatars.com/api/?name={s}&background=fff&color=000&size=128&rounded=true&bold=true")

def get_analyst_trend(info): 
    rec = info.get('recommendationKey','')
    return f"Strong Buy: 🟢 | Rating: {rec.replace('_',' ').title()}" if rec and rec!='none' else "Neutral / Hold"

@st.cache_data(ttl=900, show_spinner=False)
def get_ai_sentiment(txt):
    if not txt or "ওয়েব সার্চে" in txt: return "Sentiment: Neutral"
    try: 
        return groq_client.chat.completions.create(messages=[{"role":"system","content":"Output exactly format: 'Bullish: X%, Bearish: Y%, Neutral: Z%'"},{"role":"user","content":txt[:1000]}], model="llama-3.3-70b-versatile", temperature=0.1, max_tokens=50).choices[0].message.content.strip()
    except: return "Unavailable"

@st.cache_data(ttl=86400, show_spinner=False)
def get_fmp_profile(sym):
    try: 
        r = requests.get(f"https://financialmodelingprep.com/api/v3/profile/{sym.split('.')[0]}?apikey={FMP_API_KEY}", timeout=5).json()
        return r[0] if r else {}
    except: return {}

@st.cache_data(ttl=86400, show_spinner=False)
def get_fred_macro_data():
    try: 
        r = requests.get(f"https://api.stlouisfed.org/fred/series/observations?series_id=FEDFUNDS&api_key={FRED_API_KEY}&file_type=json&sort_order=desc&limit=1", timeout=5).json()
        return r["observations"][0]["value"] if "observations" in r else "N/A"
    except: return "N/A"

@st.cache_data(ttl=10, show_spinner=False)
def get_stock_data(sym): 
    tk = yf.Ticker(sym)
    return tk.info or {}, tk.history(period="1y", interval="1d"), (tk.news if hasattr(tk,'news') else [])

@st.cache_data(ttl=10, show_spinner=False)
def get_live_price_only(sym):
    try: 
        d = yf.Ticker(sym).history(period="1d",interval="5m")
        return d['Close'].iloc[-1] if not d.empty else 0.0
    except: return 0.0

@st.cache_data(ttl=900, show_spinner=False)
def get_live_web_data(q):
    try:
        r = tavily_client.search(query=f"{q} stock latest news", search_depth="advanced", max_results=4)
        return "".join([f"<div style='margin-bottom:12px; border-bottom:1px solid #3c4043;'><span style='color:#fff; font-weight:500;'>{x.get('title','')}</span><br><span style='color:#9aa0a6; font-size:13px;'>{x.get('content','').replace(chr(10),' ')[:200]}...</span></div>" for x in r.get('results',[]) if len(x.get('content',''))>50]) or "No news found."
    except: return "No news found."

def detect_candlestick_patterns(df):
    if df.empty or len(df)<5: return "N/A"
    o, h, l, c = df['Open'], df['High'], df['Low'], df['Close']
    p = []
    if talib.CDLENGULFING(o,h,l,c).iloc[-1]==100: p.append("Bullish Engulfing")
    if talib.CDLENGULFING(o,h,l,c).iloc[-1]==-100: p.append("Bearish Engulfing")
    if talib.CDLHAMMER(o,h,l,c).iloc[-1]!=0: p.append("Hammer (Bullish)")
    if talib.CDLSHOOTINGSTAR(o,h,l,c).iloc[-1]!=0: p.append("Shooting Star")
    if talib.CDLDOJI(o,h,l,c).iloc[-1]!=0: p.append("Doji")
    return " | ".join(p) if p else "No major pattern"

@st.cache_data(ttl=3600, show_spinner=False)
def text_to_audio(txt, rate, voice):
    if not txt: return None
    try:
        c_txt = re.sub(r'<[^>]+>', ' ', txt).replace('*','').replace('#','').replace('_','').replace('`','').replace('.','।').replace('Rs','টাকা').replace('₹', 'টাকা')
        for e,b in {"TCS":"টি সি এস","RSI":"আর এস আই","EMA":"ই এম এ","MACD":"ম্যাক ডি","VWAP":"ভি-ওয়াপ"}.items(): 
            c_txt = c_txt.replace(e,b)
        
        res = []
        v = "bn-IN-BashkarNeural" if voice=="Male (Bashkar)" else "bn-IN-TanishaaNeural"
        
        def _r():
            try:
                async def _g():
                    d = b""
                    com = edge_tts.Communicate(c_txt[:2000], v, rate=rate)
                    async for c in com.stream():
                        if c["type"] == "audio": d += c["data"]
                    return d
                loop = asyncio.new_event_loop(); asyncio.set_event_loop(loop)
                res.append(loop.run_until_complete(_g())); loop.close()
            except: pass
            
        t = threading.Thread(target=_r); t.start(); t.join()
        return res[0] if res else None
    except: return None

# ==========================================
# 5. ADVANCED ROLE-BASED AI ENGINE
# ==========================================
def generate_multi_agent_response(raw_prompt, task_type, live_news_text="", macro_data="", custom_sys=""):
    try:
        # 1. Fetch Quant Data (Except for Mentor/IPO/News tasks to save tokens)
        try:
            if "Mentor" not in task_type and "IPO" not in task_type and "News" not in task_type:
                groq_research_report = groq_client.chat.completions.create(messages=[{"role":"system","content":"Elite quantitative analyst. Provide precise data summary."},{"role":"user","content":raw_prompt}], model="llama-3.3-70b-versatile", temperature=0.2).choices[0].message.content
            else: groq_research_report = "N/A"
        except: groq_research_report = "Groq Error"
            
        # 2. Extract Web News Insight
        cohere_report = "N/A"
        if live_news_text and "ওয়েব সার্চে" not in live_news_text:
            try: cohere_report = co_client.chat(model="command-r", message=f"Extract catalysts from: {live_news_text}").text
            except: cohere_report = "Cohere Error"

        ai_sentiment_report = get_ai_sentiment(live_news_text) if live_news_text else "N/A"
        dt = "Provide a HIGHLY DETAILED, comprehensive, step-by-step institutional report." if st.session_state.ai_detail == "Detailed" else "Provide a highly accurate but CONCISE bullet-point summary."

        # 3. STRICT ISOLATION PROMPTS
        if custom_sys:
            gemini_sys = custom_sys
        else:
            if "Tech" in task_type:
                specific_role = "You are a top-tier CMT (Chartered Market Technician). Analyze the provided technical data with institutional precision. Focus deeply on Price Action, Liquidity Zones, Volume Anomalies, RSI/MACD divergence, and Support/Resistance. CRITICAL RULE: Strictly DO NOT mention fundamentals, P/E, or debt. Provide an advanced, error-free technical analysis only."
            elif "Fundamentals" in task_type:
                specific_role = "You are an elite CFA (Chartered Financial Analyst). Perform a deep forensic analysis of the provided financial metrics. Evaluate valuation multiples, profitability margins, debt sustainability, and promoter trust. Identify hidden red flags. CRITICAL RULE: Strictly avoid technical analysis or candlestick talk. Provide a comprehensive intrinsic value assessment."
            elif "News" in task_type or "Sentiment" in task_type:
                specific_role = "You are a Senior Macro & Sentiment Analyst. Synthesize the provided news to extract hidden market narratives, institutional bias, and catalyst impact duration. Correlate macro data with the stock. Provide a detailed, forward-looking sentiment score."
            elif "Strategy" in task_type:
                specific_role = "You are the Ultimate Master Trading Strategist & Quant. You must deeply AGGREGATE all provided dimensions: Technicals, Fundamentals, and News/Macro. Formulate a highly precise trading setup. You MUST explicitly provide: 1. Exact Entry Zones, 2. Strict Stop-Loss, 3. Multiple Take-Profit Targets, 4. Risk-Reward Ratio (R:R), and 5. Detailed confluence reasoning."
            else:
                specific_role = "You are an elite Institutional Hedge Fund Manager."

            gemini_sys = f"""{specific_role}
            CRITICAL: Respond STRICTLY in {st.session_state.ai_language}.
            Your trading style is {st.session_state.ai_style}. Tailor your tone and risk advice to match a {st.session_state.ai_style} approach.
            {dt}
            IMPORTANT: Use HTML for headings: <h3 style='color:#81c995;'>Bullish</h3>, <h3 style='color:#f28b82;'>Bearish</h3>, <h3 style='color:#ffa726;'>Neutral/Info</h3>. No Markdown ###. Highlight critical numbers and data clearly."""

        final_prompt = f"Quant Data:\\n{groq_research_report}\\n\\nWeb Data:\\n{live_news_text}\\n\\nSentiment:\\n{ai_sentiment_report}\\n\\nMacro: {macro_data}%\\n\\nTask: {task_type}. User Input: {raw_prompt}"
        
        try:
            model = genai.GenerativeModel(model_name="gemini-2.5-flash", system_instruction=gemini_sys)
            return model.generate_content(final_prompt).text
        except:
            model = genai.GenerativeModel(model_name="gemini-2.0-flash", system_instruction=gemini_sys)
            return model.generate_content(final_prompt).text
            
    except Exception as e: return f"⚠️ System Error: {str(e)}"

# ==========================================
# 6. UI COMPONENTS RENDERING
# ==========================================
def render_integrated_ai_message(text_content, audio_bytes=None, placeholder=None):
    audio_html = ""
    if audio_bytes:
        b64 = base64.b64encode(audio_bytes).decode('utf-8')
        autoplay = "autoplay" if st.session_state.audio_autoplay else ""
        audio_html = f"<div style='display:flex; justify-content:flex-end; margin-top:8px; margin-bottom:12px;'><audio controls {autoplay} style='height: 40px; width: 260px; outline: none; border-radius: 20px;'><source src='data:audio/mpeg;base64,{b64}' type='audio/mpeg'></audio></div>"

    anim_text = text_content
    if st.session_state.anim_enabled:
        anim_text = re.sub(r'(🚀|📈|🔥|🟢|💡|🏆|💰|🏛️|🏢|⚡|💼|🌍|📌|⚖️|👥|✨|🏠|🖥️|🧹)', r"<span class='a-float'>\g<1></span>", anim_text)
        anim_text = re.sub(r'(⚠️|🚨|📉|🔴|🐻|🔻|🔑|📓|🎯)', r"<span class='a-pulse'>\g<1></span>", anim_text)
        anim_text = re.sub(r'(⏳|🔄|⚙️)', r"<span class='a-spin'>\g<1></span>", anim_text)
        anim_text = re.sub(r'(📰|🔎|🕯️|📊|📅|🔊)', r"<span class='a-shake'>\g<1></span>", anim_text)

    css = "<style>.ai-box h3 {font-weight:500 !important; margin-top:20px !important; margin-bottom:10px !important; font-size:18px !important;} .ai-box p, .ai-box li {color:#e8eaed !important; font-size:14px !important; line-height:1.6 !important;}</style>"
    html = f"{css}<div class='ai-box' style='background-color:#1e1e1e; border-radius:24px 24px 24px 4px; border:1px solid #3c4043; padding:24px; margin-top:8px; max-height:500px; overflow-y:auto;'>{anim_text}</div>{audio_html}"
    (placeholder or st).markdown(html, unsafe_allow_html=True)

def render_user_message(text_content):
    st.markdown(f"<div style='display:flex; justify-content:flex-end; margin-bottom:16px;'><div style='background-color:#303134; color:#e8eaed; padding:12px 20px; border-radius:24px 24px 4px 24px; font-size:14px;'>{text_content}</div></div>", unsafe_allow_html=True)

# ==========================================
# 7. CSS ANIMATION ENGINE & STYLING
# ==========================================
st.markdown(f"""
<style>
@keyframes anim-float {{ 0% {{ transform: translateY(0px); }} 50% {{ transform: translateY(-4px); }} 100% {{ transform: translateY(0px); }} }}
@keyframes anim-pulse {{ 0% {{ transform: scale(1); }} 50% {{ transform: scale(1.2); }} 100% {{ transform: scale(1); }} }}
@keyframes anim-shake {{ 0%, 100% {{ transform: rotate(0deg); }} 25% {{ transform: rotate(15deg); }} 75% {{ transform: rotate(-15deg); }} }}
@keyframes anim-spin {{ 0% {{ transform: rotate(0deg); }} 100% {{ transform: rotate(360deg); }} }}
@keyframes anim-glow {{ 0% {{ text-shadow: 0 0 5px {st.session_state.accent_color}, 0 0 10px {st.session_state.accent_color}; opacity: 1; }} 50% {{ text-shadow: 0 0 20px {st.session_state.accent_color}, 0 0 30px {st.session_state.accent_color}; opacity: 0.5; }} 100% {{ text-shadow: 0 0 5px {st.session_state.accent_color}, 0 0 10px {st.session_state.accent_color}; opacity: 1; }} }}
.a-float {{ display: inline-block; animation: anim-float 2.5s infinite ease-in-out; }}
.a-pulse {{ display: inline-block; animation: anim-pulse 1.5s infinite ease-in-out; }}
.a-shake {{ display: inline-block; animation: anim-shake 2.5s infinite ease-in-out; }}
.a-spin {{ display: inline-block; animation: anim-spin 4s infinite linear; }}
.a-glow {{ display: inline-block; animation: anim-glow 1.5s infinite ease-in-out; color: {st.session_state.accent_color}; }}
header[data-testid="stHeader"] {{ background-color: transparent !important; }}
.block-container {{ padding-top: 2rem !important; padding-bottom: 3rem !important; max-width: 900px; }}
div[data-testid="stTabs"] > div:first-child {{ background-color: #000000 !important; border-bottom: 1px solid #3c4043 !important; position: sticky !important; top: 0px !important; z-index: 9999 !important; }}
button[data-baseweb="tab"] {{ color: #9aa0a6 !important; }}
button[data-baseweb="tab"][aria-selected="true"] {{ color: {st.session_state.accent_color} !important; border-bottom-color: {st.session_state.accent_color} !important;}}
div[data-testid="stButton"] > button {{ background-color: transparent !important; border: 1px solid #5f6368 !important; border-radius: 24px !important; color: #e8eaed !important; font-weight: 500 !important; padding: 6px 12px !important; transition: 0.2s ease;}}
div[data-testid="stButton"] > button:hover {{ background-color: #303134 !important; border-color: {st.session_state.accent_color} !important; }}
div[data-testid="stTextInput"] > div {{ background-color: #202124 !important; border-radius: 32px !important; border: 1px solid #5f6368 !important; padding: 4px 12px !important; }}
div[data-testid="stTextInput"] input {{ background-color: transparent !important; color: #e8eaed !important; border: none !important; box-shadow: none !important; }}
div[data-testid="stChatInput"] {{ background-color: #000000 !important; padding-bottom: 20px !important;}}
div[data-testid="stChatInput"] > div {{ background-color: #202124 !important; border-radius: 32px !important; border: 1px solid #5f6368 !important; padding: 4px 12px !important; }}
div[data-testid="stChatInput"] textarea {{ background-color: transparent !important; color: #e8eaed !important; border: none !important; }}
div[data-testid="stChatInput"] textarea:focus {{ box-shadow: none !important; }}
div[data-testid="stChatMessage"] {{ display: none !important; }}
section[data-testid="stSidebar"] {{ background-color: #000000 !important; border-right: 1px solid #3c4043 !important; }}
</style>
""", unsafe_allow_html=True)

# ==========================================
# 8. SIDEBAR NAVIGATION
# ==========================================
with st.sidebar:
    a_sp = "a-spin" if st.session_state.anim_enabled else ""
    st.markdown(f"<h3 style='color: #ffffff; font-weight: 500; font-size: 18px; margin-bottom: 20px;'><span class='{a_sp}'>🌐</span> PRO Navigation</h3>", unsafe_allow_html=True)
    if st.button("🏠 Main Dashboard", use_container_width=True): st.session_state.current_page = "Dashboard"; st.rerun()
    if st.button("📌 My Watchlist", use_container_width=True): st.session_state.current_page = "Watchlist"; st.rerun()
    if st.button("🌍 Global Market", use_container_width=True): st.session_state.current_page = "Market"; st.rerun()
    if st.button("🔥 Sector & Macro", use_container_width=True): st.session_state.current_page = "Macro"; st.rerun()
    if st.button("🔎 AI Stock Screener", use_container_width=True): st.session_state.current_page = "Screener"; st.rerun()
    if st.button("📈 Options & F&O", use_container_width=True): st.session_state.current_page = "Options"; st.rerun()
    if st.button("🐳 Whales & IPOs", use_container_width=True): st.session_state.current_page = "Whales"; st.rerun()
    if st.button("📓 Journal & Risk Calc", use_container_width=True): st.session_state.current_page = "Journal"; st.rerun()
    if st.button("⚡ Advanced Tools", use_container_width=True): st.session_state.current_page = "Advanced Tools"; st.rerun()
    if st.button("🧠 AI Mentor & Chat", use_container_width=True): st.session_state.current_page = "Mentor"; st.rerun()
    if st.button("🔔 Custom Alerts", use_container_width=True): st.session_state.current_page = "Alerts"; st.rerun()
    st.markdown("<br><br><br>", unsafe_allow_html=True)
    if st.button("⚙️ App Settings", use_container_width=True): st.session_state.current_page = "Settings"; st.rerun()


# ==========================================
# PAGE: APP SETTINGS
# ==========================================
if st.session_state.current_page == "Settings":
    st.markdown(f"<h2 style='color: {st.session_state.accent_color}; font-weight: 600;'><span class='{'a-spin' if st.session_state.anim_enabled else ''}'>⚙️</span> READYMADE PRO Settings</h2>", unsafe_allow_html=True)
    st.markdown("---")
    col_s1, col_s2 = st.columns(2)
    with col_s1:
        st.markdown(f"### 🎨 UI & Theme")
        st.session_state.accent_color = st.color_picker("Theme Accent Color", value=st.session_state.accent_color)
        tf_opts = ["1 Day Data (5m Candles)", "5 Days Data (15m Candles)", "1 Month Data (1h Candles)", "1 Year Data (1d Candles)"]
        st.session_state.default_chart = st.selectbox("Default Chart View", tf_opts, index=tf_opts.index(st.session_state.default_chart))
        st.session_state.refresh_speed = st.selectbox("Auto-Refresh Speed", [10, 30, 60, 0], index=[10, 30, 60, 0].index(st.session_state.refresh_speed))
        st.session_state.anim_enabled = st.toggle("Enable Emoji Animations", value=st.session_state.anim_enabled)
        st.session_state.alert_sound = st.toggle("Enable Notifications", value=st.session_state.alert_sound)

    with col_s2:
        st.markdown(f"### 🤖 AI Brain & Audio")
        st.session_state.ai_language = st.selectbox("AI Output Language", ["Bengali", "English", "Hindi"], index=["Bengali", "English", "Hindi"].index(st.session_state.ai_language))
        st.session_state.ai_style = st.selectbox("Trading Style", ["Aggressive", "Balanced", "Conservative"], index=["Aggressive", "Balanced", "Conservative"].index(st.session_state.ai_style))
        st.session_state.ai_detail = st.radio("AI Report Detail", ["Concise", "Detailed"], index=["Concise", "Detailed"].index(st.session_state.ai_detail))
        st.session_state.audio_autoplay = st.toggle("Audio Autoplay", value=st.session_state.audio_autoplay)
        st.session_state.audio_voice = st.selectbox("Voice", ["Female (Tanishaa)", "Male (Bashkar)"], index=["Female (Tanishaa)", "Male (Bashkar)"].index(st.session_state.audio_voice))

    st.markdown("---")
    if st.button("🗑️ Factory Reset (Clear All App Data)", use_container_width=True):
        st.session_state.tech_history = []; st.session_state.chat_history = []; st.session_state.news_history = []
        st.session_state.fund_history = []; st.session_state.journal = []; st.session_state.watchlist = []
        st.session_state.mentor_history = []; st.session_state.custom_alerts = []
        st.toast("✅ System factory reset completed!"); st.rerun()

# ==========================================
# PAGE: SECTOR & MACRO
# ==========================================
elif st.session_state.current_page == "Macro":
    st.markdown(f"<h2 style='color: {st.session_state.accent_color}; font-weight: 500;'><span class='{'a-pulse' if st.session_state.anim_enabled else ''}'>🔥</span> Sector Heatmap & Macro</h2>", unsafe_allow_html=True)
    tab_heat, tab_eco = st.tabs(["🔥 Sector Heatmap", "📅 Economic Calendar"])
    with tab_heat:
        if st.button("Refresh Live Sectors"):
            with st.spinner("Scanning NSE Sectors..."):
                sectors = {"Banking (^NSEBANK)": "^NSEBANK", "IT (^CNXIT)": "^CNXIT", "Auto (^CNXAUTO)": "^CNXAUTO", "FMCG (^CNXFMCG)": "^CNXFMCG", "Pharma (^CNXPHARMA)": "^CNXPHARMA", "Metal (^CNXMETAL)": "^CNXMETAL"}
                html_out = "<div style='display:flex; flex-wrap:wrap; gap:10px;'>"
                for name, tk in sectors.items():
                    try:
                        df = yf.Ticker(tk).history(period="2d")
                        if len(df) >= 2:
                            pct_chg = ((df['Close'].iloc[-1] - df['Close'].iloc[-2]) / df['Close'].iloc[-2]) * 100
                            bg = "#1e4620" if pct_chg > 0 else "#4a1915"
                            txt_c = "#81c995" if pct_chg > 0 else "#f28b82"
                            sign = "+" if pct_chg > 0 else ""
                            html_out += f"<div style='flex:1; min-width:150px; background-color:{bg}; padding:20px; border-radius:8px; text-align:center;'><p style='margin:0; color:#fff; font-size:12px;'>{name}</p><h3 style='margin:5px 0 0 0; color:{txt_c};'>{sign}{pct_chg:.2f}%</h3></div>"
                    except: pass
                html_out += "</div>"
                st.markdown(html_out, unsafe_allow_html=True)
    with tab_eco:
        if st.button("Fetch India Macro Events"):
            with st.spinner("Gathering RBI & Macro events..."):
                res = get_live_web_data("Upcoming RBI monetary policy meetings and Indian economic calendar events this week")
                ai_res = generate_multi_agent_response("Summarize upcoming Indian economic events clearly.", "Macro Calendar", res, get_fred_macro_data())
                render_integrated_ai_message(ai_res, text_to_audio(ai_res, st.session_state.audio_rate, st.session_state.audio_voice))

# ==========================================
# PAGE: WHALES & IPO
# ==========================================
elif st.session_state.current_page == "Whales":
    st.markdown(f"<h2 style='color: {st.session_state.accent_color}; font-weight: 500;'><span class='{'a-float' if st.session_state.anim_enabled else ''}'>🐳</span> Whales & IPO Tracker</h2>", unsafe_allow_html=True)
    tab_bulk, tab_ipo = st.tabs(["🐳 Bulk & Block Deals", "🚀 Upcoming IPOs"])
    with tab_bulk:
        if st.button("Scan Institutional Trades"):
            with st.spinner("Tracking DII/FII Whales..."):
                res = get_live_web_data("Latest NSE India bulk deals and block deals today latest news")
                ai_res = generate_multi_agent_response("Analyze recent bulk deals and what they mean for retail investors.", "Whale Tracker", res, "")
                render_integrated_ai_message(ai_res, text_to_audio(ai_res, st.session_state.audio_rate, st.session_state.audio_voice))
    with tab_ipo:
        if st.button("Find New IPOs & GMP"):
            with st.spinner("Fetching IPO Data..."):
                res = get_live_web_data("Upcoming IPOs in India this week with latest GMP grey market premium")
                ai_res = generate_multi_agent_response("Provide a list of upcoming Indian IPOs and their current GMP.", "IPO Tracker", res, "")
                render_integrated_ai_message(ai_res, text_to_audio(ai_res, st.session_state.audio_rate, st.session_state.audio_voice))

# ==========================================
# PAGE: AI MENTOR & CHAT
# ==========================================
elif st.session_state.current_page == "Mentor":
    st.markdown(f"<h2 style='color: {st.session_state.accent_color}; font-weight: 500;'><span class='{'a-shake' if st.session_state.anim_enabled else ''}'>🧠</span> AI Trading Mentor</h2>", unsafe_allow_html=True)
    st.info("💡 Ask anything about Trading Psychology, Candlestick Patterns, or General Market Rules.")
    
    for chat in st.session_state.mentor_history:
        if chat["role"] == "ai": render_integrated_ai_message(chat["content"], chat.get("audio"))
        else: render_user_message(chat["content"])
        
    if prompt_in := st.chat_input("E.g. What is the psychology behind a Bullish Engulfing pattern?"):
        st.session_state.mentor_history.append({"role": "user", "content": prompt_in})
        render_user_message(prompt_in)
        
        sys_p = f"You are an elite Trading Psychology Coach and Mentor. Your name is 'READYMADE AI AGENT'. You MUST strictly introduce yourself as READYMADE AI AGENT when asked for your name. Teach trading psychology and concepts simply. Respond in {st.session_state.ai_language}."
        
        with st.spinner("⏳ READYMADE AI AGENT is typing..."):
            res = generate_multi_agent_response(prompt_in, "Mentor Chat", "", "", custom_sys=sys_p)
            aud = text_to_audio(res, st.session_state.audio_rate, st.session_state.audio_voice)
            st.session_state.mentor_history.append({"role": "ai", "content": res, "audio": aud})
            st.rerun()

# ==========================================
# PAGE: CUSTOM ALERTS
# ==========================================
elif st.session_state.current_page == "Alerts":
    st.markdown(f"<h2 style='color: {st.session_state.accent_color}; font-weight: 500;'><span class='{'a-pulse' if st.session_state.anim_enabled else ''}'>🔔</span> Custom Stock Alerts</h2>", unsafe_allow_html=True)
    with st.expander("➕ Set New Alert", expanded=True):
        c1, c2, c3 = st.columns(3)
        with c1: a_sym = st.text_input("Symbol (e.g. TCS.NS)")
        with c2: a_cond = st.selectbox("Condition", ["Crosses Above", "Drops Below"])
        with c3: a_prc = st.text_input("Price (₹)")
        if st.button("Save Alert"):
            if a_sym and a_prc.replace('.','',1).isdigit():
                st.session_state.custom_alerts.append({"Symbol": a_sym.upper(), "Condition": a_cond, "Price": float(a_prc)})
                st.success("Alert Saved!"); st.rerun()
                
    st.markdown("### Active Alerts")
    if st.session_state.custom_alerts:
        for i, alt in enumerate(st.session_state.custom_alerts):
            st.markdown(f"<div style='background-color:#1e1e1e; padding:15px; border-left:4px solid {st.session_state.accent_color}; margin-bottom:10px; border-radius:8px;'><b>{alt['Symbol']}</b> {alt['Condition']} ₹{alt['Price']}</div>", unsafe_allow_html=True)
        if st.button("Clear All Alerts"): st.session_state.custom_alerts = []; st.rerun()
    else: st.info("No active alerts.")

# ==========================================
# PAGE: LIVE PORTFOLIO & JOURNAL
# ==========================================
elif st.session_state.current_page == "Journal":
    st.markdown(f"<h2 style='color: {st.session_state.accent_color}; font-weight: 500;'><span class='{'a-float' if st.session_state.anim_enabled else ''}'>💼</span> Trading Journal & Risk Calc</h2>", unsafe_allow_html=True)
    
    j_tab, r_tab = st.tabs(["📓 Trading Journal", "📊 Advance Risk Calculator"])
    
    with j_tab:
        with st.expander("➕ Add New Trade Entry"):
            jsym = st.text_input("Stock Symbol", value=st.session_state.current_stock)
            jtype = st.selectbox("Trade Type", ["Delivery (Buy)", "Intraday (Buy)", "Intraday (Sell / Short)"]) 
            jprice = st.text_input("Entry Price (₹)")
            
            sugg_qty = 0
            if jprice and jprice.replace('.','',1).isdigit():
                p_val = float(jprice)
                st_sl = p_val - (p_val * (st.session_state.sl_pct / 100)) if "Buy" in jtype else p_val + (p_val * (st.session_state.sl_pct / 100))
                st_tgt = p_val + (p_val * (st.session_state.tgt_pct / 100)) if "Buy" in jtype else p_val - (p_val * (st.session_state.tgt_pct / 100))
                risk_per_share = abs(p_val - st_sl)
                max_risk_amt = st.session_state.capital * (st.session_state.risk_pct / 100)
                if risk_per_share > 0: sugg_qty = int(max_risk_amt / risk_per_share)
                st.info(f"💡 **AI Suggestion:** Target = ₹{st_tgt:.2f}, SL = ₹{st_sl:.2f} | 🛒 **Suggested Qty:** {sugg_qty} shares")

            jqty = st.text_input("Quantity", value=str(sugg_qty) if sugg_qty > 0 else "")

            if st.button("Save Trade"):
                if jsym and jprice and jqty:
                    st.session_state.journal.append({"Symbol": jsym.upper(), "Type": jtype, "Price": float(jprice), "Qty": int(jqty)})
                    trigger_alert("Trade Saved"); st.rerun()
                    
        if st.session_state.journal:
            total_inv, total_pnl = 0, 0
            st.markdown("<br><h4 style='color:#e8eaed;'>Live Open Positions:</h4>", unsafe_allow_html=True)
            for idx, trade in enumerate(reversed(st.session_state.journal)):
                sym, qty, buy_price, ttype = trade['Symbol'], trade['Qty'], trade['Price'], trade['Type']
                invested = buy_price * qty
                total_inv += invested
                live_p = get_live_price_only(sym)
                if live_p == 0.0: live_p = buy_price
                pnl = (buy_price - live_p) * qty if "Sell" in ttype else (live_p - buy_price) * qty
                total_pnl += pnl
                pnl_pct = (pnl / invested) * 100 if invested > 0 else 0
                col = st.session_state.accent_color if pnl >= 0 else '#f28b82'
                sg = '+' if pnl >= 0 else ''
                st.markdown(f"<div style='background-color:#1e1e1e; padding:15px; border-radius:8px; border-left:4px solid {col}; margin-bottom:10px; display:flex; justify-content:space-between;'><div><h4 style='margin:0; color:#fff;'>{sym} <span style='font-size:12px; color:#9aa0a6;'>Qty: {qty} ({ttype})</span></h4><p style='margin:5px 0 0 0; color:#9aa0a6;'>Entry: ₹{buy_price} | Live: ₹{live_p:.2f}</p></div><div style='text-align:right;'><h4 style='margin:0; color:{col};'>{sg}₹{pnl:.2f}</h4><p style='margin:2px 0 0 0; color:{col};'>{sg}{pnl_pct:.2f}%</p></div></div>", unsafe_allow_html=True)
                
            tot_pct = (total_pnl / total_inv) * 100 if total_inv > 0 else 0
            tot_col = st.session_state.accent_color if total_pnl >= 0 else '#f28b82'
            tot_sg = '+' if total_pnl >= 0 else ''
            st.markdown(f"<div style='background-color:#000; border: 1px solid #3c4043; padding:20px; border-radius:12px; margin-top:20px;'><p style='margin:0; color:#9aa0a6;'>TOTAL LIVE P&L</p><h2 style='margin:5px 0; color:{tot_col};'>{tot_sg}₹{total_pnl:.2f} ({tot_sg}{tot_pct:.2f}%)</h2><p style='margin:0; color:#9aa0a6;'>Invested: ₹{total_inv:.2f}</p></div>", unsafe_allow_html=True)
            if st.button("Clear All Positions"): st.session_state.journal = []; st.rerun()

    with r_tab:
        st.markdown("### 📊 Custom Position Sizer")
        rc1, rc2 = st.columns(2)
        with rc1: 
            r_cap = st.number_input("Account Size (₹)", value=float(st.session_state.capital), key="rcap")
            r_risk = st.number_input("Risk % per trade", value=float(st.session_state.risk_pct), key="rrisk")
        with rc2:
            r_ent = st.number_input("Entry Price (₹)", value=1000.0)
            r_sl = st.number_input("Stop Loss Price (₹)", value=980.0)
            
        if r_ent > 0 and r_sl > 0 and r_ent != r_sl:
            max_loss_amt = r_cap * (r_risk / 100)
            risk_per_sh = abs(r_ent - r_sl)
            qty = int(max_loss_amt / risk_per_sh) if risk_per_sh > 0 else 0
            req_cap = qty * r_ent
            st.success(f"**Max Allowed Loss:** ₹{max_loss_amt:.2f} \\n\\n**Optimal Quantity:** {qty} Shares \\n\\n**Capital Required:** ₹{req_cap:.2f}")

# ==========================================
# PAGE: WATCHLIST
# ==========================================
elif st.session_state.current_page == "Watchlist":
    st.markdown(f"<h2 style='color: #ffffff; font-weight: 500; border-bottom: 1px solid #3c4043; padding-bottom: 10px;'><span class='{'a-pulse' if st.session_state.anim_enabled else ''}'>📌</span> My Watchlist</h2>", unsafe_allow_html=True)
    new_wl_stock = st.text_input("Add to Watchlist (e.g. TCS.NS)", label_visibility="collapsed", placeholder="Enter Symbol")
    if st.button("Add Stock"):
        if new_wl_stock and new_wl_stock.upper() not in st.session_state.watchlist:
            st.session_state.watchlist.append(new_wl_stock.upper())
            st.rerun()
    if st.session_state.watchlist:
        st.markdown("<br>", unsafe_allow_html=True)
        for sym in st.session_state.watchlist:
            try:
                info, hist, _ = get_stock_data(sym)
                if not hist.empty:
                    c = float(info.get('currentPrice', hist['Close'].iloc[-1]))
                    p = hist['Close'].iloc[-2] if len(hist)>1 else c
                    diff = c - p
                    col = st.session_state.accent_color if diff > 0 else '#f28b82'
                    sg = '+' if diff > 0 else ''
                    html_wl = f"<div style='background-color:#1e1e1e; padding:15px; border-radius:8px; border-left:4px solid {col}; margin-bottom:10px; display:flex; justify-content:space-between;'><h4 style='margin:0; color:#fff;'>{sym}</h4><h4 style='margin:0; color:{col};'>₹{c:.2f} ({sg}{diff:.2f})</h4></div>"
                    st.markdown(html_wl, unsafe_allow_html=True)
            except: pass
        if st.button("Clear Watchlist"): st.session_state.watchlist = []; st.rerun()
    else: st.info("Your watchlist is empty. Add a stock to track it here.")

# ==========================================
# PAGE: MARKET OVERVIEW
# ==========================================
elif st.session_state.current_page == "Market":
    st.markdown(f"<h2 style='color: #ffffff; font-weight: 500; border-bottom: 1px solid #3c4043; padding-bottom: 10px;'><span class='{'a-spin' if st.session_state.anim_enabled else ''}'>🌍</span> Global Market & Commodities</h2>", unsafe_allow_html=True)
    with st.spinner("Fetching global market cues..."):
        indices = {"🇮🇳 NIFTY 50": "^NSEI", "🇮🇳 SENSEX": "^BSESN", "🇺🇸 Dow Jones (US)": "^DJI", "🇺🇸 NASDAQ (US)": "^IXIC", "🥇 Gold (COMEX)": "GC=F", "💵 USD to INR": "INR=X"}
        for name, tk in indices.items():
            try:
                dt = yf.Ticker(tk).history(period="5d")
                if not dt.empty:
                    cr = dt['Close'].iloc[-1]
                    pr = dt['Close'].iloc[-2]
                    df = cr - pr
                    pct = (df/pr)*100
                    cl = st.session_state.accent_color if df > 0 else '#f28b82'
                    s = '+' if df > 0 else ''
                    val_str = f"${cr:.2f}" if "Gold" in name else f"₹{cr:.2f}" if "USD" in name else f"{cr:.2f}"
                    html_idx = f"<div style='background-color:#1e1e1e; padding:15px; border-radius:8px; border:1px solid #3c4043; margin-bottom:10px;'><p style='margin:0; color:#9aa0a6; font-size:13px;'>{name}</p><h3 style='margin:5px 0; color:#fff;'>{val_str} <span style='font-size:14px; color:{cl};'>({s}{pct:.2f}%)</span></h3></div>"
                    st.markdown(html_idx, unsafe_allow_html=True)
            except: pass

# ==========================================
# PAGE: AI STOCK SCREENER
# ==========================================
elif st.session_state.current_page == "Screener":
    st.markdown(f"<h2 style='color: #ffffff; font-weight: 500; border-bottom: 1px solid #3c4043; padding-bottom: 10px;'><span class='{'a-shake' if st.session_state.anim_enabled else ''}'>🔎</span> AI Stock Screener</h2>", unsafe_allow_html=True)
    st.info("Demo Mode: Scanning Top 5 NIFTY Stocks for Bullish Patterns")
    if st.button("Run Quick Scan"):
        with st.spinner("Scanning RELIANCE, TCS, HDFCBANK, INFY, SBI..."):
            test_stocks = ["RELIANCE.NS", "TCS.NS", "HDFCBANK.NS", "INFY.NS", "SBIN.NS"]
            for ts in test_stocks:
                _, df, _ = get_stock_data(ts)
                pat = detect_candlestick_patterns(df)
                c = st.session_state.accent_color if "Bullish" in pat else '#e8eaed'
                html_sc = f"<div style='background-color:#1e1e1e; padding:10px 15px; border-radius:8px; border-left:4px solid {c}; margin-bottom:10px;'><b>{ts}</b>: <span style='color:{c};'>{pat}</span></div>"
                st.markdown(html_sc, unsafe_allow_html=True)

# ==========================================
# PAGE: OPTIONS & F&O
# ==========================================
elif st.session_state.current_page == "Options":
    st.markdown(f"<h2 style='color: #ffffff; font-weight: 500; border-bottom: 1px solid #3c4043; padding-bottom: 10px;'><span class='{'a-float' if st.session_state.anim_enabled else ''}'>📈</span> Options & F&O Data</h2>", unsafe_allow_html=True)
    opt_tk = st.text_input("Enter F&O Stock (e.g. RELIANCE.NS)", value=st.session_state.current_stock)
    if st.button("Fetch Options Dates"):
        if opt_tk:
            try:
                tk_obj = yf.Ticker(opt_tk.upper())
                dates = tk_obj.options
                if dates:
                    st.success(f"Available Expiry Dates for {opt_tk.upper()}:")
                    for d in dates[:5]: st.write(f"- {d}")
                    st.info("Full Option Chain Greeks (OI, PCR) require premium API connection.")
                else: st.warning("No options data available for this symbol.")
            except: st.error("Error fetching options data.")

# ==========================================
# PAGE: ADVANCED TOOLS
# ==========================================
elif st.session_state.current_page == "Advanced Tools":
    st.markdown(f"<h2 style='color: #ffffff; font-weight: 500; border-bottom: 1px solid #3c4043; padding-bottom: 10px;'><span class='{'a-pulse' if st.session_state.anim_enabled else ''}'>⚡</span> Advanced AI Tools</h2>", unsafe_allow_html=True)
    at_tab1, at_tab2, at_tab3 = st.tabs(["⚖️ Peer Comparison", "⏳ AI Backtesting", "📊 Momentum Alert"])
    with at_tab1:
        st.markdown(f"<h4 style='color: #e8eaed; font-size: 15px; margin-top: 15px;'><span class='{'a-shake' if st.session_state.anim_enabled else ''}'>⚖️</span> Compare Two Stocks</h4>", unsafe_allow_html=True)
        c1, c2 = st.columns(2)
        with c1: main_stk = st.text_input("Main Stock (e.g. INFY.NS)", value=st.session_state.current_stock)
        with c2: comp_stk = st.text_input("Competitor Stock (e.g. TCS.NS)")
        if st.button("Run Comparison Analysis"):
            if main_stk and comp_stk:
                with st.spinner("Fetching data and running AI comparison..."):
                    try:
                        i1, _, _ = get_stock_data(main_stk.upper())
                        i2, _, _ = get_stock_data(comp_stk.upper())
                        prompt = f"Stock 1: {main_stk.upper()} (Price: {i1.get('currentPrice')}, PE: {i1.get('trailingPE')}, Cap: {i1.get('marketCap')}). Stock 2: {comp_stk.upper()} (Price: {i2.get('currentPrice')}, PE: {i2.get('trailingPE')}, Cap: {i2.get('marketCap')})."
                        res_text = generate_multi_agent_response(prompt, "Peer Comparison", "", get_fred_macro_data())
                        render_integrated_ai_message(res_text, text_to_audio(res_text, st.session_state.audio_rate, st.session_state.audio_voice))
                    except Exception as e: st.error("Error generating response.")
            else: st.warning("Please enter both stock symbols.")
    with at_tab2:
        st.markdown(f"<h4 style='color: #e8eaed; font-size: 15px; margin-top: 15px;'><span class='{'a-spin' if st.session_state.anim_enabled else ''}'>⏳</span> Simulate 1-Year Swing Trades</h4>", unsafe_allow_html=True)
        bt_stk = st.text_input("Stock Symbol for Backtest (e.g. RELIANCE.NS)", value=st.session_state.current_stock)
        if st.button("Run AI Backtest"):
            if bt_stk:
                with st.spinner("Analyzing historical 52W data..."):
                    try:
                        i, _, _ = get_stock_data(bt_stk.upper())
                        prompt = f"Stock: {bt_stk.upper()}. 52W High: {i.get('fiftyTwoWeekHigh')}, 52W Low: {i.get('fiftyTwoWeekLow')}, Current: {i.get('currentPrice')}."
                        res_text = generate_multi_agent_response(prompt, "Backtest", "", get_fred_macro_data())
                        render_integrated_ai_message(res_text, text_to_audio(res_text, st.session_state.audio_rate, st.session_state.audio_voice))
                    except Exception as e: st.error("Error generating response.")
            else: st.warning("Please enter a stock symbol.")
    with at_tab3:
        st.markdown(f"<h4 style='color: #e8eaed; font-size: 15px; margin-top: 15px;'><span class='{'a-float' if st.session_state.anim_enabled else ''}'>🐋</span> Detect Whale Activity & Volume Shocks</h4>", unsafe_allow_html=True)
        vol_stk = st.text_input("Stock Symbol for Volume Scan (e.g. ZOMATO.NS)", value=st.session_state.current_stock)
        if st.button("Scan Institutional Volume"):
            if vol_stk:
                with st.spinner("Scanning volume patterns..."):
                    try:
                        _, h, _ = get_stock_data(vol_stk.upper())
                        vol_today = h['Volume'].iloc[-1] if not h.empty else 0
                        avg_vol = h['Volume'].mean() if not h.empty else 1
                        prompt = f"Stock: {vol_stk.upper()}. Current Volume: {vol_today}. 1-Year Avg Volume: {avg_vol}."
                        res_text = generate_multi_agent_response(prompt, "Volume Shock", "", get_fred_macro_data())
                        render_integrated_ai_message(res_text, text_to_audio(res_text, st.session_state.audio_rate, st.session_state.audio_voice))
                    except Exception as e: st.error("Error generating response.")
            else: st.warning("Please enter a stock symbol.")

# ==========================================
# PAGE: MAIN DASHBOARD (CORE TERMINAL)
# ==========================================
elif st.session_state.current_page == "Dashboard":

    if not st.session_state.current_stock:
        st.markdown("<br><br><br>", unsafe_allow_html=True)
        anim_float_class = "a-float" if st.session_state.anim_enabled else ""
        st.markdown(f"<h1 style='text-align: center; color: #ffffff; font-weight: 600; font-size: 40px; margin-bottom: 5px; letter-spacing: 1px;'><span class='{anim_float_class}'>READYMADE</span> <span style='color: {st.session_state.accent_color};'>PRO</span></h1>", unsafe_allow_html=True)
        st.markdown("<p style='text-align: center; color: #9aa0a6; font-size: 14px; margin-bottom: 30px;'>The Ultimate AI-Powered Financial Terminal</p>", unsafe_allow_html=True)

        col1, col2, col3 = st.columns([1, 6, 1])
        with col2:
            search_input = st.text_input("Search", placeholder="🔍 Search Stock (e.g. RELIANCE.NS)...", label_visibility="collapsed")
            sub_c1, sub_c2, sub_c3 = st.columns([1, 2, 1])
            with sub_c2:
                if st.button("Enter 🔍", use_container_width=True):
                    if search_input: 
                        st.session_state.current_stock = search_input.upper()
                        st.rerun()

    else:
        has_active_chat = len(st.session_state.chat_history) > 0 or len(st.session_state.tech_history) > 0 or len(st.session_state.news_history) > 0 or len(st.session_state.fund_history) > 0
        ist = pytz.timezone('Asia/Kolkata')
        now = datetime.datetime.now(ist)
        is_market_open = False
        if now.weekday() < 5:  
            start = now.replace(hour=9, minute=15, second=0, microsecond=0)
            end = now.replace(hour=15, minute=30, second=0, microsecond=0)
            if start <= now <= end: is_market_open = True
        
        if is_market_open:
            if not has_active_chat and st.session_state.refresh_speed > 0: st_autorefresh(interval=st.session_state.refresh_speed * 1000, limit=None, key="live_refresh")
            if st.session_state.refresh_speed > 0:
                anim_glow_c = "a-glow" if st.session_state.anim_enabled else ""
                live_status = f"<span style='background-color:{st.session_state.accent_color}; color:black; font-size:9px; padding:2px 6px; border-radius:4px; margin-left:10px; font-weight:bold;'><span class='{anim_glow_c}'>●</span> LIVE</span>"
            else: live_status = "<span style='background-color:#fbbc04; color:black; font-size:9px; padding:2px 6px; border-radius:4px; margin-left:10px; font-weight:bold;'>⏸️ PAUSED</span>"
        else: live_status = "<span style='background-color:#f28b82; color:black; font-size:9px; padding:2px 6px; border-radius:4px; margin-left:10px; font-weight:bold;'>● CLOSED</span>"

        with st.popover("🔍"):
            new_search = st.text_input("New Stock", placeholder="e.g. TCS.NS", label_visibility="collapsed", key="top_search")
            if new_search and new_search.upper() != st.session_state.current_stock:
                st.session_state.current_stock = new_search.upper()
                st.session_state.tech_history = []; st.session_state.chat_history = []; st.session_state.news_history = []; st.session_state.fund_history = []
                st.session_state.processing_action = None
                st.rerun()

        stock_symbol = st.session_state.current_stock

        try:
            info, hist_1y, news_list = get_stock_data(stock_symbol)
            fmp_profile = get_fmp_profile(stock_symbol)
            fred_rate = get_fred_macro_data()
            
            if hist_1y.empty: st.error("Stock not found. Example: RELIANCE.NS")
            else:
                hist_1y.ta.rsi(length=14, append=True)
                hist_1y.ta.macd(append=True)
                hist_1y.ta.ema(length=50, append=True)
                hist_1y.ta.vwap(append=True)
                hist_1y.ta.atr(length=14, append=True)
                
                candlestick_pattern = detect_candlestick_patterns(hist_1y)
                yf_trend = get_analyst_trend(info)
                recent_high, recent_low = hist_1y['High'].tail(60).max(), hist_1y['Low'].tail(60).min()
                fib_618 = recent_high - 0.618 * (recent_high - recent_low)
                
                logo_b64 = get_company_logo_b64(stock_symbol, info.get('website', ''))
                chart_title = f"{info.get('shortName', stock_symbol)}"
                
                hdr_html = f"<div style='background-color:#1e1e1e; border-radius:10px; border:1px solid #3c4043; padding:10px 16px; margin-bottom:10px; display:flex; align-items:center; gap:16px;'>"
                if logo_b64: hdr_html += f"<img src='{logo_b64}' style='width:36px; height:36px; border-radius:50%; object-fit:contain; background:white; padding:2px;'>"
                hdr_html += f"<div><h3 style='margin:0; font-size:18px; color:#ffffff; font-weight:500;'>{chart_title} {live_status}</h3><span style='color:#9aa0a6; font-size:12px;'>{stock_symbol} • {fmp_profile.get('sector', 'Equities')}</span></div></div>"
                st.markdown(hdr_html, unsafe_allow_html=True)
                
                tf_options = {"1 Day Data (5m Candles)": ("1d", "5m"), "5 Days Data (15m Candles)": ("5d", "15m"), "1 Month Data (1h Candles)": ("1mo", "1h"), "1 Year Data (1d Candles)": ("1y", "1d")}
                default_idx = list(tf_options.keys()).index(st.session_state.default_chart)
                
                c_chart1, c_chart2 = st.columns([3, 1])
                with c_chart1: selected_tf = st.selectbox("📊 Select Chart View", list(tf_options.keys()), index=default_idx, label_visibility="collapsed")
                with c_chart2: show_tv = st.toggle("📈 TradingView", value=False)
                    
                p_val, i_val = tf_options[selected_tf]
                chart_df = yf.Ticker(stock_symbol).history(period=p_val, interval=i_val)
                if chart_df.empty: chart_df = hist_1y.tail(60)

                if show_tv:
                    tv_sym = stock_symbol.split('.')[0]
                    if ".NS" in stock_symbol or ".BO" in stock_symbol: tv_symbol = f"BSE:{tv_sym}"
                    else: tv_symbol = stock_symbol
                    tv_html = f"""<div class="tradingview-widget-container" style="height:400px; width:100%;"><div id="tradingview_chart" style="height:100%; width:100%;"></div><script type="text/javascript" src="https://s3.tradingview.com/tv.js"></script><script type="text/javascript">new TradingView.widget({{"autosize": true, "symbol": "{tv_symbol}", "interval": "D", "timezone": "Asia/Kolkata", "theme": "dark", "style": "1", "locale": "en", "enable_publishing": false, "backgroundColor": "#000000", "gridColor": "#1e1e1e", "hide_top_toolbar": false, "hide_legend": false, "save_image": false, "container_id": "tradingview_chart"}});</script></div>"""
                    st.components.v1.html(tv_html, height=400)
                else:
                    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.02, row_heights=[0.75, 0.25])
                    fig.add_trace(go.Candlestick(x=chart_df.index, open=chart_df['Open'], high=chart_df['High'], low=chart_df['Low'], close=chart_df['Close'], increasing_line_color=st.session_state.accent_color, decreasing_line_color='#f28b82', name='Price'), row=1, col=1)
                    vol_colors = [st.session_state.accent_color if row['Close'] >= row['Open'] else '#f28b82' for _, row in chart_df.iterrows()]
                    fig.add_trace(go.Bar(x=chart_df.index, y=chart_df['Volume'], marker_color=vol_colors, name='Volume'), row=2, col=1)
                    fig.update_xaxes(rangebreaks=[dict(bounds=["sat", "mon"])])
                    fig.update_layout(template="plotly_dark", paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", xaxis_rangeslider_visible=False, xaxis2_rangeslider_visible=False, height=350, margin=dict(l=0,r=0,t=10,b=5), dragmode=False, showlegend=False)
                    st.plotly_chart(fig, use_container_width=True, config={'scrollZoom': False, 'displayModeBar': False})

                # FUNDAMENTAL DATA DECLARATION (For AI Strategy Context)
                rev = format_large_number(info.get('totalRevenue'))
                net_inc = format_large_number(info.get('netIncomeToCommon'))
                margins = f"{info.get('profitMargins', 0) * 100:.2f}%" if info.get('profitMargins') else "N/A"
                debt_eq = info.get('debtToEquity', 'N/A')
                div_yield = f"{info.get('dividendYield', 0) * 100:.2f}%" if info.get('dividendYield') else "N/A"
                promoter = f"{info.get('heldPercentInsiders', 0) * 100:.2f}%" if info.get('heldPercentInsiders') else "N/A"

                t1,t2,t3,t4=st.tabs(["DASHBOARD", "PRO STRATEGY", "RESEARCH", "FUNDAMENTALS"])
                live_p = get_live_price_only(stock_symbol)
                curr = float(live_p if live_p > 0 else info.get('currentPrice', hist_1y['Close'].iloc[-1]))
                
                with t1:
                    prev = hist_1y['Close'].iloc[-2] if len(hist_1y) > 1 else curr
                    price_diff = curr - prev
                    rsi_val = hist_1y['RSI_14'].iloc[-1] if 'RSI_14' in hist_1y.columns else 50
                    macd_val = hist_1y['MACD_12_26_9'].iloc[-1] if 'MACD_12_26_9' in hist_1y.columns else 0
                    ema50_val = hist_1y['EMA_50'].iloc[-1] if 'EMA_50' in hist_1y.columns else 0
                    vwap_val = hist_1y['VWAP_d'].iloc[-1] if 'VWAP_d' in hist_1y.columns else curr
                    atr_val = hist_1y['ATRr_14'].iloc[-1] if 'ATRr_14' in hist_1y.columns else 0
                    buy_v = 75 if price_diff > 0 else 38
                    sell_v = 100 - buy_v
                    color_diff = st.session_state.accent_color if price_diff > 0 else '#f28b82'
                    sign = '+' if price_diff > 0 else ''
                    m_cap = format_large_number(info.get('marketCap'))
                    p_e = f"{info.get('trailingPE', 'N/A'):.2f}" if type(info.get('trailingPE')) in [int, float] else "N/A"
                    high_low = f"{info.get('fiftyTwoWeekHigh', '-')} / {info.get('fiftyTwoWeekLow', '-')}"
                    vol_str = f"{int(chart_df['Volume'].iloc[-1]) if not chart_df.empty else 0:,}"
                    sector = fmp_profile.get('sector', 'N/A')
                    a_fl = "a-float" if st.session_state.anim_enabled else ""
                    a_pl = "a-pulse" if st.session_state.anim_enabled else ""
                    a_sh = "a-shake" if st.session_state.anim_enabled else ""

                    html_box1 = f"<div style='background-color:#1e1e1e; border-radius:8px; border:1px solid #3c4043; padding:12px 16px; margin-bottom:12px;'><div style='display:flex; justify-content:space-between; align-items:center; border-bottom:1px solid #3c4043; padding-bottom:6px;'><h4 style='color:#e8eaed; margin:0; font-weight:500; font-size:14px;'><span class='{a_fl}'>🏛️</span> Market Highlights</h4><span style='font-size:11px; color:#9aa0a6;'>{sector}</span></div><div style='display:flex; justify-content:space-between; flex-wrap:wrap; gap:8px; margin-top:10px;'><div style='flex:1;'><p style='margin:0; font-size:11px; color:#9aa0a6;'>Market Cap</p><h5 style='margin:4px 0 0 0; color:#e8eaed; font-size:14px; font-weight:500;'>{m_cap}</h5></div><div style='flex:1;'><p style='margin:0; font-size:11px; color:#9aa0a6;'>P/E Ratio</p><h5 style='margin:4px 0 0 0; color:#e8eaed; font-size:14px; font-weight:500;'>{p_e}</h5></div><div style='flex:1;'><p style='margin:0; font-size:11px; color:#9aa0a6;'>52W H/L</p><h5 style='margin:4px 0 0 0; color:#e8eaed; font-size:14px; font-weight:500;'>{high_low}</h5></div></div></div>"
                    st.markdown(html_box1, unsafe_allow_html=True)
                    html_box2 = f"<div style='background-color:#1e1e1e; border:1px solid #3c4043; border-left:4px solid {st.session_state.accent_color}; padding:12px 16px; border-radius:8px; margin-bottom:12px;'><div style='display:flex; justify-content:space-between; align-items:center;'><div><p style='margin:0; font-size:11px; color:#9aa0a6; text-transform:uppercase;'>Live Price</p><h3 style='margin:2px 0; color:#ffffff; font-size:20px; font-weight:500;'>₹ {curr:.2f} <span style='font-size:13px; color:{color_diff};'>({sign}{price_diff:.2f})</span></h3></div><div style='text-align:right;'><p style='margin:0; font-size:11px; color:#9aa0a6;'>RSI: {rsi_val:.1f} | MACD: {macd_val:.2f}</p><p style='margin:2px 0 0 0; font-size:11px; color:#9aa0a6;'>50 EMA: ₹ {ema50_val:.2f}</p></div></div></div>"
                    st.markdown(html_box2, unsafe_allow_html=True)
                    html_box3 = f"<div style='background-color:#1e1e1e; border:1px solid #3c4043; border-left:4px solid #fbbc04; padding:12px 16px; border-radius:8px; margin-bottom:12px;'><p style='margin:0; font-size:11px; color:#9aa0a6; text-transform:uppercase;'>Key Levels (Support/SL)</p><div style='display:flex; justify-content:space-between; margin-top:8px;'><div><h4 style='margin:0; color:#e8eaed; font-size:14px; font-weight:500;'>₹ {fib_618:.2f}</h4><p style='margin:2px 0 0 0; font-size:10px; color:#9aa0a6;'>Fib 0.618</p></div><div><h4 style='margin:0; color:#e8eaed; font-size:14px; font-weight:500;'>₹ {vwap_val:.2f}</h4><p style='margin:2px 0 0 0; font-size:10px; color:#9aa0a6;'>VWAP</p></div><div><h4 style='margin:0; color:#e8eaed; font-size:14px; font-weight:500;'>₹ {atr_val:.2f}</h4><p style='margin:2px 0 0 0; font-size:10px; color:#9aa0a6;'>ATR</p></div></div></div>"
                    st.markdown(html_box3, unsafe_allow_html=True)
                    html_box4 = f"<div style='background-color:#1e1e1e; padding:12px 16px; border-radius:8px; border:1px solid #3c4043; margin-bottom:12px;'><div style='display:flex; justify-content:space-between; align-items:center; margin-bottom:8px;'><p style='color:#9aa0a6; font-size:11px; margin:0; text-transform:uppercase;'><span class='{a_pl}'>⚡</span> Technicals</p><span style='font-size:12px; font-weight:600; color:#e8eaed;'>VOL: {vol_str}</span></div><div style='display:flex; align-items:center; justify-content:space-between; gap:10px;'><span style='font-size:12px; font-weight:600; color:{st.session_state.accent_color};'>B: {buy_v}%</span><div style='flex-grow:1; height:6px; background-color:#3c4043; border-radius:3px; display:flex;'><div style='height:100%; width:{buy_v}%; background-color:{st.session_state.accent_color}; border-radius:3px 0 0 3px;'></div><div style='height:100%; width:{sell_v}%; background-color:#f28b82; border-radius:0 3px 3px 0;'></div></div><span style='font-size:12px; font-weight:600; color:#f28b82;'>S: {sell_v}%</span></div></div>"
                    st.markdown(html_box4, unsafe_allow_html=True)
                    html_box5 = f"<div style='background-color:#1e1e1e; border:1px solid #3c4043; border-left:4px solid #8ab4f8; padding:12px 16px; border-radius:8px; margin-bottom:16px; display:flex; justify-content:space-between; align-items:center;'><div><p style='margin:0; font-size:11px; color:#9aa0a6; text-transform:uppercase;'>Candlestick</p><p style='margin:4px 0 0 0; font-size:14px; color:#e8eaed;'><span class='{a_sh}'>🕯️</span> {candlestick_pattern}</p></div><div style='text-align:right;'><p style='margin:0; font-size:11px; color:#9aa0a6; text-transform:uppercase;'>Trend</p><p style='margin:4px 0 0 0; font-size:14px; color:#e8eaed;'><span class='{a_fl}'>📊</span> {yf_trend}</p></div></div>"
                    st.markdown(html_box5, unsafe_allow_html=True)

                    c_gen_t, c_clr_t = st.columns([3, 1])
                    with c_gen_t:
                        if st.button("Generate Technical X-Ray", use_container_width=True):
                            st.session_state.processing_action = "t"
                            st.rerun()
                    with c_clr_t:
                        if len(st.session_state.tech_history) > 0:
                            if st.button("Clear", key="clr_tech", use_container_width=True): st.session_state.tech_history = []; st.rerun()

                    if st.session_state.processing_action == "t":
                        st.info("⏳ AI is generating the Technical Report... Please wait.")
                        res = generate_multi_agent_response(f"Tech: {stock_symbol}", "Tech", get_live_web_data(stock_symbol), fred_rate)
                        st.session_state.tech_history.append({"role": "ai", "content": res, "audio": text_to_audio(res, st.session_state.audio_rate, st.session_state.audio_voice)})
                        st.session_state.processing_action = None
                        trigger_alert("Technical Analysis Completed")
                        st.rerun()

                    for chat in st.session_state.tech_history:
                        if chat["role"] == "ai": render_integrated_ai_message(chat["content"], chat.get("audio"))
                        else: render_user_message(chat["content"])

                    if prompt_in := st.chat_input("Ask follow-up about Technicals...", key="tech_in"):
                        st.session_state.tech_history.append({"role": "user", "content": prompt_in})
                        st.info("⏳ AI is preparing the answer... Please wait.")
                        res = generate_multi_agent_response(f"Stock: {stock_symbol}. User Question: {prompt_in}", "Tech", "", fred_rate)
                        st.session_state.tech_history.append({"role": "ai", "content": res, "audio": text_to_audio(res, st.session_state.audio_rate, st.session_state.audio_voice)})
                        trigger_alert("AI Answer Ready")
                        st.rerun()

                with t2:
                    c_btn1, c_btn2, c_btn3 = st.columns([2, 2, 1])
                    with c_btn1:
                        if st.button("Swing Strategy", use_container_width=True):
                            st.session_state.chat_history.append({"role": "user", "content": "Swing Trading Strategy Analysis"})
                            st.session_state.processing_action = "s"
                            st.rerun()
                    with c_btn2:
                        if st.button("Intraday Scalp", use_container_width=True):
                            st.session_state.chat_history.append({"role": "user", "content": "Intraday Trading Strategy Analysis"})
                            st.session_state.processing_action = "i"
                            st.rerun()
                    with c_btn3:
                        if st.button("Clear", use_container_width=True):
                            st.session_state.chat_history = []
                            st.rerun()

                    if st.session_state.processing_action == "s":
                        st.info("⏳ AI is designing your Swing Strategy... Please wait.")
                        funda_data = f"Cap:{m_cap}, P/E:{p_e}, Rev:{rev}, Debt/Eq:{debt_eq}, Promoters:{promoter}"
                        prompt = f"Stock: {stock_symbol}\\nPrice: {curr:.2f}\\nCandlestick: {candlestick_pattern}\\nAnalyst Trend: {yf_trend}\\nTechnicals: VWAP={vwap_val:.2f}, RSI={rsi_val:.1f}, ATR={atr_val:.2f}\\nFundamentals: {funda_data}\\nFibonacci: {fib_618:.2f}"
                        res = generate_multi_agent_response(prompt, "Strategy", get_live_web_data(stock_symbol), fred_rate)
                        st.session_state.chat_history.append({"role": "ai", "content": res, "audio": text_to_audio(res, st.session_state.audio_rate, st.session_state.audio_voice)})
                        st.session_state.processing_action = None
                        trigger_alert("Strategy Generated")
                        st.rerun()
                        
                    elif st.session_state.processing_action == "i":
                        st.info("⏳ AI is designing your Intraday Strategy... Please wait.")
                        prompt = f"Stock: {stock_symbol}\\nPrice: {curr:.2f}\\nCandlestick: {candlestick_pattern}\\nAnalyst Trend: {yf_trend}\\nTechnicals: VWAP={vwap_val:.2f}, ATR={atr_val:.2f}, RSI={rsi_val:.1f}"
                        res = generate_multi_agent_response(prompt, "Strategy", get_live_web_data(stock_symbol), fred_rate)
                        st.session_state.chat_history.append({"role": "ai", "content": res, "audio": text_to_audio(res, st.session_state.audio_rate, st.session_state.audio_voice)})
                        st.session_state.processing_action = None
                        trigger_alert("Strategy Generated")
                        st.rerun()

                    for chat in st.session_state.chat_history:
                        if chat["role"] == "ai": render_integrated_ai_message(chat["content"], chat.get("audio"))
                        else: render_user_message(chat["content"])

                    if prompt_in := st.chat_input("Ask a question about this strategy...", key="strat_in"):
                        st.session_state.chat_history.append({"role": "user", "content": prompt_in})
                        st.info("⏳ AI is preparing the answer... Please wait.")
                        res = generate_multi_agent_response(f"Stock: {stock_symbol}. User: {prompt_in}", "Strategy", get_live_web_data(stock_symbol), fred_rate)
                        st.session_state.chat_history.append({"role": "ai", "content": res, "audio": text_to_audio(res, st.session_state.audio_rate, st.session_state.audio_voice)})
                        trigger_alert("AI Answer Ready")
                        st.rerun()

                with t3:
                    st.info(f"🏦 US Federal Reserve Rate: {fred_rate}%")
                    st.markdown(f"<h4 style='color: #e8eaed; font-size: 15px; margin-top: 16px; margin-bottom: 12px; font-weight: 500;'><span class='{a_sh}'>📰</span> Top Headlines</h4>", unsafe_allow_html=True)
                    headlines = []
                    if news_list:
                        for n in news_list[:4]:
                            title = n.get('title') or n.get('content', {}).get('title', '')
                            if title:
                                st.markdown(f"<div style='background-color:#1e1e1e; padding:12px 16px; border-left:3px solid #e8eaed; border-radius:6px; margin-bottom:10px; color:#ffffff; font-size:14px; font-weight:500;'>{title}</div>", unsafe_allow_html=True)
                                headlines.append(title)
                    
                    st.markdown(f"<h4 style='color: #e8eaed; font-size: 15px; margin-top: 20px; margin-bottom: 12px; font-weight: 500;'><span class='{'a-spin' if st.session_state.anim_enabled else ''}'>🌐</span> Web Intelligence</h4>", unsafe_allow_html=True)
                    live_results = get_live_web_data(stock_symbol)
                    if not headlines and "🔹" in live_results:
                        parts = live_results.split("🔹 <b>")[1:]
                        for p in parts:
                            title = p.split("</b>")[0].strip()
                            if title: headlines.append(title)
                    st.markdown(f"<div style='background-color:#1e1e1e; border-radius:12px; border:1px solid #3c4043; padding:16px; margin-bottom:16px; color:#e8eaed; font-family:sans-serif; font-size:13px; line-height:1.6; max-height:400px; overflow-y:auto;'>{live_results}</div>", unsafe_allow_html=True)

                    c_news1, c_news2, c_news3 = st.columns([2, 2, 1])
                    with c_news1:
                        if st.button("News Impact Analysis", use_container_width=True):
                            st.session_state.processing_action = "n"
                            st.rerun()
                    with c_news2:
                        if st.button("Check AI Sentiment", use_container_width=True):
                            st.session_state.processing_action = "se"
                            st.rerun()
                    with c_news3:
                        if len(st.session_state.news_history) > 0:
                            if st.button("Clear", key="clr_news", use_container_width=True): st.session_state.news_history = []; st.rerun()

                    if st.session_state.processing_action == "n":
                        st.info("⏳ AI is analyzing the news impact... Please wait.")
                        res = generate_multi_agent_response(f"News: {' '.join(headlines)}\\nResearch: {live_results}", "News", live_results, fred_rate)
                        st.session_state.news_history.append({"role": "ai", "content": res, "audio": text_to_audio(res, st.session_state.audio_rate, st.session_state.audio_voice)})
                        st.session_state.processing_action = None
                        trigger_alert("News Analysis Complete")
                        st.rerun()
                        
                    elif st.session_state.processing_action == "se":
                        st.info("⏳ AI is calculating Sentiment Score... Please wait.")
                        ai_sentiment_result = get_ai_sentiment(live_results)
                        st.session_state.news_history.append({"role": "ai", "content": f"**AI Sentiment Score:** <br><br>{ai_sentiment_result}", "audio": None})
                        st.session_state.processing_action = None
                        trigger_alert("Sentiment Calculated")
                        st.rerun()
                                
                    for chat in st.session_state.news_history:
                        if chat["role"] == "ai": render_integrated_ai_message(chat["content"], chat.get("audio"))
                        else: render_user_message(chat["content"])
                        
                    if prompt_in := st.chat_input("Ask follow-up about News...", key="news_in"):
                        st.session_state.news_history.append({"role": "user", "content": prompt_in})
                        st.info("⏳ AI is preparing the answer... Please wait.")
                        res = generate_multi_agent_response(f"Stock: {stock_symbol}. User Question: {prompt_in}", "News", live_results, fred_rate)
                        st.session_state.news_history.append({"role": "ai", "content": res, "audio": text_to_audio(res, st.session_state.audio_rate, st.session_state.audio_voice)})
                        trigger_alert("AI Answer Ready")
                        st.rerun()

                with t4:
                    st.markdown(f"<h4 style='color: #e8eaed; font-size: 15px; margin-top: 15px; margin-bottom: 12px; font-weight: 500;'><span class='{a_fl}'>🏢</span> Company Fundamentals</h4>", unsafe_allow_html=True)
                    
                    html_fund1 = f"<div style='display:flex; gap:12px; flex-wrap:wrap; margin-bottom:12px;'><div style='flex:1; background:#1e1e1e; padding:16px; border-radius:8px; border:1px solid #3c4043;'><p style='margin:0; font-size:11px; color:#9aa0a6;'>Total Revenue</p><h4 style='margin:4px 0 0 0; color:#e8eaed; font-size:15px;'>{rev}</h4></div><div style='flex:1; background:#1e1e1e; padding:16px; border-radius:8px; border:1px solid #3c4043;'><p style='margin:0; font-size:11px; color:#9aa0a6;'>Net Income</p><h4 style='margin:4px 0 0 0; color:#e8eaed; font-size:15px;'>{net_inc}</h4></div><div style='flex:1; background:#1e1e1e; padding:16px; border-radius:8px; border:1px solid #3c4043;'><p style='margin:0; font-size:11px; color:#9aa0a6;'>Profit Margin</p><h4 style='margin:4px 0 0 0; color:#e8eaed; font-size:15px;'>{margins}</h4></div></div>"
                    st.markdown(html_fund1, unsafe_allow_html=True)
                    html_fund2 = f"<div style='display:flex; gap:12px; flex-wrap:wrap; margin-bottom:16px;'><div style='flex:1; background:#1e1e1e; padding:16px; border-radius:8px; border:1px solid #3c4043;'><p style='margin:0; font-size:11px; color:#9aa0a6;'>Debt to Equity</p><h4 style='margin:4px 0 0 0; color:#e8eaed; font-size:15px;'>{debt_eq}</h4></div><div style='flex:1; background:#1e1e1e; padding:16px; border-radius:8px; border:1px solid #3c4043;'><p style='margin:0; font-size:11px; color:#9aa0a6;'>Dividend Yield</p><h4 style='margin:4px 0 0 0; color:#e8eaed; font-size:15px;'>{div_yield}</h4></div><div style='flex:1; background:#1e1e1e; padding:16px; border-radius:8px; border:1px solid #3c4043;'><p style='margin:0; font-size:11px; color:#9aa0a6;'>Promoter Holding</p><h4 style='margin:4px 0 0 0; color:#e8eaed; font-size:15px;'>{promoter}</h4></div></div>"
                    st.markdown(html_fund2, unsafe_allow_html=True)

                    st.markdown(f"<br><h4 style='color: #e8eaed; font-size: 14px; margin-bottom: 10px;'><span class='{a_sh}'>📅</span> Recent Corporate Actions</h4>", unsafe_allow_html=True)
                    try:
                        tk_actions = yf.Ticker(stock_symbol).actions
                        if tk_actions is not None and not tk_actions.empty: st.dataframe(tk_actions.tail(5), use_container_width=True)
                        else: st.info("No recent corporate actions (Dividends/Splits) found.")
                    except: pass

                    c_fund1, c_fund2 = st.columns([3, 1])
                    with c_fund1:
                        if st.button("Generate Fundamental X-Ray", use_container_width=True):
                            st.session_state.processing_action = "f"
                            st.rerun()
                    with c_fund2:
                        if len(st.session_state.fund_history) > 0:
                            if st.button("Clear", key="clr_fund", use_container_width=True): st.session_state.fund_history = []; st.rerun()

                    if st.session_state.processing_action == "f":
                        st.info("⏳ AI is analyzing Company Fundamentals... Please wait.")
                        res = generate_multi_agent_response(f"Stock: {stock_symbol}\\nRevenue: {rev}\\nNet Income: {net_inc}\\nMargins: {margins}\\nDebt/Equity: {debt_eq}\\nDividend: {div_yield}\\nPromoter: {promoter}", "Fundamentals", "", fred_rate)
                        st.session_state.fund_history.append({"role": "ai", "content": res, "audio": text_to_audio(res, st.session_state.audio_rate, st.session_state.audio_voice)})
                        st.session_state.processing_action = None
                        trigger_alert("Fundamental Analysis Complete")
                        st.rerun()

                    for chat in st.session_state.fund_history:
                        if chat["role"] == "ai": render_integrated_ai_message(chat["content"], chat.get("audio"))
                        else: render_user_message(chat["content"])
                        
                    if prompt_in := st.chat_input("Ask follow-up about Fundamentals...", key="fund_in"):
                        st.session_state.fund_history.append({"role": "user", "content": prompt_in})
                        st.info("⏳ AI is preparing the answer... Please wait.")
                        res = generate_multi_agent_response(f"Stock: {stock_symbol}. User Question: {prompt_in}", "Fundamentals", "", fred_rate)
                        st.session_state.fund_history.append({"role": "ai", "content": res, "audio": text_to_audio(res, st.session_state.audio_rate, st.session_state.audio_voice)})
                        st.session_state.processing_action = None
                        trigger_alert("AI Answer Ready")
                        st.rerun()

        except Exception as e:
            st.error(f"⚠️ Error loading dashboard: {str(e)}")
'''

with open("app.py", "w", encoding="utf-8") as f:
    f.write(app_code)
