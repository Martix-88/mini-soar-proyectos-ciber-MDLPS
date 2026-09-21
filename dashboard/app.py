"""
Mini-SOAR dashboard — esqueleto inicial (Fase 0 / arranque de Fase 6).

Este placeholder solo confirma que la app arranca y que puede
encontrar la base de datos. El contenido real (línea temporal de
incidentes, IPs bloqueadas, métricas...) se añade en la Fase 6.
"""

import os
import sqlite3
import streamlit as st

st.set_page_config(page_title="Mini-SOAR Dashboard", layout="wide")

DATABASE_PATH = os.getenv("DATABASE_PATH", "./db/soar.db")

st.title(" Mini-SOAR — Panel de Control ")
st.caption("Esqueleto inicial: aquí irán el timeline de incidentes, IPs bloqueadas y métricas (Fase 6).")

if os.path.exists(DATABASE_PATH):
    conn = sqlite3.connect(DATABASE_PATH)
    tablas = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    st.write("Tablas encontradas en la base de datos:", [t[0] for t in tablas])
else:
    st.warning(f"Todavía no existe la base de datos en {DATABASE_PATH}. "
               f"Arrancará en cuanto el backend reciba su primer evento.")