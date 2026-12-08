"""
Tablero: asteroides que se acercan a la Tierra
API: NASA NeoWs (https://api.nasa.gov) · requiere llave gratuita
Herramientas de Visualización · IDIA224 · Unidad III
"""
import datetime as dt

import altair as alt
import numpy as np
import pandas as pd
import requests
import streamlit as st

# ----------------------------------------------------------------------------
# Configuración y paleta del curso
# ----------------------------------------------------------------------------
st.set_page_config(page_title="Asteroides cercanos a la Tierra", page_icon="☄️", layout="wide")

GRIS = "#B9C3D1"      # contexto
AZUL = "#1C4C9A"      # lo que se destaca
NARANJA = "#E69F00"   # paleta auxiliar (no se usa aquí, queda por si hace falta)

URL_API = "https://api.nasa.gov/neo/rest/v1/feed"
DIAS_A_DESCARGAR = 70          # ~400 registros (la rúbrica pide mínimo 200)
UMBRAL_GRANDE_M = 140          # tamaño a partir del cual la NASA considera un asteroide "grande"
ORDEN_CLASES = ["Pequeño", "Mediano", "Grande"]


class ErrorAPI(Exception):
    """Error controlado con un mensaje pensado para el usuario."""


# ----------------------------------------------------------------------------
# Token (vive en .streamlit/secrets.toml o en Secrets de Streamlit Cloud)
# ----------------------------------------------------------------------------
def obtener_token():
    try:
        token = str(st.secrets["nasa_token"]).strip()
    except Exception:
        return None
    if not token or token == "AQUI_VA_TU_TOKEN":
        return None
    return token


# ----------------------------------------------------------------------------
# Consulta a la API (con caché: los controles NO disparan peticiones nuevas)
# ----------------------------------------------------------------------------
@st.cache_data(ttl=3600, show_spinner="Consultando la API de la NASA…")
def descargar(_token: str, inicio: dt.date, fin: dt.date) -> pd.DataFrame:
    # _token lleva guion bajo para que Streamlit no lo use como parte de la llave de caché.
    filas = []
    desde = inicio
    while desde <= fin:
        hasta = min(desde + dt.timedelta(days=6), fin)   # la API acepta máximo 7 días por petición
        try:
            r = requests.get(
                URL_API,
                params={"start_date": desde.isoformat(), "end_date": hasta.isoformat(), "api_key": _token},
                timeout=30,
            )
        except requests.exceptions.RequestException:
            # "from None": así la URL (que contiene la llave) no aparece en ningún traceback
            raise ErrorAPI("No se pudo conectar con la API de la NASA. "
                           "Revisa tu conexión o intenta de nuevo en unos minutos.") from None

        if r.status_code in (401, 403):
            raise ErrorAPI("La NASA rechazó la llave (token). Verifica que esté bien copiada en Secrets.")
        if r.status_code == 429:
            raise ErrorAPI("Se agotó el límite de peticiones de la API. Espera un rato e inténtalo otra vez.")
        if r.status_code != 200:
            raise ErrorAPI(f"La API respondió con un error (código {r.status_code}). Intenta más tarde.")

        try:
            objetos = r.json()["near_earth_objects"]
        except (ValueError, KeyError, TypeError):
            raise ErrorAPI("La API respondió con un formato inesperado.") from None

        for _, lista in objetos.items():
            for a in lista:
                try:
                    aprox = a["close_approach_data"][0]
                    metros = a["estimated_diameter"]["meters"]
                    filas.append({
                        "id": a["id"],
                        "nombre": a["name"],
                        "fecha": aprox["close_approach_date"],
                        "diametro_m": (metros["estimated_diameter_min"] + metros["estimated_diameter_max"]) / 2,
                        "velocidad_kms": aprox["relative_velocity"]["kilometers_per_second"],
                        "distancia_lunar": aprox["miss_distance"]["lunar"],
                        "peligroso": bool(a["is_potentially_hazardous_asteroid"]),
                    })
                except (KeyError, IndexError, TypeError):
                    continue   # registro incompleto: se omite
        desde = hasta + dt.timedelta(days=1)

    df = pd.DataFrame(filas)
    if df.empty:
        return df

    # Limpieza
    df["fecha"] = pd.to_datetime(df["fecha"], errors="coerce")
    for col in ["diametro_m", "velocidad_kms", "distancia_lunar"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df.dropna(subset=["fecha", "diametro_m", "velocidad_kms", "distancia_lunar"])
    df = df[df["diametro_m"] > 0].drop_duplicates(subset=["id", "fecha"])
    df["clase"] = pd.cut(
        df["diametro_m"], bins=[0, 50, UMBRAL_GRANDE_M, np.inf], labels=ORDEN_CLASES
    )
    return df.reset_index(drop=True)


# ----------------------------------------------------------------------------
# Flujo principal
# ----------------------------------------------------------------------------
st.title("☄️ Asteroides que se acercan a la Tierra")
st.caption("Fuente: NASA NeoWs (Near Earth Object Web Service). "
           "Distancia lunar = la distancia promedio entre la Tierra y la Luna (~384 mil km).")

token = obtener_token()
if token is None:
    st.error("**Falta el token de la NASA.** Agrega `nasa_token` en `.streamlit/secrets.toml` "
             "(en tu equipo) o en la sección *Secrets* de la app (en Streamlit Cloud). "
             "Mira el archivo `secrets.toml.ejemplo` para ver el formato.")
    st.stop()

fin_ventana = dt.date.today()
inicio_ventana = fin_ventana - dt.timedelta(days=DIAS_A_DESCARGAR - 1)

error_msg = None
df = pd.DataFrame()
try:
    df = descargar(token, inicio_ventana, fin_ventana)
except ErrorAPI as e:
    error_msg = str(e)
except Exception:
    error_msg = "Ocurrió un error inesperado al obtener los datos. Intenta recargar la página."
if error_msg:
    st.error(error_msg)
    st.stop()
if df.empty:
    st.warning("La API no devolvió datos para este periodo.")
    st.stop()

# ----------------------------------------------------------------------------
# Barra lateral: controles que SÍ cambian lo que se muestra
# ----------------------------------------------------------------------------
st.sidebar.header("Filtros")

rango = st.sidebar.date_input(
    "Rango de fechas",
    value=(df["fecha"].min().date(), df["fecha"].max().date()),
    min_value=df["fecha"].min().date(),
    max_value=df["fecha"].max().date(),
)
clases = st.sidebar.multiselect(
    "Tamaño del asteroide",
    options=ORDEN_CLASES,
    default=ORDEN_CLASES,
    help=f"Pequeño: menos de 50 m · Mediano: 50 a {UMBRAL_GRANDE_M} m · Grande: más de {UMBRAL_GRANDE_M} m",
)
dist_max_total = float(np.ceil(df["distancia_lunar"].max()))
dist_max = st.sidebar.slider(
    "Distancia máxima (distancias lunares)", 1.0, max(dist_max_total, 2.0), max(dist_max_total, 2.0)
)
solo_peligrosos = st.sidebar.checkbox("Solo potencialmente peligrosos")

if not (isinstance(rango, (tuple, list)) and len(rango) == 2):
    st.info("Elige la fecha final del rango en la barra lateral.")
    st.stop()

f = df[
    (df["fecha"].dt.date >= rango[0])
    & (df["fecha"].dt.date <= rango[1])
    & (df["clase"].isin(clases))
    & (df["distancia_lunar"] <= dist_max)
]
if solo_peligrosos:
    f = f[f["peligroso"]]

if f.empty:
    st.warning("No hay asteroides con los filtros elegidos. Amplía el rango de fechas o quita algún filtro.")
    st.stop()

# ----------------------------------------------------------------------------
# Indicadores
# ----------------------------------------------------------------------------
n_pel = int(f["peligroso"].sum())
m1, m2, m3, m4 = st.columns(4)
m1.metric("Asteroides observados", f"{len(f):,}")
m2.metric("Velocidad promedio", f"{f['velocidad_kms'].mean():.1f} km/s")
m3.metric("Aproximación más cercana", f"{f['distancia_lunar'].min():.1f} dist. lunares")
m4.metric("Potencialmente peligrosos", f"{n_pel} ({n_pel / len(f):.0%})")

st.divider()


def estilo(chart):
    return (chart.configure_axis(labelColor="#444", titleColor="#222")
                 .configure_title(anchor="start", fontSize=15, color="#222"))


col_a, col_b = st.columns(2)
col_c, col_d = st.columns(2)

# ---- 1) DISTRIBUCIÓN: ¿cómo se reparten los tamaños? ¿hay casos extremos? ----
with col_a:
    d = f["diametro_m"]
    bordes = np.logspace(np.log10(d.min() * 0.99), np.log10(d.max() * 1.01), 21)
    cuentas, _ = np.histogram(d, bins=bordes)
    h = pd.DataFrame({"x0": bordes[:-1], "x1": bordes[1:], "n": cuentas})
    h["grupo"] = np.where(h["x0"] >= UMBRAL_GRANDE_M, "grande", "resto")
    h["cero"] = 0
    n_grandes = int((d >= UMBRAL_GRANDE_M).sum())
    titulo = (f"La mitad mide menos de {d.median():.0f} m; "
              f"{n_grandes} de {len(d)} ({n_grandes / len(d):.0%}) superan los {UMBRAL_GRANDE_M} m")
    g1 = (alt.Chart(h, title=titulo).mark_rect(stroke="white", strokeWidth=0.5)
          .encode(
              x=alt.X("x0:Q", scale=alt.Scale(type="log", domain=[float(bordes[0]), float(bordes[-1])]),
                      title="Diámetro estimado (m, escala logarítmica)"),
              x2="x1:Q",
              y=alt.Y("n:Q", title="Número de asteroides"),
              y2="cero:Q",
              color=alt.Color("grupo:N", legend=None,
                              scale=alt.Scale(domain=["resto", "grande"], range=[GRIS, AZUL])),
              tooltip=[alt.Tooltip("x0:Q", title="Desde (m)", format=".0f"),
                       alt.Tooltip("x1:Q", title="Hasta (m)", format=".0f"),
                       alt.Tooltip("n:Q", title="Asteroides")],
          ).properties(width="container", height=300))
    st.altair_chart(estilo(g1))

# ---- 2) COMPARACIÓN: ¿qué clase de tamaño es más veloz? ----
with col_b:
    c = (f.groupby("clase", observed=True)["velocidad_kms"].mean().reset_index())
    top = c.loc[c["velocidad_kms"].idxmax()]
    c["destacar"] = np.where(c["clase"] == top["clase"], "top", "resto")
    titulo = f"Los asteroides de clase {top['clase'].lower()} son los más veloces: {top['velocidad_kms']:.1f} km/s en promedio"
    base = alt.Chart(c, title=alt.TitleParams(titulo, subtitle=[""], anchor="start"))
    barras = base.mark_bar().encode(
        x=alt.X("clase:N", sort=ORDEN_CLASES, title="Clase de tamaño", axis=alt.Axis(labelAngle=0)),
        y=alt.Y("velocidad_kms:Q", title="Velocidad promedio (km/s)"),
        color=alt.Color("destacar:N", legend=None,
                        scale=alt.Scale(domain=["resto", "top"], range=[GRIS, AZUL])),
        tooltip=[alt.Tooltip("clase:N", title="Clase"),
                 alt.Tooltip("velocidad_kms:Q", title="km/s", format=".1f")],
    )
    etiquetas = base.mark_text(dy=-8, color="#222").encode(
        x=alt.X("clase:N", sort=ORDEN_CLASES), y="velocidad_kms:Q",
        text=alt.Text("velocidad_kms:Q", format=".1f"))
    g2 = (barras + etiquetas).properties(width="container", height=300)
    st.altair_chart(estilo(g2))

# ---- 3) RELACIÓN: ¿tamaño y distancia se mueven juntos? ----
with col_c:
    f3 = f.assign(
        categoria=np.where(f["peligroso"], "Potencialmente peligroso", "Resto"),
        log_diam=np.log10(f["diametro_m"]),
    )
    # Spearman = correlación de Pearson sobre los rangos (así no hace falta scipy)
    rho = f3["distancia_lunar"].rank().corr(f3["log_diam"].rank()) if len(f3) > 2 else np.nan
    if pd.isna(rho):
        titulo = "No hay suficientes datos para medir la relación entre tamaño y distancia"
    elif abs(rho) < 0.2:
        titulo = f"Tamaño y distancia casi no se relacionan (ρ = {rho:.2f})"
    else:
        sentido = "se alejan más" if rho > 0 else "pasan más cerca"
        titulo = f"Los asteroides más grandes {sentido} de la Tierra (ρ = {rho:.2f})"
    dom_x = [float(f3["distancia_lunar"].min()) * 0.8, float(f3["distancia_lunar"].max()) * 1.25]
    dom_y = [float(f3["diametro_m"].min()) * 0.8, float(f3["diametro_m"].max()) * 1.25]
    g3 = (alt.Chart(f3, title=titulo).mark_circle(size=55, opacity=0.7)
          .encode(
              x=alt.X("distancia_lunar:Q", scale=alt.Scale(type="log", domain=dom_x),
                      title="Distancia mínima a la Tierra (distancias lunares, escala log.)"),
              y=alt.Y("diametro_m:Q", scale=alt.Scale(type="log", domain=dom_y),
                      title="Diámetro estimado (m, escala log.)"),
              color=alt.Color("categoria:N", title=None,
                              scale=alt.Scale(domain=["Resto", "Potencialmente peligroso"], range=[GRIS, AZUL]),
                              legend=alt.Legend(orient="top")),
              tooltip=[alt.Tooltip("nombre:N", title="Asteroide"),
                       alt.Tooltip("diametro_m:Q", title="Diámetro (m)", format=".0f"),
                       alt.Tooltip("distancia_lunar:Q", title="Distancia (dist. lunares)", format=".1f")],
          ).properties(width="container", height=300))
    st.altair_chart(estilo(g3))

# ---- 4) EVOLUCIÓN: ¿cuántos asteroides por día? ----
with col_d:
    dias = pd.date_range(rango[0], rango[1], freq="D")
    serie = (f.groupby(f["fecha"].dt.normalize()).size()
              .reindex(dias, fill_value=0).rename_axis("fecha").reset_index(name="n"))
    pico = serie.loc[serie["n"].idxmax()]
    titulo = f"El {pico['fecha']:%d/%m} fue el día con más aproximaciones: {int(pico['n'])} asteroides"
    linea = alt.Chart(serie, title=titulo).mark_line(color=GRIS, strokeWidth=2).encode(
        x=alt.X("fecha:T", title="Fecha de máximo acercamiento", axis=alt.Axis(format="%d/%m")),
        y=alt.Y("n:Q", title="Asteroides por día (núm.)", scale=alt.Scale(domainMin=0)),
    )
    punto = alt.Chart(serie[serie["fecha"] == pico["fecha"]]).mark_circle(color=AZUL, size=140).encode(
        x="fecha:T", y="n:Q",
        tooltip=[alt.Tooltip("fecha:T", title="Fecha", format="%d/%m/%Y"),
                 alt.Tooltip("n:Q", title="Asteroides")])
    g4 = (linea + punto).properties(width="container", height=300)
    st.altair_chart(estilo(g4))
