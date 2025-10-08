import streamlit as st
import pandas as pd
import numpy as np
import requests, re
from bs4 import BeautifulSoup
import yfinance as yf

st.set_page_config(page_title="국장 신호판 v3.4 (HTML 안정모드)", layout="wide")
st.title("📈 국장 신호판 v3.4 – HTML 기반 AI 기업평가")

# ---------------- 헬퍼 ----------------
def to_float(x):
    try:
        if x is None: return np.nan
        if isinstance(x, (int, float)): return float(x)
        x = str(x).strip().replace(",", "")
        x = re.sub(r"[^0-9.\-]", "", x)
        return float(x) if x else np.nan
    except:
        return np.nan

def fmt_won(x):
    if np.isnan(x): return "-"
    return f"{int(round(x)):,}원"

def fmt_mcap(mcap):
    if np.isnan(mcap): return "-"
    if mcap >= 1e12:
        return f"{mcap/1e12:.2f}조"
    return f"{mcap/1e8:.0f}억"

# ---------------- HTML 데이터 수집 ----------------
def get_naver_html_data(code):
    url = f"https://finance.naver.com/item/main.naver?code={code}"
    res = requests.get(url, headers={"User-Agent": "Mozilla/5.0"})
    soup = BeautifulSoup(res.text, "html.parser")

    # 종목명
    name_tag = soup.select_one("div.wrap_company h2 a, div.wrap_company h2")
    name = name_tag.get_text(strip=True) if name_tag else "-"

    # 섹터
    sector_tag = soup.select_one("div.wrap_company a[href*='sise_group']")
    sector = sector_tag.get_text(strip=True) if sector_tag else "-"

    # 시가총액 (단위: 억)
    mcap_tag = soup.select_one("em#_market_sum")
    mcap = to_float(mcap_tag.get_text()) * 1e8 if mcap_tag else np.nan

    # 주요 재무지표
    per = pbr = roe = eps = same_per = np.nan
    def grab_by_id(i): 
        tag = soup.select_one(f"em#{i}") or soup.select_one(f"span#{i}")
        return to_float(tag.get_text()) if tag else np.nan

    per = grab_by_id("_per")
    pbr = grab_by_id("_pbr")
    roe = grab_by_id("_roe")
    eps = grab_by_id("_eps")

    same_text = soup.find(string=re.compile("동일업종"))
    if same_text:
        m = re.search(r"([0-9\-,.]+)", same_text.parent.get_text(" ", strip=True))
        if m: same_per = to_float(m.group(1))

    return {
        "name": name, "sector": sector, "mcap": mcap,
        "per": per, "pbr": pbr, "roe": roe, "eps": eps,
        "same_ind_per": same_per
    }

# ---------------- 계산 ----------------
def get_price_hist(code):
    tk = yf.Ticker(f"{code}.KS")
    hist = tk.history(period="1y")
    if hist.empty:
        tk = yf.Ticker(f"{code}.KQ")
        hist = tk.history(period="1y")
    price = float(hist["Close"].iloc[-1]) if not hist.empty else np.nan
    return price, hist

def fair_conservative(hist):
    if hist.empty: return np.nan
    ma120 = hist["Close"].rolling(120).mean().iloc[-1]
    return ma120*0.99 if not np.isnan(ma120) else np.nan

def sentiment_band(hist):
    if hist.empty: return (np.nan,np.nan)
    ma120 = hist["Close"].rolling(120).mean().iloc[-1]
    std120 = hist["Close"].rolling(120).std().iloc[-1]
    return ma120-1.5*std120, ma120+1.5*std120

def dcf_plus_b(eps, same_ind_per, roe, debt=100):
    if np.isnan(eps) or np.isnan(same_ind_per): return np.nan
    adj = 0.95+(0 if np.isnan(roe) else roe/200)-(0 if np.isnan(debt) else debt/800)
    return eps*same_ind_per*adj

def ai_grade(roe,pbr,per):
    s=0
    if not np.isnan(roe):
        if roe>=15:s+=30
        elif roe>=10:s+=20
        else:s+=10
    if not np.isnan(pbr):
        if pbr<=1:s+=15
        elif pbr<=2:s+=10
        else:s+=5
    if not np.isnan(per):
        if 8<=per<=20:s+=15
        elif per<8:s+=10
        else:s+=5
    return "S" if s>=55 else "A" if s>=45 else "B" if s>=35 else "C"

def opinion(gap):
    if np.isnan(gap): return "데이터 부족"
    if gap<=-0.2: return "저평가 – 분할매수 권장"
    if gap<=0.1: return "적정 – 중립 관망"
    if gap<=0.3: return "고평가 – 분할매도 접근"
    return "과열 – 리스크 관리 필요"

def shade_by_gap(gap):
    if np.isnan(gap): return ""
    if gap<=-0.15:return "background-color:#e8f5e9;"
    if gap<=0.15:return "background-color:#fff7c2;"
    return "background-color:#ffe0e0;"

# ---------------- Streamlit ----------------
code = st.text_input("종목코드 입력 (예: 005930, 000660, 035720)", "005930")

if code:
    info = get_naver_html_data(code)
    price, hist = get_price_hist(code)
    fair_c = fair_conservative(hist)
    band_l, band_u = sentiment_band(hist)
    dcf_b = dcf_plus_b(info["eps"], info["same_ind_per"], info["roe"])
    gap = (price - dcf_b)/dcf_b if dcf_b and not np.isnan(dcf_b) else np.nan
    grade = ai_grade(info["roe"], info["pbr"], info["per"])
    opn = opinion(gap)

    df = pd.DataFrame([{
        "종목명": info["name"],
        "섹터": info["sector"],
        "시가총액": fmt_mcap(info["mcap"]),
        "현재가": fmt_won(price),
        "AI등급": grade,
        "적정가(보수)": fmt_won(fair_c),
        "DCF+B 적정주가": fmt_won(dcf_b),
        "적정가 밴드": f"{fmt_won(band_l)} ~ {fmt_won(band_u)}",
        "투자의견": opn
    }])
    st.dataframe(df.style.apply(lambda _: [shade_by_gap(gap)]*len(df.columns), axis=1),
                 use_container_width=True)
