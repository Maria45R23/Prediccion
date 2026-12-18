"""
Interfaz Streamlit del módulo de análisis y predicción de tiempos de espera
(IAJU - proyecto "Brigadas administrativas").

Ejecutar con Iniciar.bat (Windows) o, desde la raíz del proyecto:
    python -m streamlit run app.py

Modos de uso (variable de entorno IAJU_MODO, la define Iniciar.bat):
  - institucional (por defecto): nunca carga datos ni modelos sintéticos; solo
    predice con un modelo entrenado con datos REALES que cumpla los criterios.
  - demostracion: datos y modelo sintéticos para capacitación.

La lógica vive en `src/`; esta interfaz solo presenta resultados. Los archivos
cargados se procesan en memoria y no se guardan. No se muestran registros
individuales; los responsables aparecen anonimizados. No se cargan modelos desde
la interfaz.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent))

import config as cfg  # noqa: E402
from src import areas as ar  # noqa: E402
from src import exportar as ex  # noqa: E402
from src import graficas as gr  # noqa: E402
from src import servicios as sv  # noqa: E402
from src.analytics import NOTA_UNIDAD, TODAS_LAS_AREAS, TODOS_LOS_TURNOS, avisos_origen  # noqa: E402
from src.model import NOMBRE_METODO, NOTA_RANGO, ErrorModelo  # noqa: E402
from src.plantilla import crear_plantilla  # noqa: E402

TITULO = "Análisis y predicción de tiempos de espera"
SUBTITULO = "Instituto Aguascalentense de la Juventud · Proyecto «Brigadas administrativas»"

SECCIONES = [
    "Inicio",
    "Carga y validación de datos",
    "Análisis descriptivo",
    "Predicción de tiempos de espera",
    "Entrenamiento y evaluación",
    "Configuración de áreas",
]
ORIGENES_SUBIDA = [cfg.ORIGEN_DESCONOCIDO, cfg.ORIGEN_REAL, cfg.ORIGEN_SINTETICO]

NOMBRES_COLUMNAS = {
    cfg.COL_AREA: "Área", cfg.COL_TURNO: "Turno", cfg.COL_ASISTENCIA: "Asistencia",
    cfg.COL_RESPONSABLE: "Responsable", "solicitudes": "Solicitudes",
    "porcentaje": "Porcentaje (%)", "n": "Solicitudes (n)", "promedio": "Promedio (días)",
    "mediana": "Mediana (días)", "minimo": "Mínimo (días)", "maximo": "Máximo (días)",
    "observacion": "Observación", "total": "Total",
}

EXPLICA_MAE = ("**Error medio (MAE):** en promedio, cuántos días se equivocó cada método "
               "al estimar la espera de las solicitudes más recientes. Menor es mejor.")
EXPLICA_COBERTURA = ("**Cobertura del rango:** de cada 100 solicitudes recientes, cuántas "
                     "tuvieron una espera real dentro del rango orientativo.")

CSS = """
<style>
.banda-modo {padding:0.55rem 0.9rem;border-radius:6px;font-weight:600;margin-bottom:0.8rem;}
.modo-inst {background:#E8EEF5;color:#1F4E79;border-left:6px solid #1F4E79;}
.modo-demo {background:#FFF4E0;color:#8A4B00;border-left:6px solid #E07A1F;}
div[data-testid="stMetric"] {background:#F7F9FB;border:1px solid #E3E8EE;border-radius:8px;
  padding:0.5rem 0.8rem;}
h1, h2, h3 {color:#1F4E79;}
</style>
"""


# ------------------------------------------------------------ Estado
def _estado_inicial() -> None:
    ss = st.session_state
    if "datos" not in ss:
        if sv.es_demostracion():
            ss.datos = sv.cargar_sintetico_incluido()
            ss.datos_automaticos = True     # se avisa en pantalla: nunca es silencioso
        else:
            ss.datos = None                  # modo institucional: nada se carga solo
            ss.datos_automaticos = False
    ss.setdefault("modelo_sesion", None)
    ss.setdefault("modelo_sesion_archivo", "")
    ss.setdefault("prediccion", None)
    ss.setdefault("prediccion_hasta", None)
    ss.setdefault("mensaje_modelo", None)
    ss.setdefault("exportes", None)


@st.cache_resource(show_spinner=False)
def _modelo_distribuido_cacheado(ruta: str, marca: float) -> sv.EstadoModelo:
    return sv.estado_modelo_distribuido(Path(ruta))


def estado_modelo() -> sv.EstadoModelo:
    ruta = Path(cfg.MODEL_PATH)
    marca = ruta.stat().st_mtime if ruta.is_file() else -1.0
    return _modelo_distribuido_cacheado(str(ruta), marca)


def estado_institucional() -> sv.EstadoInstitucional:
    return sv.estado_modelo_institucional(Path(cfg.MODEL_PATH_INSTITUCIONAL))


def _datos() -> sv.DatosCargados | None:
    return st.session_state.datos


def _sin_datos() -> bool:
    if _datos() is None:
        st.info("No hay datos cargados. Vaya a «Carga y validación de datos» y cargue su "
                "archivo de Excel o CSV. Por privacidad, los datos se borran al cerrar o "
                "recargar la página.")
        return True
    return False


def _banda_modo() -> None:
    if sv.es_demostracion():
        st.markdown('<div class="banda-modo modo-demo">MODO DEMOSTRACIÓN · datos y modelo '
                    'ficticios, solo para capacitación</div>', unsafe_allow_html=True)
    else:
        st.markdown('<div class="banda-modo modo-inst">MODO INSTITUCIONAL · solo datos y '
                    'modelos reales</div>', unsafe_allow_html=True)


# ------------------------------------------------------------ Utilidades UI
def _tabla(df: pd.DataFrame) -> pd.DataFrame:
    """Copia para mostrar: nombres en español y 1 decimal."""
    t = df.copy()
    for c in t.columns:
        if pd.api.types.is_float_dtype(t[c]):
            t[c] = t[c].round(1)
    return t.rename(columns=lambda c: NOMBRES_COLUMNAS.get(c, c))


def _figura(fig, mensaje_vacio: str = "No hay datos suficientes para graficar.") -> None:
    if fig is None:
        st.info(mensaje_vacio)
        return
    st.pyplot(fig)
    gr.cerrar(fig)


def _pct(valor) -> str:
    return "—" if valor is None or pd.isna(valor) else f"{valor:.1f} %"


def _avisos_de_datos(origen: str) -> None:
    for aviso in avisos_origen(origen):
        st.warning(aviso)


def _lineas(lineas: list[str]) -> None:
    """Lista con viñetas; respeta las sublistas ("  - ...") de src/analytics.py."""
    if lineas:
        st.markdown("\n".join(
            f"    - {l.strip()[2:]}" if l.startswith("  - ") else f"- {l.strip()}"
            for l in lineas))


def _barra_lateral(estado: sv.EstadoModelo) -> tuple[str, bool]:
    with st.sidebar:
        st.markdown("### IAJU · Tiempos de espera")
        _banda_modo()
        seccion = st.radio("Navegación", SECCIONES, key="seccion")
        avanzado = st.toggle("Opciones avanzadas", key="avanzado",
                             help="Muestra detalles técnicos del modelo y opciones de entrenamiento.")
        st.divider()
        datos = _datos()
        st.markdown("**Datos analizados**")
        if datos is None:
            st.caption("Ninguno cargado")
        else:
            st.caption(f"Archivo: {datos.carga.nombre_archivo}")
            st.caption(f"Origen: {sv.etiqueta_origen(datos.origen)}")
            st.caption("Estado: " + ("válido" if datos.carga.valido else "no válido"))
        st.markdown("**Modelo predictivo**")
        if sv.es_demostracion():
            st.caption("Demostración: " + ("disponible" if estado.disponible else "no disponible"))
            if st.session_state.modelo_sesion is not None:
                st.caption("De sesión: disponible (solo en memoria)")
        else:
            ei = estado_institucional()
            if ei.utilizable:
                st.caption(f"Institucional: disponible · actualizado "
                           f"{ei.modelo.fecha_entrenamiento[:10]}")
            else:
                st.caption("Institucional: no disponible")
        st.caption("Prototipo de estadías profesionales. Funciona solo en este equipo.")
    return seccion, avanzado


# ------------------------------------------------------------ A. Inicio
def seccion_inicio(estado: sv.EstadoModelo) -> None:
    st.title(TITULO)
    st.caption(SUBTITULO)
    _banda_modo()
    datos = _datos()
    if datos is not None and datos.origen == cfg.ORIGEN_SINTETICO:
        st.warning(cfg.AVISO_SINTETICO)
    if st.session_state.get("datos_automaticos"):
        st.info("Se cargaron automáticamente los datos de demostración (ficticios).")

    st.markdown(
        "Esta herramienta ayuda a **analizar las solicitudes de atención** de Nutrición, "
        "Fisioterapia y Psicología y a **estimar los días de espera** hasta la primera "
        "atención según el área y el turno.")
    st.markdown("**Cómo usarla:** 1) cargue su archivo en «Carga y validación de datos» "
                "(puede descargar ahí la plantilla de Excel); 2) revise los resultados en "
                "«Análisis descriptivo» y descárguelos en Excel o PDF; 3) consulte la "
                "estimación en «Predicción de tiempos de espera».")

    st.subheader("Estado actual")
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**Datos analizados**")
        if datos is None:
            st.markdown("- Ninguno cargado")
        else:
            filas = (f"\n- Solicitudes (filas): **{len(datos.carga.df)}**"
                     if datos.carga.valido else "")
            st.markdown(f"- Archivo: `{datos.carga.nombre_archivo}`\n"
                        f"- Origen declarado: **{sv.etiqueta_origen(datos.origen)}**\n"
                        f"- Validación: **{'válido' if datos.carga.valido else 'no válido'}**"
                        + filas)
    with c2:
        if sv.es_demostracion():
            st.markdown("**Modelo de demostración**")
            if estado.disponible:
                m = estado.modelo
                st.markdown(f"- Estado: **disponible**\n"
                            f"- Origen de entrenamiento: **{sv.etiqueta_origen(m.origen)}**\n"
                            f"- Método: {NOMBRE_METODO[m.metodo]}\n"
                            f"- Actualizado: {m.fecha_entrenamiento or '—'}")
            else:
                st.error("El modelo no está disponible: " + estado.error)
        else:
            st.markdown("**Modelo institucional**")
            ei = estado_institucional()
            if ei.utilizable:
                m = ei.modelo
                st.markdown(f"- Estado: **disponible**\n"
                            f"- Método: {NOMBRE_METODO[m.metodo]}\n"
                            f"- Actualizado: {m.fecha_entrenamiento}\n"
                            f"- Datos hasta: {m.metricas.get('datos_hasta', '—')}")
            else:
                st.warning("La predicción está desactivada: " + " ".join(ei.motivos))

    st.info(cfg.AVISO_NO_VALIDADO + " " + NOTA_UNIDAD)
    st.caption("Prototipo de estadías profesionales. No es un sistema oficial ni cuenta con "
               "aprobación institucional.")


# ------------------------------------------------------------ B. Carga
def seccion_carga() -> None:
    st.header("Carga y validación de datos")
    st.caption("Los archivos se procesan en memoria y no se guardan en el equipo. Las "
               "columnas personales (nombre, teléfono, CURP, correo, domicilio) se descartan "
               "al leer.")
    st.download_button("Descargar plantilla de Excel", data=crear_plantilla(),
                       file_name="plantilla_solicitudes_IAJU.xlsx", key="btn_plantilla",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

    opciones = (["Archivo sintético incluido", "Subir archivo CSV o XLSX"]
                if sv.es_demostracion() else ["Subir archivo CSV o XLSX"])
    fuente = st.radio("Fuente de datos", opciones, horizontal=True, key="fuente")

    if fuente == "Archivo sintético incluido":
        st.caption(f"Archivo: `{cfg.SYNTHETIC_CSV.name}` · Origen: Sintético (ficticio)")
        if st.button("Cargar archivo sintético", type="primary", key="btn_cargar_sintetico"):
            st.session_state.datos = sv.cargar_sintetico_incluido()
            st.session_state.datos_automaticos = False
            st.session_state.prediccion = None
            st.session_state.exportes = None
            st.rerun()          # actualiza también la barra lateral
    else:
        archivo = st.file_uploader("Archivo de solicitudes (.xlsx o .csv)", type=["csv", "xlsx"],
                                   key="archivo_subido")
        origen = st.selectbox(
            "¿De dónde provienen los datos?", ORIGENES_SUBIDA, key="origen_subida",
            format_func=sv.etiqueta_origen,
            help="Elija «Real» solo si son registros reales del IAJU. Con «Desconocido» se "
                 "pueden analizar, pero no entrenar el modelo.")
        if st.button("Cargar y validar", type="primary", key="btn_cargar_archivo",
                     disabled=archivo is None):
            st.session_state.datos = sv.cargar_subida(archivo, nombre_archivo=archivo.name,
                                                      origen=origen)
            st.session_state.datos_automaticos = False
            st.session_state.prediccion = None
            st.session_state.exportes = None
            st.rerun()          # actualiza también la barra lateral

    if _sin_datos():
        return
    carga = _datos().carga
    st.subheader("Resultado de la validación")
    st.markdown(f"Archivo: `{carga.nombre_archivo}` · Origen declarado: "
                f"**{sv.etiqueta_origen(carga.origen)}**")
    _avisos_de_datos(carga.origen)

    disp = sv.disponibilidad(carga)
    if carga.valido:
        st.success("El archivo es VÁLIDO.")
    else:
        st.error("El archivo NO es válido. Corrija los errores en su archivo y vuelva a cargarlo.")

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Registros leídos", disp.n_filas if carga.valido else carga.validacion.n_filas)
    c2.metric("Con ambas fechas", disp.n_filas_con_ambas_fechas)
    c3.metric("Errores", len(carga.validacion.errores))
    c4.metric("Advertencias", len(carga.validacion.advertencias))
    st.caption(f"Tipo de archivo: {disp.descripcion_tipo}")

    for e in carga.validacion.errores:
        st.error(e)
    for a in carga.validacion.advertencias:
        st.warning(a)
    if carga.cambios:
        with st.expander(f"Correcciones automáticas y cambios al leer ({len(carga.cambios)}) — "
                         "el archivo original no se modifica", expanded=not carga.valido):
            _lineas(carga.cambios)

    st.subheader("Análisis disponibles")
    filas = [{"Análisis": nombre, "Disponible": "Sí" if ok else "No",
              "Detalle": "" if ok else motivo}
             for nombre, (ok, motivo) in disp.analisis.items()]
    filas.append({"Análisis": "Entrenamiento del predictor",
                  "Disponible": "Sí" if disp.entrenable else "No",
                  "Detalle": disp.motivo_entrenamiento})
    st.dataframe(pd.DataFrame(filas), hide_index=True)
    if carga.valido:
        st.caption("Columnas cargadas: " + ", ".join(carga.df.columns.astype(str)) +
                   ". Por privacidad no se muestran los registros.")


# ------------------------------------------------------------ C. Análisis
def _analisis_asistencia(r) -> None:
    if not r.disponible:
        st.info(f"Análisis no disponible: {r.motivo}")
        _lineas(r.lineas)
        return
    t = r.tabla.set_index(cfg.COL_ASISTENCIA)
    si, no = cfg.ASISTENCIA_VALORES
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Con asistencia registrada", r.resumen["n_con_dato"])
    c2.metric(si, int(t.loc[si, "solicitudes"]), _pct(t.loc[si, "porcentaje"]), delta_color="off", delta_arrow="off")
    c3.metric(no, int(t.loc[no, "solicitudes"]), _pct(t.loc[no, "porcentaje"]), delta_color="off", delta_arrow="off")
    c4.metric("Sin dato de asistencia", r.resumen["n_sin_dato"])
    c1, c2 = st.columns([3, 2])
    with c1:
        _figura(gr.grafica_categorias(r.tabla, cfg.COL_ASISTENCIA, "Asistencia",
                                      gr.COLORES_ASISTENCIA))
    with c2:
        st.dataframe(_tabla(r.tabla), hide_index=True)
        _lineas(r.lineas)
    for n in r.notas:
        st.caption(n)


def _analisis_responsables(r) -> None:
    if not r.disponible:
        st.info(f"Análisis no disponible: {r.motivo}")
        _lineas(r.lineas)
        return
    c1, c2, c3 = st.columns(3)
    c1.metric("Con responsable registrado", r.resumen["n_con_dato"])
    c2.metric("Responsables distintos", r.resumen["n_responsables"])
    c3.metric("Sin responsable", r.resumen["n_sin_dato"])
    c1, c2 = st.columns([3, 2])
    with c1:
        _figura(gr.grafica_categorias(r.tabla, cfg.COL_RESPONSABLE,
                                      "Solicitudes por responsable (anonimizado)"))
    with c2:
        st.dataframe(_tabla(r.tabla), hide_index=True)
    for n in r.notas:
        st.caption(n)


def _analisis_turnos(r) -> None:
    if not r.disponible:
        st.info(f"Análisis no disponible: {r.motivo}")
        _lineas(r.lineas)
        return
    t = r.tabla.set_index(cfg.COL_TURNO)
    cols = st.columns(len(cfg.TURNOS) + 1)
    for col, turno in zip(cols, cfg.TURNOS):
        col.metric(turno, int(t.loc[turno, "solicitudes"]), _pct(t.loc[turno, "porcentaje"]),
                   delta_color="off", delta_arrow="off")
    cols[-1].metric("Sin dato de turno", r.resumen["n_sin_dato"])
    c1, c2 = st.columns([3, 2])
    with c1:
        _figura(gr.grafica_categorias(r.tabla, cfg.COL_TURNO, "Solicitudes por turno",
                                      gr.COLORES_TURNO))
    with c2:
        st.dataframe(_tabla(r.tabla), hide_index=True)
        _lineas(r.lineas)
    if r.desglose is not None:
        st.markdown(f"**{r.titulo_desglose}**")
        c1, c2 = st.columns([3, 2])
        with c1:
            _figura(gr.grafica_turnos_por_area(r.desglose))
        with c2:
            st.dataframe(_tabla(r.desglose), hide_index=True)
    for n in r.notas:
        st.caption(n)


def _analisis_espera(r, informe) -> None:
    if r.advertencia_principal:
        st.warning(r.advertencia_principal)
    if not r.disponible:
        st.info(f"Análisis no disponible: {r.motivo}")
        _lineas(r.lineas)
        return
    tabla = r.tabla
    general = tabla[(tabla[cfg.COL_AREA] == TODAS_LAS_AREAS) & (tabla[cfg.COL_TURNO] == TODOS_LOS_TURNOS)]
    g = general.iloc[0]
    c = st.columns(5)
    c[0].metric("Solicitudes incluidas", int(g["n"]))
    c[1].metric("Promedio", f"{g['promedio']:.1f} días")
    c[2].metric("Mediana", f"{g['mediana']:.1f} días")
    c[3].metric("Mínimo", f"{g['minimo']} días")
    c[4].metric("Máximo", f"{g['maximo']} días")

    pocos = sv.grupos_con_pocos_casos(informe)
    if pocos:
        st.warning("Grupos con pocos registros (estadísticos poco fiables): " + "; ".join(pocos))

    estadistico = st.radio("Estadístico de la gráfica", ["mediana", "promedio"],
                           horizontal=True, key="estadistico_espera",
                           format_func=lambda x: x.capitalize())
    c1, c2 = st.columns([3, 2])
    with c1:
        _figura(gr.grafica_espera(tabla, estadistico))
    with c2:
        st.markdown("**Solicitudes consideradas**")
        _lineas(r.lineas)

    st.markdown("**Resultados por área y turno**")
    st.dataframe(_tabla(tabla), hide_index=True)
    for n in r.notas:
        st.caption(n)


def _exportacion(informe, info) -> None:
    st.subheader("Descargar resultados")
    st.caption("Incluye solo tablas agregadas y anonimizadas; no incluye registros "
               "individuales ni el nombre del archivo.")
    firma = (info.descripcion, _datos().carga.nombre_archivo, _datos().origen)
    exportes = st.session_state.exportes
    if exportes is None or exportes[0] != firma:
        if st.button("Preparar archivos de Excel y PDF", key="btn_preparar_exportes"):
            with st.spinner("Preparando archivos…"):
                st.session_state.exportes = (firma, ex.exportar_excel(informe, info.descripcion, sv.modo_actual()),
                                             ex.exportar_pdf(informe, info.descripcion, sv.modo_actual()))
            st.rerun()
        return
    c1, c2 = st.columns(2)
    c1.download_button("Descargar Excel", data=exportes[1], key="btn_desc_excel",
                       file_name="resultados_IAJU_anonimizados.xlsx",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    c2.download_button("Descargar PDF", data=exportes[2], key="btn_desc_pdf",
                       file_name="resultados_IAJU_anonimizados.pdf", mime="application/pdf")


def seccion_analisis() -> None:
    st.header("Análisis descriptivo")
    if _sin_datos():
        return
    carga = _datos().carga
    st.caption(f"Archivo: `{carga.nombre_archivo}` · Origen: **{sv.etiqueta_origen(carga.origen)}**")
    _avisos_de_datos(carga.origen)
    if not carga.valido:
        st.error("El archivo cargado no es válido, por lo que no se analiza. "
                 "Revise «Carga y validación de datos».")
        return

    opciones = sv.opciones_filtro(carga)
    areas = turnos = None
    if opciones:
        with st.expander("Filtros", expanded=False):
            c1, c2 = st.columns(2)
            if cfg.COL_AREA in opciones:
                areas = c1.multiselect("Área", opciones[cfg.COL_AREA],
                                       default=opciones[cfg.COL_AREA], key="filtro_area")
            if cfg.COL_TURNO in opciones:
                turnos = c2.multiselect("Turno", opciones[cfg.COL_TURNO],
                                        default=opciones[cfg.COL_TURNO], key="filtro_turno")
    informe, info = sv.analizar_con_filtros(carga, areas, turnos)
    if info.activo:
        st.info(info.descripcion)
    st.caption(NOTA_UNIDAD)
    if info.activo and info.n_filtradas == 0:
        st.warning("Ninguna solicitud cumple los filtros seleccionados.")

    tabs = st.tabs(["Asistencia", "Responsables", "Turnos", "Tiempos de espera"])
    with tabs[0]:
        _analisis_asistencia(informe.asistencia)
    with tabs[1]:
        _analisis_responsables(informe.responsables)
    with tabs[2]:
        _analisis_turnos(informe.turnos)
    with tabs[3]:
        _analisis_espera(informe.espera, informe)
    st.divider()
    _exportacion(informe, info)


# ------------------------------------------------------------ D. Predicción
def _boton_regenerar(clave: str) -> None:
    st.caption("Recuperación: vuelve a crear el modelo de DEMOSTRACIÓN con el archivo "
               "sintético incluido. No usa archivos cargados.")
    if st.button("Regenerar modelo de demostración", key=clave):
        try:
            with st.spinner("Entrenando con los datos sintéticos incluidos…"):
                sv.regenerar_modelo_distribuido()
            st.session_state.mensaje_modelo = ("ok", "Modelo de demostración regenerado y guardado.")
        except ErrorModelo as e:
            st.session_state.mensaje_modelo = ("error", str(e))
        st.rerun()


def _mostrar_mensaje_modelo() -> None:
    msg = st.session_state.get("mensaje_modelo")
    if msg:
        (st.success if msg[0] == "ok" else st.error)(msg[1])
        st.session_state.mensaje_modelo = None


def _metricas_modelo(metricas: dict, avanzado: bool) -> None:
    if not metricas:
        st.info("Este modelo no tiene métricas registradas.")
        return
    c = st.columns(3)
    c[0].metric("Error medio del método elegido",
                f"{metricas.get('mae_metodo_elegido', metricas['mae_modelo']):.2f} días")
    c[1].metric("Cobertura del rango", f"{metricas['cobertura_rango_prueba'] * 100:.0f} %")
    c[2].metric("Datos hasta", metricas.get("datos_hasta", "—"))
    st.caption(EXPLICA_MAE + " " + EXPLICA_COBERTURA)
    if metricas.get("n_pendientes"):
        prop = metricas.get("proporcion_pendientes", 0)
        texto = (f"Había {metricas['n_pendientes']} solicitudes pendientes "
                 f"({prop * 100:.0f} %) que no se usaron para entrenar; llevaban una mediana de "
                 f"{metricas.get('pendientes_mediana_dias') or 0:.0f} días esperando. Las "
                 "estimaciones pueden SUBESTIMAR la espera real.")
        (st.warning if prop >= cfg.PROPORCION_PENDIENTES_ALERTA else st.caption)(texto)
    if metricas.get("areas_excluidas"):
        st.warning("Áreas sin datos suficientes, excluidas del modelo (sin predicción): "
                   + ", ".join(metricas["areas_excluidas"]) + ".")
    if avanzado:
        c1, c2 = st.columns([3, 2])
        with c1:
            _figura(gr.grafica_mae(metricas))
        with c2:
            st.dataframe(sv.tabla_metricas(metricas), hide_index=True)
        periodo = metricas.get("periodo_meses")
        st.caption(f"Validación temporal: {metricas['n_entrenamiento']} solicitudes de "
                   f"entrenamiento (anteriores a {metricas['fecha_corte']}), "
                   f"{metricas['n_prueba']} de prueba y {metricas['n_purgadas']} excluidas para "
                   f"evitar fuga de información. Periodo usado: "
                   f"{'todos los datos' if not periodo else f'últimos {periodo} meses'} "
                   f"({metricas.get('datos_desde', '—')} a {metricas.get('datos_hasta', '—')}).")


def _formulario_prediccion(clave_modelo: str, modelo) -> None:
    with st.form("form_prediccion"):
        c1, c2 = st.columns(2)
        disponibles = modelo.areas_disponibles
        area = c1.selectbox("Área solicitada", disponibles, key="pred_area")
        turno = c2.selectbox("Turno", cfg.TURNOS, key="pred_turno")
        generar = st.form_submit_button("Generar predicción", type="primary")
    sin_datos = [a for a in cfg.AREAS if a not in modelo.areas_disponibles]
    if sin_datos:
        st.caption("Sin predicción por falta de datos históricos en este modelo: "
                   + ", ".join(sin_datos) + ".")
    if generar:
        try:
            st.session_state.prediccion = (clave_modelo, modelo.predecir(area, turno))
            st.session_state.prediccion_hasta = (modelo.metricas or {}).get("datos_hasta")
        except ErrorModelo as e:
            st.session_state.prediccion = None
            st.error(str(e))


def _resultado_prediccion(clave_modelo: str) -> None:
    datos = _datos()
    actual = st.session_state.prediccion
    if actual is None or actual[0] != clave_modelo:
        st.info("Seleccione el área y el turno y pulse «Generar predicción».")
        return
    p = actual[1]
    st.subheader(f"{p.area} · {p.turno}")
    c = st.columns(3)
    c[0].metric("Días estimados de espera", f"{p.dias_estimados} días")
    c[1].metric("Rango orientativo", f"{p.rango_min} a {p.rango_max} días")
    hasta = (st.session_state.prediccion_hasta or "—")
    c[2].metric("Datos del modelo hasta", hasta)
    st.caption(f"Método: {NOMBRE_METODO[p.metodo]}. {NOTA_RANGO}")
    st.markdown("**Origen de la información**")
    c1, c2 = st.columns(2)
    c1.markdown(f"Datos de entrenamiento del modelo: **{sv.etiqueta_origen(p.origen)}**")
    if datos is None:
        c2.markdown("Datos analizados actualmente: **ninguno cargado**")
    else:
        c2.markdown(f"Datos analizados actualmente: **{sv.etiqueta_origen(datos.origen)}** "
                    f"(`{datos.carga.nombre_archivo}`)")
    for aviso in sv.avisos_origenes(datos.origen if datos else None, p.origen, clave_modelo):
        st.warning(aviso)
    for aviso in p.avisos:
        st.warning(aviso)


def _prediccion_demo(estado: sv.EstadoModelo, avanzado: bool) -> None:
    modelos = {}
    if estado.disponible:
        modelos[sv.MODELO_DISTRIBUIDO] = (
            estado.modelo,
            f"Modelo de demostración (entrenado con datos {sv.etiqueta_origen(estado.modelo.origen).lower()})")
    if st.session_state.modelo_sesion is not None:
        m = st.session_state.modelo_sesion.modelo
        modelos[sv.MODELO_SESION] = (
            m, f"Modelo de esta sesión ({st.session_state.modelo_sesion_archivo}, "
               f"origen {sv.etiqueta_origen(m.origen).lower()})")
    if not modelos:
        st.error("No hay un modelo predictivo disponible. " + estado.error)
        _boton_regenerar("btn_regenerar_pred")
        return
    claves = list(modelos)
    clave = st.radio("Modelo a utilizar", claves, key="modelo_elegido",
                     format_func=lambda k: modelos[k][1]) if len(claves) > 1 else claves[0]
    modelo = modelos[clave][0]
    if not estado.disponible:
        st.warning("El modelo de demostración no está disponible: " + estado.error)
    st.caption(f"Modelo actualizado: {modelo.fecha_entrenamiento or '—'}")
    _formulario_prediccion(clave, modelo)
    _resultado_prediccion(clave)
    with st.expander("Calidad del modelo seleccionado"):
        _metricas_modelo(modelo.metricas, avanzado)


def _prediccion_institucional(avanzado: bool) -> None:
    ei = estado_institucional()
    if not ei.utilizable:
        st.error("La predicción institucional está desactivada porque no hay un modelo "
                 "entrenado con datos reales que cumpla los criterios de validación.")
        for motivo in ei.motivos:
            st.markdown(f"- {motivo}")
        st.caption("Un responsable puede cargar un histórico real y entrenar el modelo en "
                   "«Entrenamiento y evaluación».")
        return
    m = ei.modelo
    st.caption(f"Modelo institucional actualizado el {m.fecha_entrenamiento} · datos hasta "
               f"{m.metricas.get('datos_hasta', '—')}")
    _formulario_prediccion("institucional", m)
    _resultado_prediccion("institucional")
    with st.expander("Calidad del modelo"):
        _metricas_modelo(m.metricas, avanzado)


def seccion_prediccion(estado: sv.EstadoModelo, avanzado: bool) -> None:
    st.header("Predicción de tiempos de espera")
    _mostrar_mensaje_modelo()
    if sv.es_demostracion():
        _prediccion_demo(estado, avanzado)
    else:
        _prediccion_institucional(avanzado)
    st.caption("Limitaciones: el predictor solo usa área y turno; el responsable, la "
               "asistencia, las fechas y los datos personales no se usan para predecir. "
               "Aprende solo de solicitudes ya atendidas, por lo que puede subestimar la espera.")


# ------------------------------------------------------------ E. Entrenamiento
def _bloque_modelo(titulo: str, modelo, avanzado: bool, avisos_extra=()) -> None:
    st.markdown(f"#### {titulo}")
    st.markdown(f"- Origen de entrenamiento: **{sv.etiqueta_origen(modelo.origen)}**\n"
                f"- Método seleccionado: **{NOMBRE_METODO[modelo.metodo]}**\n"
                f"- Actualizado: {modelo.fecha_entrenamiento or '—'}")
    if avanzado and modelo.versiones:
        st.caption("Versiones de entrenamiento: " +
                   ", ".join(f"{k} {v}" for k, v in modelo.versiones.items()))
    for a in avisos_extra:
        st.warning(a)
    if modelo.origen == cfg.ORIGEN_SINTETICO:
        st.warning(cfg.AVISO_SINTETICO)
    _metricas_modelo(modelo.metricas, avanzado)


def _guardar_institucional() -> None:
    resultado = st.session_state.modelo_sesion
    motivos = sv.evaluar_criterios_institucionales(resultado.modelo)
    st.markdown("**Criterios para uso institucional**")
    if motivos:
        st.warning("Este modelo NO puede guardarse como institucional: " + " ".join(motivos))
        return
    st.success("El modelo cumple los criterios de validación para uso institucional.")
    if st.checkbox("Confirmo que los datos son reales y autorizados por el IAJU",
                   key="confirmar_guardar_inst"):
        if st.button("Guardar como modelo institucional", type="primary", key="btn_guardar_inst"):
            try:
                ruta, respaldo = sv.guardar_modelo_institucional(resultado)
                texto = "Modelo institucional guardado."
                if respaldo:
                    texto += f" El modelo anterior se respaldó como {respaldo.name}."
                st.session_state.mensaje_modelo = ("ok", texto)
            except ErrorModelo as e:
                st.session_state.mensaje_modelo = ("error", str(e))
            st.rerun()


def seccion_entrenamiento(estado: sv.EstadoModelo, avanzado: bool) -> None:
    st.header("Entrenamiento y evaluación")
    _mostrar_mensaje_modelo()
    st.caption("Se comparan tres métodos (mediana por área, mediana por área y turno y "
               "Gradient Boosting) con las solicitudes más recientes, y se elige el de menor "
               "error. " + EXPLICA_MAE)

    if sv.es_demostracion():
        if estado.disponible:
            _bloque_modelo("Modelo de demostración", estado.modelo, avanzado)
        else:
            st.error("El modelo de demostración no está disponible: " + estado.error)
            _boton_regenerar("btn_regenerar_entr")
    else:
        ei = estado_institucional()
        if ei.modelo is not None:
            _bloque_modelo("Modelo institucional actual", ei.modelo, avanzado)
        if not ei.utilizable:
            st.warning("Predicción institucional desactivada: " + " ".join(ei.motivos))
        if avanzado and sv.listar_respaldos():
            st.caption("Respaldos guardados: " + ", ".join(p.name for p in sv.listar_respaldos()[:5]))

    if st.session_state.modelo_sesion is not None:
        st.divider()
        _bloque_modelo(f"Modelo entrenado en esta sesión ({st.session_state.modelo_sesion_archivo})",
                       st.session_state.modelo_sesion.modelo, avanzado, [sv.AVISO_MODELO_SESION])
        if not sv.es_demostracion():
            _guardar_institucional()
        if st.button("Descartar modelo de la sesión", key="btn_descartar"):
            st.session_state.modelo_sesion = None
            st.session_state.prediccion = None
            st.rerun()

    st.divider()
    st.subheader("Entrenar con los datos cargados")
    datos = _datos()
    if datos is None:
        st.info("Cargue primero un archivo histórico con fechas.")
        return
    st.markdown(f"Datos cargados: `{datos.carga.nombre_archivo}` · Origen: "
                f"**{sv.etiqueta_origen(datos.origen)}**")
    motivo = sv.motivo_no_entrenable(datos.carga)
    if motivo:
        st.warning("No se puede entrenar con estos datos: " + motivo)
    else:
        st.caption("El entrenamiento es una acción explícita. El resultado se guarda en "
                   "memoria; en modo institucional puede guardarse después si cumple los criterios.")
    meses = None
    if avanzado:
        meses = st.selectbox("Periodo de datos para entrenar", cfg.PERIODOS_ENTRENAMIENTO_MESES,
                             key="periodo_meses",
                             format_func=lambda m: "Todos los datos" if m is None else f"Últimos {m} meses",
                             help="Usar solo los meses recientes ayuda si la espera cambió con el tiempo.")
    if st.button("Entrenar y evaluar", type="primary", disabled=bool(motivo), key="btn_entrenar"):
        try:
            with st.spinner("Entrenando y evaluando…"):
                resultado = sv.entrenar_en_sesion(datos, meses_recientes=meses)
            st.session_state.modelo_sesion = resultado
            st.session_state.modelo_sesion_archivo = datos.carga.nombre_archivo
            st.session_state.prediccion = None
            st.session_state.mensaje_modelo = (
                "ok", "Entrenamiento completado. Consulte el modelo de esta sesión arriba.")
        except ErrorModelo as e:
            st.session_state.mensaje_modelo = ("error", "No se pudo entrenar: " + str(e))
        st.rerun()

    if sv.es_demostracion() and datos.es_sintetico_incluido and estado.disponible and avanzado:
        with st.expander("Regenerar el modelo de demostración"):
            st.caption("Reemplaza `models/modelo_espera.joblib` con un modelo entrenado con el "
                       "archivo sintético incluido.")
            if st.checkbox("Confirmo que deseo reemplazar el modelo de demostración",
                           key="confirmar_regenerar"):
                _boton_regenerar("btn_regenerar_avanzado")


# ------------------------------------------------------------ F. Configuración de áreas
def seccion_areas() -> None:
    st.header("Configuración de áreas")
    _mostrar_mensaje_modelo()
    modo = "demostración" if sv.es_demostracion() else "institucional"
    st.caption(f"Las áreas agregadas aquí se guardan en este equipo solo para el modo {modo}. "
               "Se usan en la validación de archivos, los filtros, los análisis, los reportes, "
               "la plantilla y el entrenamiento. Un área nueva solo tendrá predicción cuando el "
               "modelo se entrene con suficientes datos históricos de esa área.")
    st.dataframe(pd.DataFrame({
        "Área": cfg.AREAS,
        "Tipo": ["Inicial" if a in cfg.AREAS_BASE else "Agregada" for a in cfg.AREAS]}),
        hide_index=True)
    nombre = st.text_input("Nombre de la nueva área", key="nueva_area", max_chars=ar.LONGITUD_MAX)
    autorizado = st.checkbox("Confirmo que estoy autorizado por el IAJU para agregar áreas",
                             key="confirmar_area")
    if st.button("Agregar área", type="primary", key="btn_agregar_area", disabled=not autorizado):
        try:
            agregada = ar.agregar(nombre, sv.modo_actual())
            st.session_state.mensaje_modelo = ("ok", f"Área «{agregada}» agregada y guardada.")
            st.session_state.exportes = None
        except ar.ErrorAreas as e:
            st.session_state.mensaje_modelo = ("error", str(e))
        st.rerun()
    st.caption("Las áreas no se pueden eliminar desde la aplicación; los turnos no se modifican.")


# ------------------------------------------------------------ Principal
def main() -> None:
    st.set_page_config(page_title="IAJU · Tiempos de espera", page_icon="📊", layout="wide")
    st.markdown(CSS, unsafe_allow_html=True)
    _estado_inicial()
    error_areas = ar.aplicar(sv.modo_actual())      # áreas agregadas para este modo
    if error_areas:
        st.error(error_areas)
    # En modo institucional el modelo sintético ni siquiera se abre
    estado = (estado_modelo() if sv.es_demostracion() else
              sv.EstadoModelo(disponible=False, ruta=Path(cfg.MODEL_PATH),
                              error="No aplica en modo institucional."))
    seccion, avanzado = _barra_lateral(estado)
    if seccion == SECCIONES[0]:
        seccion_inicio(estado)
    elif seccion == SECCIONES[1]:
        seccion_carga()
    elif seccion == SECCIONES[2]:
        seccion_analisis()
    elif seccion == SECCIONES[3]:
        seccion_prediccion(estado, avanzado)
    elif seccion == SECCIONES[4]:
        seccion_entrenamiento(estado, avanzado)
    else:
        seccion_areas()


main()
