import streamlit as st
from ui_streamlit.theme import inject_theme


st.set_page_config(
    page_title="GOVINDA Command Center",
    page_icon="G",
    layout="wide",
)
inject_theme()

st.markdown(
    """
    <style>
    [data-testid="stSidebar"] {
      background:linear-gradient(180deg,#0b1c2d,#07111d);
      border-right:1px solid rgba(56,189,248,.18);
    }
    [data-testid="stHeader"] { background:rgba(5,12,21,.72); }
    #MainMenu, footer { visibility:hidden; }
    </style>
    """,
    unsafe_allow_html=True,
)

with st.sidebar:
    st.markdown("## GOVINDA · Imperial Chevrolet")
    st.caption("Command Center")

pages = {
    "Daily Sales": [
        st.Page("pages/0_Home.py", title="Command Center / Home", icon=":material/home:", default=True),
        st.Page("pages/1_Deal_Entry.py", title="Deal Entry", icon=":material/add_circle:"),
        st.Page("pages/2_Sales_Log.py", title="Sales Log", icon=":material/table_rows:"),
        st.Page("pages/4_Upload_Deals.py", title="Upload Deals", icon=":material/upload_file:"),
    ],
    "AI & Knowledge": [
        st.Page("pages/3_Ask_Govinda.py", title="Ask GOVINDA", icon=":material/chat:"),
        st.Page("pages/5_Memory.py", title="Memory", icon=":material/psychology:"),
        st.Page("pages/6_Knowledge.py", title="Knowledge", icon=":material/library_books:"),
    ],
    "Performance": [
        st.Page("pages/8_Goals.py", title="Goals", icon=":material/track_changes:"),
        st.Page("pages/9_Coaching.py", title="Coaching", icon=":material/insights:"),
        st.Page("pages/7_Reconciliation.py", title="Reconciliation", icon=":material/balance:"),
        st.Page("pages/10_Inventory.py", title="Inventory", icon=":material/directions_car:"),
    ],
    "System": [
        st.Page("pages/11_System_Health.py", title="System Health", icon=":material/monitor_heart:"),
    ],
}

page = st.navigation(pages)
page.run()
