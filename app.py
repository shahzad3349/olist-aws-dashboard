import io
import json
import os

import boto3
import pandas as pd
import plotly.express as px
import streamlit as st

st.set_page_config(
    page_title="Olist E-Commerce AWS Data Pipeline Dashboard",
    page_icon="📊",
    layout="wide",
)

BUCKET = "aws-lab-project"

# Bridge Streamlit Cloud secrets into environment variables if present
try:
    for secret_key in ["AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_DEFAULT_REGION"]:
        if secret_key in st.secrets and st.secrets[secret_key]:
            os.environ[secret_key] = str(st.secrets[secret_key]).strip()
except Exception:
    pass


def get_s3_client():
    region = os.environ.get("AWS_DEFAULT_REGION", "us-east-1").strip() or "us-east-1"
    access_key = os.environ.get("AWS_ACCESS_KEY_ID")
    secret_key = os.environ.get("AWS_SECRET_ACCESS_KEY")

    if access_key and secret_key:
        return boto3.client(
            "s3",
            aws_access_key_id=access_key.strip(),
            aws_secret_access_key=secret_key.strip(),
            region_name=region,
        )
    return boto3.client("s3", region_name=region)


@st.cache_data(ttl=300)
def load_s3_csv(key: str) -> pd.DataFrame:
    s3 = get_s3_client()
    obj = s3.get_object(Bucket=BUCKET, Key=key)
    return pd.read_csv(io.BytesIO(obj["Body"].read()))


@st.cache_data(ttl=300)
def load_s3_json(key: str) -> dict:
    s3 = get_s3_client()
    obj = s3.get_object(Bucket=BUCKET, Key=key)
    return json.loads(obj["Body"].read().decode("utf-8"))


st.title("📊 Serverless AWS E-Commerce Data Engineering Dashboard")
st.caption("Medallion Architecture (Bronze → Silver → Gold) on Amazon S3, AWS Lambda & Amazon Athena")

try:
    summary = load_s3_json("gold/pipeline_run_summary.json")
    df_monthly = load_s3_csv("gold/monthly_sales.csv")
    df_state = load_s3_csv("gold/state_performance.csv")
    df_cat = load_s3_csv("gold/category_performance.csv")
except Exception as e:
    st.error(f"AWS S3 se Gold data load karne mein error aaya: {e}")
    st.info(
        "Check karein ke AWS credentials (AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY, AWS_DEFAULT_REGION=us-east-1) "
        "Streamlit Secrets ya environment variables mein sahi set hain."
    )
    st.stop()

# Sidebar Filters & Pipeline Telemetry
st.sidebar.header("Filters & Pipeline Status")
st.sidebar.success(f"Last ETL Status: {summary.get('status', 'unknown').upper()}")
st.sidebar.write(f"**Last Run (UTC):** {str(summary.get('executed_at_utc', 'N/A'))[:19]}")
st.sidebar.write(f"**Bronze Orders:** {int(summary.get('bronze_orders_raw', 0)):,}")
st.sidebar.write(f"**Silver Clean Orders:** {int(summary.get('silver_orders_clean', 0)):,}")

valid_months = sorted([m for m in df_monthly["year_month"].dropna().unique() if str(m).startswith("201")])
selected_months = st.sidebar.multiselect("Select Months (YYYY-MM)", valid_months, default=valid_months)

top_n_cats = st.sidebar.slider("Top N Product Categories", min_value=5, max_value=25, value=10)

df_m_filtered = df_monthly[df_monthly["year_month"].isin(selected_months)] if selected_months else df_monthly

# KPI Cards
col1, col2, col3, col4 = st.columns(4)
total_orders = int(df_m_filtered["orders_count"].sum())
total_gmv = float(df_m_filtered["gmv_total"].sum())
total_late = int(df_m_filtered["late_deliveries"].sum())
late_pct = (total_late / total_orders * 100) if total_orders > 0 else 0.0

col1.metric("Total Orders", f"{total_orders:,}")
col2.metric("Total GMV (BRL)", f"R$ {total_gmv:,.2f}")
col3.metric("Late Deliveries", f"{total_late:,}")
col4.metric("Late Delivery Rate", f"{late_pct:.1f}%")

st.divider()

# Row 1: Monthly Revenue Trend & Top Categories
left_col, right_col = st.columns(2)

with left_col:
    st.subheader("Monthly Revenue (GMV) & Order Trend")
    fig_month = px.line(
        df_m_filtered.sort_values("year_month"),
        x="year_month",
        y="gmv_total",
        markers=True,
        labels={"year_month": "Month", "gmv_total": "GMV (BRL)"},
    )
    st.plotly_chart(fig_month, use_container_width=True)

with right_col:
    st.subheader(f"Top {top_n_cats} Product Categories by Revenue")
    df_top_cat = df_cat.sort_values("total_revenue", ascending=False).head(top_n_cats)
    fig_cat = px.bar(
        df_top_cat,
        x="total_revenue",
        y="product_category",
        orientation="h",
        labels={"total_revenue": "Revenue (BRL)", "product_category": "Category"},
    )
    fig_cat.update_layout(yaxis={"categoryorder": "total ascending"})
    st.plotly_chart(fig_cat, use_container_width=True)

# Row 2: State Performance & Gold Tables
st.subheader("Sales & Customer Review Score by State")
fig_state = px.bar(
    df_state.head(15),
    x="customer_state",
    y="gmv_total",
    color="avg_review_score",
    color_continuous_scale="Tealgrn",
    labels={"customer_state": "State", "gmv_total": "GMV (BRL)", "avg_review_score": "Avg Review"},
)
st.plotly_chart(fig_state, use_container_width=True)

with st.expander("View Gold Layer Data Tables"):
    tab1, tab2, tab3 = st.tabs(["Monthly Sales", "State Performance", "Category Performance"])
    tab1.dataframe(df_m_filtered, use_container_width=True)
    tab2.dataframe(df_state, use_container_width=True)
    tab3.dataframe(df_cat, use_container_width=True)
