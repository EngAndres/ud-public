"""Tablero 1 · Científico de datos: calidad de datos (datos sintéticos).

Ejecutar desde esta carpeta:
    streamlit run dashboard_data_quality.py

Responde preguntas como: ¿qué tan completos están los datos?, ¿dónde y cuándo
aparecen los faltantes?, ¿los nulos son aleatorios o dependen de otra variable?,
¿qué reglas de dominio se incumplen?
"""

import pandas as pd
import plotly.express as px
import streamlit as st

from data_generator import (
    CHANNELS,
    MAX_VALID_UNIT_PRICE,
    STATUSES,
    generate_orders,
)

st.set_page_config(page_title="Calidad de datos", page_icon="🧪", layout="wide")

ALLOWED_CHANNELS = set(CHANNELS)
ALLOWED_STATUSES = set(STATUSES)
PALETTE = "Viridis"  # secuencial y apto para daltonismo (ver diapositivas)


# ----------------------------------------------------------------------------
# Lógica de calidad (independiente de Streamlit, fácil de probar)
# ----------------------------------------------------------------------------
def validation_rules(df: pd.DataFrame) -> list[tuple[str, list[str], pd.Series]]:
    """Reglas de dominio: (nombre, columnas involucradas, máscara 'cumple')."""
    revenue_expected = df["unit_price"] * df["quantity"] * (1 - df["discount"])
    return [
        ("order_id único", ["order_id"], ~df["order_id"].duplicated(keep="first")),
        ("quantity > 0", ["quantity"], df["quantity"] > 0),
        (
            f"unit_price ≤ {MAX_VALID_UNIT_PRICE} USD",
            ["unit_price"],
            df["unit_price"] <= MAX_VALID_UNIT_PRICE,
        ),
        ("customer_age en [18, 100]", ["customer_age"], df["customer_age"].between(18, 100)),
        ("discount en [0, 0.3]", ["discount"], df["discount"].between(0, 0.3)),
        ("satisfaction en [1, 5]", ["satisfaction"], df["satisfaction"].between(1, 5)),
        ("channel en catálogo", ["channel"], df["channel"].isin(ALLOWED_CHANNELS)),
        ("status en catálogo", ["status"], df["status"].isin(ALLOWED_STATUSES)),
        (
            "ingest_date ≥ order_date",
            ["ingest_date", "order_date"],
            df["ingest_date"] >= df["order_date"],
        ),
        (
            "revenue = precio × cant. × (1 − desc.)",
            ["revenue", "unit_price", "quantity", "discount"],
            (df["revenue"] - revenue_expected).abs() <= 0.05,
        ),
    ]


def rule_report(df: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, pd.Series]]:
    """Tabla con el cumplimiento de cada regla y las máscaras de registros fallidos."""
    rows, failing = [], {}
    for name, cols, ok in validation_rules(df):
        applicable = df[cols].notna().all(axis=1)  # los nulos se miden aparte
        evaluated = int(applicable.sum())
        fail_mask = applicable & ~ok
        failed = int(fail_mask.sum())
        rows.append(
            {
                "regla": name,
                "evaluados": evaluated,
                "fallidos": failed,
                "cumplimiento_%": round(100 * (evaluated - failed) / evaluated, 2)
                if evaluated
                else 100.0,
            }
        )
        failing[name] = fail_mask
    return pd.DataFrame(rows), failing


def quality_metrics(df: pd.DataFrame) -> dict[str, float]:
    """Completitud de celdas, cumplimiento medio de reglas y filas limpias.

    'filas_limpias_%' es el indicador más exigente: una fila es limpia solo si
    no tiene ningún nulo y no incumple ninguna regla.
    """
    completeness = 1 - df.isna().to_numpy().mean()
    report, failing = rule_report(df)
    compliance = report["cumplimiento_%"].mean() / 100
    row_has_issue = df.isna().any(axis=1) | pd.concat(failing.values(), axis=1).any(axis=1)
    return {
        "completitud_%": 100 * completeness,
        "cumplimiento_%": 100 * compliance,
        "filas_limpias_%": 100 * (1 - row_has_issue.mean()),
    }


@st.cache_data(show_spinner="Generando datos sintéticos…")
def load_raw(n_orders: int, seed: int) -> pd.DataFrame:
    return generate_orders(n_orders=n_orders, seed=seed)


# ----------------------------------------------------------------------------
# Interfaz
# ----------------------------------------------------------------------------
st.title("🧪 Tablero de calidad de datos")
st.caption(
    "Vista para científicos de datos · datos sintéticos de pedidos · "
    "completitud, validez, consistencia y deriva"
)

with st.sidebar:
    st.header("Parámetros")
    n_orders = st.slider("Pedidos generados", 2_000, 50_000, 12_000, step=1_000)
    seed = st.number_input("Semilla aleatoria", value=42, step=1)
    st.divider()
    st.header("Filtros")

raw = load_raw(int(n_orders), int(seed))

with st.sidebar:
    d_min, d_max = raw["ingest_date"].min().date(), raw["ingest_date"].max().date()
    picked = st.date_input("Rango de ingesta", value=(d_min, d_max), min_value=d_min, max_value=d_max)
    if isinstance(picked, tuple) and len(picked) == 2:
        start, end = picked
    else:
        start, end = d_min, d_max
    st.caption(f"Registros crudos totales: {len(raw):,}")

df = raw[raw["ingest_date"].dt.date.between(start, end)]
if df.empty:
    st.warning("No hay registros en el rango seleccionado.")
    st.stop()

report, failing = rule_report(df)
metrics = quality_metrics(df)
n_dups = int(df.duplicated().sum())
n_fail_rules = int((report["cumplimiento_%"] < 100).sum())

# ---------- KPIs de calidad ----------
c1, c2, c3, c4, c5, c6 = st.columns(6)
c1.metric("Registros", f"{len(df):,}")
c2.metric("Columnas", df.shape[1])
c3.metric(
    "Completitud global",
    f"{metrics['completitud_%']:.1f} %",
    help="Celdas no nulas / total de celdas",
)
c4.metric(
    "Filas duplicadas",
    f"{100 * n_dups / len(df):.2f} %",
    delta=f"{n_dups:,} filas",
    delta_color="inverse",
)
c5.metric(
    "Reglas con fallos",
    f"{n_fail_rules} / {len(report)}",
    delta_color="inverse",
    delta=f"{report['fallidos'].sum():,} incumplimientos",
)
c6.metric(
    "Filas limpias",
    f"{metrics['filas_limpias_%']:.1f} %",
    help="Filas sin ningún nulo y sin incumplir ninguna regla",
)

st.divider()

# ---------- 1. Completitud por columna ----------
st.subheader("1 · Completitud por columna")
col_summary = pd.DataFrame(
    {
        "columna": df.columns,
        "tipo": df.dtypes.astype(str).to_numpy(),
        "nulos": df.isna().sum().to_numpy(),
        "% nulos": (100 * df.isna().mean()).round(2).to_numpy(),
        "valores únicos": df.nunique().to_numpy(),
    }
).sort_values("% nulos", ascending=True)

left, right = st.columns([3, 2])
with left:
    fig = px.bar(
        col_summary,
        x="% nulos",
        y="columna",
        orientation="h",
        color="% nulos",
        color_continuous_scale=PALETTE,
        text="% nulos",
        title="Porcentaje de valores faltantes por columna",
    )
    fig.update_traces(texttemplate="%{text:.1f}%", textposition="outside")
    fig.update_layout(coloraxis_showscale=False, height=460, template="plotly_white")
    st.plotly_chart(fig, width="stretch")
with right:
    st.markdown("**Resumen por columna**")
    st.dataframe(col_summary, hide_index=True, width="stretch", height=460)

# ---------- 2. Mapa temporal de faltantes ----------
st.subheader("2 · ¿Cuándo aparecen los faltantes? (mapa mes × columna)")
month_key = df["ingest_date"].dt.to_period("M").astype(str)
missing_by_month = (df.isna().groupby(month_key).mean() * 100).T
fig = px.imshow(
    missing_by_month,
    aspect="auto",
    color_continuous_scale="Cividis",
    labels={"x": "Mes de ingesta", "y": "Columna", "color": "% nulos"},
    text_auto=".0f",
    title="% de nulos por mes de ingesta (busca franjas de color inusuales)",
)
fig.update_layout(height=420, template="plotly_white")
st.plotly_chart(fig, width="stretch")
st.caption(
    "Pista: en jul-sep 2025 la columna **region** se oscurece → deriva causada por un "
    "fallo de ingesta simulado."
)

# ---------- 3. Tendencia mensual de la calidad ----------
st.subheader("3 · Tendencia mensual de la calidad")
monthly = pd.DataFrame(
    [{"mes": m, **quality_metrics(g)} for m, g in df.groupby(month_key)]
)
fig = px.line(
    monthly.melt(id_vars="mes", var_name="métrica", value_name="valor"),
    x="mes",
    y="valor",
    color="métrica",
    markers=True,
    title="Completitud, cumplimiento y filas limpias por mes de ingesta",
    color_discrete_sequence=px.colors.qualitative.Safe,
)
fig.update_yaxes(range=[0, 105], title="%")
fig.update_layout(height=400, template="plotly_white")
st.plotly_chart(fig, width="stretch")

# ---------- 4. Mecanismo de los nulos ----------
st.subheader("4 · Mecanismo de los faltantes (MCAR / MAR)")
na_cols = [c for c in df.columns if df[c].isna().any()]
col_a, col_b = st.columns(2)
with col_a:
    if len(na_cols) >= 2:
        nullity_corr = df[na_cols].isna().astype(int).corr()
        fig = px.imshow(
            nullity_corr,
            zmin=-1,
            zmax=1,
            color_continuous_scale="RdBu_r",
            text_auto=".2f",
            title="Correlación de nulidad entre columnas",
        )
        fig.update_layout(height=420, template="plotly_white")
        st.plotly_chart(fig, width="stretch")
        st.caption("Correlación alta entre dos máscaras de nulos sugiere dependencia (no MCAR).")
with col_b:
    null_by_channel = (
        df.assign(edad_nula=df["customer_age"].isna())
        .groupby("channel")["edad_nula"]
        .mean()
        .mul(100)
        .sort_values()
        .reset_index()
    )
    fig = px.bar(
        null_by_channel,
        x="edad_nula",
        y="channel",
        orientation="h",
        text=null_by_channel["edad_nula"].map(lambda v: f"{v:.1f}%"),
        title="% de edad faltante por canal (MAR)",
        color_discrete_sequence=["#0072B2"],
    )
    fig.update_layout(height=420, template="plotly_white", xaxis_title="% nulos", yaxis_title="")
    st.plotly_chart(fig, width="stretch")

# ---------- 5. Distribuciones y outliers ----------
st.subheader("5 · Distribuciones: valores fuera de dominio")
col_a, col_b = st.columns(2)
with col_a:
    fig = px.histogram(
        df.dropna(subset=["customer_age"]),
        x="customer_age",
        nbins=60,
        title="customer_age: observa valores imposibles (<18 o >100)",
        color_discrete_sequence=["#009E73"],
    )
    fig.add_vrect(x0=18, x1=100, fillcolor="green", opacity=0.06, line_width=0)
    fig.update_layout(height=400, template="plotly_white", yaxis_title="Registros")
    st.plotly_chart(fig, width="stretch")
with col_b:
    fig = px.box(
        df.dropna(subset=["unit_price"]),
        x="category",
        y="unit_price",
        color="category",
        points="outliers",
        log_y=True,
        title="unit_price por categoría (escala log): outliers de factor 10",
        color_discrete_sequence=px.colors.qualitative.Safe,
    )
    fig.update_layout(height=400, template="plotly_white", showlegend=False, yaxis_title="USD (log)")
    st.plotly_chart(fig, width="stretch")

# ---------- 6. Reglas de validación ----------
st.subheader("6 · Reglas de validación de negocio")
rule_left, rule_right = st.columns([3, 2])
with rule_left:
    fig = px.bar(
        report.sort_values("cumplimiento_%"),
        x="cumplimiento_%",
        y="regla",
        orientation="h",
        text="cumplimiento_%",
        color="cumplimiento_%",
        color_continuous_scale=PALETTE,
        range_color=[80, 100],
        title="% de cumplimiento por regla",
    )
    fig.update_traces(texttemplate="%{text:.2f}%", textposition="outside", cliponaxis=False)
    fig.update_layout(height=430, template="plotly_white", coloraxis_showscale=False, xaxis_range=[0, 105])
    st.plotly_chart(fig, width="stretch")
with rule_right:
    st.dataframe(
        report,
        hide_index=True,
        width="stretch",
        height=430,
        column_config={
            "cumplimiento_%": st.column_config.ProgressColumn(
                "cumplimiento", format="%.2f%%", min_value=0, max_value=100
            ),
        },
    )

rule_name = st.selectbox("Inspeccionar registros que fallan la regla:", list(failing.keys()))
bad = df[failing[rule_name]]
st.write(f"**{len(bad):,}** registros fallan «{rule_name}». Muestra:")
st.dataframe(bad.head(100), hide_index=True, width="stretch")

# ---------- 7. Datos y descarga ----------
with st.expander("Vista previa de los datos crudos y descarga"):
    st.dataframe(df.head(200), hide_index=True, width="stretch")
    st.download_button(
        "Descargar CSV filtrado",
        data=df.to_csv(index=False).encode("utf-8"),
        file_name="pedidos_sinteticos_calidad.csv",
        mime="text/csv",
    )
