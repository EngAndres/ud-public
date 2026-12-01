"""Tablero 2 · Negocio: ventas, margen, clientes y entregas (datos sintéticos).

Ejecutar desde esta carpeta:
    streamlit run dashboard_business.py

Los datos pasan primero por clean_for_business(); el científico de datos
(tablero 1) es quien define las reglas de esa limpieza.
"""

from datetime import timedelta

import pandas as pd
import plotly.express as px
import streamlit as st

from data_generator import CATEGORY_WEIGHTS, clean_for_business, generate_orders

st.set_page_config(page_title="Desempeño comercial", page_icon="📈", layout="wide")

CURRENCY = "USD"


# ----------------------------------------------------------------------------
# Indicadores de negocio
# ----------------------------------------------------------------------------
def kpis(d: pd.DataFrame) -> dict[str, float]:
    """Indicadores de un periodo. Solo los pedidos entregados generan ingresos."""
    delivered = d[d["status"] == "Entregado"]
    revenue = delivered["revenue"].sum()
    n_orders = len(delivered)
    return {
        "ingresos": revenue,
        "pedidos": n_orders,
        "ticket": revenue / n_orders if n_orders else 0.0,
        "margen": (revenue - delivered["cost"].sum()) / revenue if revenue else 0.0,
        "devolucion": d["status"].isin(["Devuelto", "Cancelado"]).mean() if len(d) else 0.0,
        "satisfaccion": delivered["satisfaction"].mean(),
        "clientes": delivered["customer_id"].nunique(),
    }


def pct_delta(cur: float, prev: float) -> str | None:
    return None if not prev else f"{(cur - prev) / prev * 100:+.1f}% vs. periodo anterior"


def pp_delta(cur: float, prev: float) -> str | None:
    return None if prev is None else f"{(cur - prev) * 100:+.1f} pp vs. periodo anterior"


@st.cache_data(show_spinner="Preparando datos…")
def load_clean(n_orders: int, seed: int) -> pd.DataFrame:
    return clean_for_business(generate_orders(n_orders=n_orders, seed=seed))


# ----------------------------------------------------------------------------
# Filtros
# ----------------------------------------------------------------------------
data = load_clean(12_000, 42)

with st.sidebar:
    st.header("Filtros")
    d_min, d_max = data["order_date"].min().date(), data["order_date"].max().date()
    # Por defecto, los últimos 90 días: así existe un periodo anterior con el que comparar.
    default_start = max(d_min, d_max - timedelta(days=89))
    picked = st.date_input("Periodo", value=(default_start, d_max), min_value=d_min, max_value=d_max)
    start, end = picked if isinstance(picked, tuple) and len(picked) == 2 else (d_min, d_max)

    regions = st.multiselect("Región", sorted(data["region"].unique()), default=sorted(data["region"].unique()))
    channels = st.multiselect("Canal", sorted(data["channel"].unique()), default=sorted(data["channel"].unique()))
    categories = st.multiselect("Categoría", list(CATEGORY_WEIGHTS), default=list(CATEGORY_WEIGHTS))

mask_common = data["region"].isin(regions) & data["channel"].isin(channels) & data["category"].isin(categories)
base = data[mask_common]

period_days = (end - start).days + 1
prev_start, prev_end = start - timedelta(days=period_days), start - timedelta(days=1)
cur = base[base["order_date"].dt.date.between(start, end)]
prev = base[base["order_date"].dt.date.between(prev_start, prev_end)]

if cur.empty:
    st.warning("No hay ventas con los filtros seleccionados.")
    st.stop()

k, kp = kpis(cur), kpis(prev)
has_prev = not prev.empty

# ----------------------------------------------------------------------------
# Encabezado y KPIs
# ----------------------------------------------------------------------------
st.title("📈 Desempeño comercial")
st.caption(f"Periodo {start:%d %b %Y} – {end:%d %b %Y} · comparado con los {period_days} días anteriores · {CURRENCY}")

r1 = st.columns(4)
r1[0].metric(
    "Ingresos netos",
    f"${k['ingresos'] / 1e6:,.2f} M",
    delta=pct_delta(k["ingresos"], kp["ingresos"]) if has_prev else None,
    help="Suma de ingresos de pedidos entregados",
)
r1[1].metric(
    "Pedidos entregados",
    f"{k['pedidos']:,}",
    delta=pct_delta(k["pedidos"], kp["pedidos"]) if has_prev else None,
)
r1[2].metric(
    "Ticket promedio",
    f"${k['ticket']:,.0f}",
    delta=pct_delta(k["ticket"], kp["ticket"]) if has_prev else None,
)
r1[3].metric(
    "Margen bruto",
    f"{k['margen']:.1%}",
    delta=pp_delta(k["margen"], kp["margen"]) if has_prev else None,
)

r2 = st.columns(3)
r2[0].metric(
    "Tasa de devolución / cancelación",
    f"{k['devolucion']:.1%}",
    delta=pp_delta(k["devolucion"], kp["devolucion"]) if has_prev else None,
    delta_color="inverse",
    help="Pedidos devueltos o cancelados sobre el total de pedidos",
)
r2[1].metric(
    "Satisfacción promedio",
    f"{k['satisfaccion']:.2f} / 5",
    delta=f"{k['satisfaccion'] - kp['satisfaccion']:+.2f} pts" if has_prev else None,
)
r2[2].metric(
    "Clientes activos",
    f"{k['clientes']:,}",
    delta=pct_delta(k["clientes"], kp["clientes"]) if has_prev else None,
)

st.divider()

delivered = cur[cur["status"] == "Entregado"].copy()
delivered["mes"] = delivered["order_date"].dt.to_period("M").dt.to_timestamp()

# ----------------------------------------------------------------------------
# Tendencia y participación
# ----------------------------------------------------------------------------
c_left, c_right = st.columns([2, 1])
with c_left:
    monthly = delivered.groupby("mes", as_index=False)["revenue"].sum().rename(columns={"revenue": "ingresos"})
    monthly["media móvil 3 meses"] = monthly["ingresos"].rolling(3, min_periods=1).mean()
    fig = px.bar(
        monthly,
        x="mes",
        y="ingresos",
        title="Ingresos mensuales con media móvil de 3 meses",
        color_discrete_sequence=["#A6CEE3"],
    )
    fig.add_scatter(
        x=monthly["mes"],
        y=monthly["media móvil 3 meses"],
        mode="lines+markers",
        name="media móvil 3 meses",
        line=dict(color="#0072B2", width=3),
    )
    fig.update_layout(template="plotly_white", height=420, yaxis_title=CURRENCY, xaxis_title="", legend_title="")
    st.plotly_chart(fig, width="stretch")

with c_right:
    by_cat = delivered.groupby("category", as_index=False)["revenue"].sum()
    fig = px.pie(
        by_cat,
        names="category",
        values="revenue",
        hole=0.55,
        title="Participación en ingresos por categoría",
        color_discrete_sequence=px.colors.qualitative.Safe,
    )
    fig.update_traces(textinfo="percent+label", textposition="outside")
    fig.update_layout(template="plotly_white", height=420, showlegend=False)
    st.plotly_chart(fig, width="stretch")

# ----------------------------------------------------------------------------
# Comparación por región y canal
# ----------------------------------------------------------------------------
c_left, c_right = st.columns(2)
with c_left:
    by_region = delivered.groupby("region", as_index=False)["revenue"].sum().sort_values("revenue")
    by_region["participación"] = by_region["revenue"] / by_region["revenue"].sum()
    fig = px.bar(
        by_region,
        x="revenue",
        y="region",
        orientation="h",
        text=by_region["participación"].map(lambda v: f"{v:.0%}"),
        title="Ingresos por región (ordenados)",
        color_discrete_sequence=["#0072B2"],
    )
    fig.update_traces(textposition="outside", cliponaxis=False)
    fig.update_layout(template="plotly_white", height=420, xaxis_title=CURRENCY, yaxis_title="")
    st.plotly_chart(fig, width="stretch")

with c_right:
    by_channel_month = delivered.groupby(["mes", "channel"], as_index=False)["revenue"].sum()
    fig = px.area(
        by_channel_month,
        x="mes",
        y="revenue",
        color="channel",
        title="Evolución de ingresos por canal (apilado)",
        color_discrete_sequence=px.colors.qualitative.Safe,
    )
    fig.update_layout(template="plotly_white", height=420, yaxis_title=CURRENCY, xaxis_title="", legend_title="")
    st.plotly_chart(fig, width="stretch")

# ----------------------------------------------------------------------------
# Rentabilidad: mapa región × categoría y matriz de productos
# ----------------------------------------------------------------------------
c_left, c_right = st.columns(2)
with c_left:
    cell = delivered.groupby(["region", "category"]).agg(ingresos=("revenue", "sum"), costo=("cost", "sum"))
    cell["margen_%"] = (cell["ingresos"] - cell["costo"]) / cell["ingresos"] * 100
    heat = cell["margen_%"].unstack("category")
    fig = px.imshow(
        heat,
        color_continuous_scale="Viridis",
        text_auto=".1f",
        aspect="auto",
        labels={"color": "margen %"},
        title="Margen bruto (%) por región × categoría",
    )
    fig.update_layout(template="plotly_white", height=420)
    st.plotly_chart(fig, width="stretch")

with c_right:
    prod = delivered.groupby(["product", "category"], as_index=False).agg(
        ingresos=("revenue", "sum"),
        costo=("cost", "sum"),
        unidades=("quantity", "sum"),
    )
    prod["margen_%"] = (prod["ingresos"] - prod["costo"]) / prod["ingresos"] * 100
    fig = px.scatter(
        prod,
        x="unidades",
        y="margen_%",
        size="ingresos",
        color="category",
        hover_name="product",
        size_max=45,
        title="Matriz de productos: volumen vs. margen (tamaño = ingresos)",
        color_discrete_sequence=px.colors.qualitative.Safe,
    )
    fig.add_hline(y=prod["margen_%"].median(), line_dash="dot", line_color="gray", annotation_text="mediana")
    fig.update_layout(template="plotly_white", height=420, xaxis_title="unidades vendidas", yaxis_title="margen %")
    st.plotly_chart(fig, width="stretch")

# ----------------------------------------------------------------------------
# Tabla de productos y logística
# ----------------------------------------------------------------------------
c_left, c_right = st.columns([3, 2])
with c_left:
    st.subheader("Top 10 productos por ingresos")
    prev_delivered = prev[prev["status"] == "Entregado"]
    prev_rev = prev_delivered.groupby("product")["revenue"].sum()
    top = prod.sort_values("ingresos", ascending=False).head(10).copy()
    # Sin periodo anterior, prev_rev está vacío y el crecimiento queda NaN (la tabla lo muestra vacío).
    top["crecimiento_%"] = (top["ingresos"] / top["product"].map(prev_rev) - 1) * 100
    st.dataframe(
        top[["product", "category", "ingresos", "margen_%", "unidades", "crecimiento_%"]],
        hide_index=True,
        width="stretch",
        column_config={
            "product": "Producto",
            "category": "Categoría",
            "ingresos": st.column_config.NumberColumn("Ingresos", format="$%,.0f"),
            "margen_%": st.column_config.ProgressColumn("Margen", format="%.1f%%", min_value=0, max_value=100),
            "unidades": st.column_config.NumberColumn("Unidades", format="%,d"),
            "crecimiento_%": st.column_config.NumberColumn("vs. anterior", format="%+.1f%%"),
        },
    )

with c_right:
    st.subheader("Entrega vs. satisfacción")
    bins = [0, 3, 6, 10, float("inf")]
    labels = ["≤ 3 días", "4–6 días", "7–10 días", "> 10 días"]
    logi = delivered.dropna(subset=["delivery_days", "satisfaction"]).copy()
    logi["tramo"] = pd.cut(logi["delivery_days"], bins=bins, labels=labels, right=True)
    sat = logi.groupby("tramo", observed=True)["satisfaction"].mean().reset_index()
    fig = px.bar(
        sat,
        x="tramo",
        y="satisfaction",
        text=sat["satisfaction"].map(lambda v: f"{v:.2f}"),
        title="Satisfacción media según tiempo de entrega",
        color="satisfaction",
        color_continuous_scale="Viridis",
        range_color=[1, 5],
    )
    fig.update_traces(textposition="outside")
    fig.update_layout(
        template="plotly_white",
        height=380,
        coloraxis_showscale=False,
        yaxis_range=[0, 5.2],
        xaxis_title="",
        yaxis_title="satisfacción (1–5)",
    )
    st.plotly_chart(fig, width="stretch")

st.caption(
    "Datos sintéticos. Reglas de limpieza en clean_for_business(): duplicados eliminados, "
    "canales normalizados, ingresos recalculados y registros inválidos excluidos."
)
