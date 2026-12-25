"""Shared GOVINDA Streamlit dark theme."""

import streamlit as st


THEME_CSS = """
<style>
html { scroll-behavior:smooth; }
.stApp {
  background:radial-gradient(ellipse at 82% 0%,rgba(34,211,238,.10),transparent 36%),linear-gradient(145deg,#0a0f1a,#0b1220 48%,#070b12);
  color:#e2e8f0;
}
[data-testid="stSidebar"] {
  background:linear-gradient(180deg,#0b1c2d,#07111d);
  border-right:1px solid rgba(56,189,248,.18);
}
[data-testid="stHeader"] { background:rgba(5,12,21,.72); }
.block-container { max-width:1320px; }
h1,h2,h3,h4 { color:#e2e8f0!important; }
.stMarkdown, .stCaption, label, [data-testid="stWidgetLabel"] { color:#94a3b8!important; }
[data-testid="stMetric"], [data-testid="stMetric"] > div {
  background:rgba(15,23,42,.72);
  border:1px solid rgba(56,189,248,.18);
  border-radius:14px;
  box-shadow:0 8px 28px rgba(0,0,0,.18);
}
[data-testid="stMetricLabel"] { color:#94a3b8!important; }
[data-testid="stMetricValue"] { color:#22d3ee!important; font-family:ui-monospace,Consolas,monospace; }
[data-testid="stDataFrame"], [data-testid="stTable"] {
  background:rgba(15,23,42,.72)!important;
  border:1px solid rgba(56,189,248,.18)!important;
  border-radius:12px;
  overflow:hidden;
}
[data-baseweb="input"] input, [data-baseweb="textarea"] textarea,
div[data-baseweb="select"] > div, [data-testid="stNumberInput"] input {
  background:rgba(15,23,42,.88)!important;
  color:#e2e8f0!important;
  border-color:rgba(56,189,248,.22)!important;
  border-radius:10px;
}
.stButton > button, .stDownloadButton > button, .stFormSubmitButton > button {
  background:linear-gradient(135deg,rgba(34,211,238,.18),rgba(6,182,212,.12));
  color:#e2e8f0;
  border:1px solid rgba(34,211,238,.28);
  border-radius:10px;
}
.stButton > button:hover, .stDownloadButton > button:hover, .stFormSubmitButton > button:hover {
  border-color:#22d3ee;
  color:#22d3ee;
}
[data-testid="stAlert"] {
  background:rgba(15,23,42,.78)!important;
  border:1px solid rgba(56,189,248,.18);
  border-radius:12px;
  color:#e2e8f0;
}
[data-testid="stExpander"] {
  background:rgba(15,23,42,.64);
  border:1px solid rgba(56,189,248,.16);
  border-radius:12px;
}
div[data-testid="stVerticalBlockBorderWrapper"] {
  background:rgba(15,23,42,.72);
  border:1px solid rgba(56,189,248,.18)!important;
  border-radius:14px;
}
[data-testid="stToolbar"], [data-testid="stDecoration"] { background:transparent!important; }
#MainMenu, footer { visibility:hidden; }
</style>
"""


def inject_theme() -> None:
    st.markdown(THEME_CSS, unsafe_allow_html=True)
