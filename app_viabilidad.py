"""
Aplicativo didáctico: modelo de viabilidad financiera de un proyecto (Colombia).
Curso: Evaluación Financiera de Proyectos (especialización).

Ejecutar (Windows):  py -m streamlit run app_viabilidad.py
"""
import io
import json
from dataclasses import asdict

import altair as alt
import pandas as pd
import streamlit as st

from viabilidad_core import (TARIFAS_ARL, TIPOS_ACTIVO, Supuestos, TarifasNomina, calcular,
                             completar_parametros, equilibrio_vpn, num, pct, pesos, tornado)

st.set_page_config(page_title="Viabilidad financiera de proyectos", page_icon="📊", layout="wide")
AZUL, NARANJA, VERDE, ROJO, GRIS = "#257de0", "#f47230", "#00a37a", "#d64545", "#8a8f98"


# ====================================================================== utilidades de interfaz
def a_registros(df, numericas=()):
    """DataFrame editado → lista de diccionarios sin filas vacías ni NaN."""
    df = df.dropna(how="all").copy()
    for c in numericas:
        if c in df:
            df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0)
    return [{k: (None if pd.isna(v) else v) for k, v in r.items()} for r in df.to_dict("records")]


def tabla(filas: dict, cols, dec=0, negrilla=(), gris=()):
    df = pd.DataFrame(filas, index=cols).T

    def estilo(f):
        if f.name in negrilla:
            return ["font-weight: bold; background-color: rgba(37,125,224,0.10)"] * len(f)
        if f.name in gris:
            return ["color: gray; font-style: italic"] * len(f)
        return [""] * len(f)
    st.dataframe(df.style.apply(estilo, axis=1).format(lambda x: "" if x is None or x == "" else num(x, dec)),
                 width="stretch")
    return df


def pct_in(label, valor, minv=-100.0, maxv=100.0, paso=0.5, ayuda=None, key=None):
    return st.number_input(label, minv, maxv, float(round(valor * 100, 4)), paso, help=ayuda, key=key) / 100


def nota(texto):
    st.caption(texto)


# ====================================================================== escenario (guardar / cargar)
base = asdict(Supuestos())
with st.sidebar:
    st.title("📊 Viabilidad financiera")
    st.caption("Modelo didáctico. Valores en pesos colombianos (COP) corrientes.")
    archivo = st.file_uploader("Cargar un escenario guardado (.json)", type="json")
ini = dict(base)
if archivo is not None:
    try:
        cargado = json.load(archivo)
        ini.update({k: v for k, v in cargado.items() if k in base})
        if "tarifas" in cargado:
            ini["tarifas"] = {**base["tarifas"], **cargado["tarifas"]}
    except Exception as e:  # noqa: BLE001
        st.sidebar.error(f"No se pudo leer el archivo: {e}")

with st.sidebar:
    nombre = st.text_input("Nombre del proyecto", ini["nombre"])
    anio_inicio = st.number_input("Primer año de operación", 2024, 2040, int(ini["anio_inicio"]))
    n = st.slider("Horizonte de evaluación (años)", 3, 10, int(ini["n"]))
    t = pct_in("Impuesto de renta (%)", ini["t"], 0.0, 60.0, 1.0,
               "Personas jurídicas: 35 % (art. 240 E.T.). Ajuste si el proyecto tiene un régimen especial.")
    st.divider()
    st.markdown("**Colores de las tablas**")
    st.caption("Las tablas editables tienen fondo blanco: escriba sobre ellas, agregue filas con ➕ o "
               "bórrelas seleccionando la fila. Los resultados se recalculan solos.")

st.title(f"Modelo de viabilidad financiera · {nombre}")

tabs = st.tabs(["🏁 Cómo usar", "1. Parámetros Colombia", "2. Mercado y precios", "3. Inversión",
                "4. Nómina", "5. Costos y gastos fijos", "6. Financiación y WACC", "7. Resultados",
                "8. Punto de equilibrio", "9. Sensibilidad", "💾 Guardar y descargar"])

# ====================================================================== 0. Cómo usar
with tabs[0]:
    st.markdown("""
### Ruta de trabajo
Llene las pestañas **1 a 6** en orden; las pestañas **7 a 9** muestran los resultados.

| Paso | Pestaña | Qué hace |
|---|---|---|
| 1 | Parámetros Colombia | SMMLV, auxilio de transporte, UVT, IPC, tarifas de seguridad social y prestaciones. **Se actualizan cada año.** |
| 2 | Mercado y precios | Cuántas unidades se venden (embudo de mercado) y a qué precio y costo variable. |
| 3 | Inversión | Activos fijos, diferidos, imprevistos y capital de trabajo. |
| 4 | Nómina | Cargos, salarios y el costo real para el empleador. |
| 5 | Costos y gastos fijos | Arriendos, servicios, publicidad, etc. |
| 6 | Financiación y WACC | Crédito y costo de capital: CAPM en dólares + riesgo país, convertido a pesos. |
| 7 | Resultados | Estado de resultados, flujo de caja libre, flujo del accionista, VPN, TIR, B/C, PRI. |
| 8 | Punto de equilibrio | Contable (utilidad = 0) y financiero (VPN = 0). |
| 9 | Sensibilidad | Qué variable mueve más el VPN. |

### Convenciones
- Todo está en **pesos corrientes** (con inflación). Los precios, costos y gastos del año 1 crecen con el IPC de cada año.
- Los salarios pueden escribirse **en SMMLV** (se actualizan solos con el salario mínimo de cada año) o en pesos.
- El año 0 es el momento de la inversión. Los flujos se descuentan al **WACC**; el flujo del accionista, al **Ke**.
- Con **💾 Guardar y descargar** puede bajar el escenario (.json) para seguir después y el Excel con todos los resultados.
""")

# ====================================================================== 1. Parámetros
with tabs[1]:
    st.subheader("Parámetros que cambian cada año (normatividad colombiana)")
    st.markdown("Actualice esta tabla en diciembre/enero con el decreto del salario mínimo, la resolución de la "
                "DIAN para la UVT y las proyecciones de inflación. **Los años que no estén en la tabla se "
                "proyectan** con el último año conocido.")
    df_par = st.data_editor(pd.DataFrame(ini["parametros"]), num_rows="dynamic", width="stretch",
                            column_config={
                                "Año": st.column_config.NumberColumn(format="%d", step=1),
                                "SMMLV": st.column_config.NumberColumn("SMMLV ($/mes)", format="%,d", step=1000),
                                "Auxilio de transporte": st.column_config.NumberColumn("Auxilio de transporte ($/mes)", format="%,d"),
                                "UVT": st.column_config.NumberColumn("UVT ($)", format="%,d"),
                                "IPC Colombia (%)": st.column_config.NumberColumn(format="%.2f"),
                                "IPC EE. UU. (%)": st.column_config.NumberColumn(format="%.2f")})
    parametros = [r for r in a_registros(df_par, ["Año", "SMMLV", "Auxilio de transporte", "UVT",
                                                  "IPC Colombia (%)", "IPC EE. UU. (%)"]) if r["Año"]]
    c1, c2 = st.columns(2)
    crec_smmlv_extra = pct_in("Para años proyectados: el SMMLV crece IPC + (puntos %)", ini["crec_smmlv_extra"],
                              -10.0, 20.0, 0.5, "Históricamente el mínimo sube por encima del IPC.")
    aumento_salarial_extra = pct_in("Salarios en pesos: crecen IPC + (puntos %)", ini["aumento_salarial_extra"],
                                    -10.0, 20.0, 0.5)
    if not parametros:
        st.error("La tabla de parámetros está vacía. Agregue al menos un año.")
        st.stop()
    par_h = completar_parametros(parametros, int(anio_inicio), n, crec_smmlv_extra)
    st.markdown("**Valores que usará el modelo en el horizonte** (Origen: «Ingresado» = dato de la tabla de arriba; «Calculado» = proyectado por el modelo):")
    st.dataframe(pd.DataFrame(par_h).assign(Origen=lambda d: d["Proyectado"].map({True: "Calculado", False: "Ingresado"}))
                 .drop(columns="Proyectado")
                 .style.format({"SMMLV": num, "Auxilio de transporte": num, "UVT": num,
                                "IPC Colombia (%)": "{:.2f}", "IPC EE. UU. (%)": "{:.2f}"}),
                 hide_index=True, width="stretch")

    st.subheader("Tarifas de nómina a cargo del empleador")
    tr = ini["tarifas"]
    c1, c2, c3 = st.columns(3)
    with c1:
        st.markdown("**Seguridad social y parafiscales**")
        salud = pct_in("Salud (%)", tr["salud_empleador"], 0.0, 20.0, 0.5)
        pension = pct_in("Pensión (%)", tr["pension_empleador"], 0.0, 20.0, 0.5)
        caja = pct_in("Caja de compensación (%)", tr["caja_compensacion"], 0.0, 10.0, 0.5)
        icbf = pct_in("ICBF (%)", tr["icbf"], 0.0, 10.0, 0.5)
        sena = pct_in("SENA (%)", tr["sena"], 0.0, 10.0, 0.5)
        exo = st.checkbox("Exoneración art. 114-1 E.T. (sin salud, ICBF ni SENA para salarios < 10 SMMLV)",
                          bool(tr["exonerado_114_1"]),
                          help="Aplica a personas jurídicas y naturales empleadoras de dos o más trabajadores.")
    with c2:
        st.markdown("**Prestaciones sociales**")
        prima = pct_in("Prima de servicios (%)", tr["prima"], 0.0, 20.0, 0.01)
        ces = pct_in("Cesantías (%)", tr["cesantias"], 0.0, 20.0, 0.01)
        int_ces = pct_in("Intereses sobre cesantías (% anual)", tr["int_cesantias"], 0.0, 20.0, 1.0)
        vac = pct_in("Vacaciones (%)", tr["vacaciones"], 0.0, 20.0, 0.01)
        tope_aux = st.number_input("Auxilio de transporte hasta (n.º de SMMLV)", 0.0, 5.0,
                                   float(tr["tope_auxilio_smmlv"]), 0.5)
    with c3:
        st.markdown("**Riesgos laborales (ARL), Decreto 1772/1994**")
        arl = {}
        for nivel, v in TARIFAS_ARL.items():
            arl[nivel] = pct_in(f"ARL {nivel} (%)", tr.get("arl", {}).get(nivel, v), 0.0, 15.0, 0.001,
                                key=f"arl_{nivel}")
    tarifas = TarifasNomina(salud_empleador=salud, pension_empleador=pension, caja_compensacion=caja, icbf=icbf,
                            sena=sena, exonerado_114_1=exo, prima=prima, cesantias=ces, int_cesantias=int_ces,
                            vacaciones=vac, tope_auxilio_smmlv=tope_aux, arl=arl)
    with st.expander("Otros valores normativos de referencia para tener en cuenta"):
        st.markdown("""
- **Jornada máxima legal** (Ley 2101 de 2021): 42 horas semanales desde el 15 de julio de 2026. Úsela para calcular capacidad y horas extra.
- **Recargo dominical y festivo** (Ley 2466 de 2025): 90 % desde julio de 2026 y 100 % desde julio de 2027.
- **IVA** general 19 %. Los precios del modelo van **sin IVA** (el IVA no es ingreso del proyecto).
- **ICA**: tarifa por mil según municipio y actividad (pestaña 2).
- **GMF (4 × 1.000)** sobre retiros bancarios; inclúyalo como gasto fijo si es material.
- **Renta**: 35 % personas jurídicas (art. 240 E.T.). Algunas zonas o regímenes (ZESE, ZOMAC, régimen simple) tienen tarifas distintas.
- **UVT**: sirve para topes (p. ej., activos de menor cuantía < 50 UVT se pueden depreciar en el mismo año).
""")

# ====================================================================== 2. Mercado
with tabs[2]:
    st.subheader("Cuantificación del mercado (embudo)")
    st.markdown("Parta de la plaza que investigó y vaya filtrando hasta llegar a **cuántos clientes atenderá** y "
                "**cuántas unidades comprará cada uno al año**.")
    c1, c2 = st.columns([1, 1])
    with c1:
        poblacion = st.number_input("① Población de la plaza (personas, hogares o empresas)", 0.0,
                                    value=float(ini["poblacion"]), step=10_000.0, format="%.0f",
                                    help="Fuente sugerida: DANE (proyecciones de población), cámaras de comercio, gremios.")
        pct_segmento = pct_in("② % que cumple el perfil del cliente (edad, estrato, sector…)", ini["pct_segmento"], 0.0, 100.0, 1.0)
        pct_intencion = pct_in("③ % que compraría el producto (encuesta, sondeo)", ini["pct_intencion"], 0.0, 100.0, 1.0)
        participacion = pct_in("④ % de esos compradores que captará el proyecto (participación)", ini["participacion"],
                               0.0, 100.0, 0.5, "Sea conservador: un proyecto nuevo rara vez supera el 5 %–10 %.")
        frecuencia = st.number_input("⑤ Unidades que compra cada cliente al año", 0.0, value=float(ini["frecuencia"]), step=1.0)
        crec_unidades = pct_in("Crecimiento anual de las unidades (real, %)", ini["crec_unidades"], -50.0, 100.0, 1.0)
        capacidad = st.number_input("Capacidad máxima de producción (unidades/año, 0 = sin límite)", 0.0,
                                    value=float(ini["capacidad"]), step=1000.0, format="%.0f")
    with c2:
        segm = poblacion * pct_segmento
        compr = segm * pct_intencion
        cli = compr * participacion
        unid = cli * frecuencia
        df_emb = pd.DataFrame({"Etapa": ["① Población", "② Mercado potencial", "③ Mercado disponible",
                                         "④ Clientes del proyecto", "⑤ Unidades año 1"],
                               "Valor": [poblacion, segm, compr, cli, unid]})
        st.altair_chart(alt.Chart(df_emb).mark_bar(color=AZUL, cornerRadiusEnd=4).encode(
            y=alt.Y("Etapa:N", sort=None, title=None), x=alt.X("Valor:Q", title=None, scale=alt.Scale(type="symlog")),
            tooltip=["Etapa", alt.Tooltip("Valor:Q", format=",.0f")]).properties(height=230), width="stretch")
        st.metric("Unidades a vender en el año 1", num(unid))
        st.caption(f"= {num(poblacion)} × {pct(pct_segmento, 1)} × {pct(pct_intencion, 1)} × "
                   f"{pct(participacion, 1)} × {num(frecuencia, 1)}  → {num(cli)} clientes.")
        if capacidad and unid > capacidad:
            st.warning(f"La demanda supera la capacidad: se venderán {num(capacidad)} unidades.")

    st.subheader("Productos, precios y costos variables (año 1, sin IVA)")
    df_prod = st.data_editor(pd.DataFrame(ini["productos"]), num_rows="dynamic", width="stretch",
                             column_config={
                                 "Mezcla (%)": st.column_config.NumberColumn(help="% de las unidades que corresponde a cada producto", format="%.1f"),
                                 "Precio (sin IVA)": st.column_config.NumberColumn(format="%,d"),
                                 "Costo variable unitario": st.column_config.NumberColumn(
                                     help="Materia prima, empaque, insumos y mano de obra a destajo por unidad", format="%,d")})
    productos = [p for p in a_registros(df_prod, ["Mezcla (%)", "Precio (sin IVA)", "Costo variable unitario"])
                 if p.get("Producto")]
    tm = sum(p["Mezcla (%)"] for p in productos)
    if abs(tm - 100) > 0.01:
        st.warning(f"La mezcla suma {num(tm, 1)} %. El modelo la normaliza a 100 %.")
    c1, c2, c3 = st.columns(3)
    ajuste_real_precio = pct_in("Precio: crece IPC + (puntos %)", ini["ajuste_real_precio"], -20.0, 20.0, 0.5, key="arp")
    pct_gasto_var = pct_in("Gastos variables de venta (% de ventas): comisiones, pasarela, fletes",
                           ini["pct_gasto_var_ventas"], 0.0, 50.0, 0.5)
    ica = st.number_input("ICA (por mil sobre ventas)", 0.0, 20.0, float(ini["ica_por_mil"]), 0.1,
                          help="Ej.: Bogotá, actividades industriales 4,14 a 11,04 ‰. Consulte la tarifa de su municipio.")

# ====================================================================== 3. Inversión
with tabs[3]:
    st.subheader("Propiedad, planta y equipo")
    df_act = st.data_editor(pd.DataFrame(ini["activos"]), num_rows="dynamic", width="stretch",
                            column_config={
                                "Tipo": st.column_config.SelectboxColumn(options=list(TIPOS_ACTIVO), required=True),
                                "Valor": st.column_config.NumberColumn(format="%,d"),
                                "Vida útil (años)": st.column_config.NumberColumn(
                                    help="Referencia fiscal: construcciones 45, maquinaria 10, muebles 10, cómputo 5, vehículos 10. Terrenos: 0.")})
    activos = [a for a in a_registros(df_act, ["Valor", "Vida útil (años)"]) if a.get("Activo")]
    st.subheader("Diferidos e intangibles")
    df_dif = st.data_editor(pd.DataFrame(ini["diferidos"]), num_rows="dynamic", width="stretch",
                            column_config={"Valor": st.column_config.NumberColumn(format="%,d")})
    diferidos = [d for d in a_registros(df_dif, ["Valor", "Años de amortización"]) if d.get("Concepto")]
    c1, c2 = st.columns(2)
    with c1:
        imprevistos = pct_in("Imprevistos (% sobre activos y diferidos)", ini["imprevistos"], 0.0, 50.0, 1.0)
        st.markdown("**Valor terminal (al final del horizonte)**")
        vt_txt = st.radio("Método", ["Valor en libros de los activos", "Perpetuidad con crecimiento (g)",
                                     "Sin valor terminal"],
                          index={"libros": 0, "perpetuidad": 1, "ninguno": 2}[ini["metodo_vt"]])
        metodo_vt = {"Valor en libros de los activos": "libros", "Perpetuidad con crecimiento (g)": "perpetuidad",
                     "Sin valor terminal": "ninguno"}[vt_txt]
        g_perp = pct_in("g nominal a perpetuidad (%)", ini["g_perpetuidad"], -5.0, 20.0, 0.5)
    with c2:
        st.markdown("**Capital de trabajo (ciclo de efectivo)**")
        dias_cartera = st.number_input("Días de cartera (plazo que se da a los clientes)", 0.0, 360.0, float(ini["dias_cartera"]), 1.0)
        dias_inv = st.number_input("Días de inventario (materia prima + producto terminado)", 0.0, 360.0, float(ini["dias_inventario"]), 1.0)
        dias_prov = st.number_input("Días de proveedores (plazo que dan los proveedores)", 0.0, 360.0, float(ini["dias_proveedores"]), 1.0)
        meses_caja = st.number_input("Caja mínima (meses de costos y gastos fijos)", 0.0, 12.0, float(ini["meses_caja"]), 0.5)
        nota("KT = ventas × días cartera/360 + costo variable × (días inventario − días proveedores)/360 + caja mínima.")

# ====================================================================== 4. Nómina
with tabs[4]:
    st.subheader("Nómina")
    st.markdown("Escriba el salario **en SMMLV** (p. ej., 1 = un mínimo; se actualiza solo cada año) o **en pesos**. "
                "El área define dónde va el costo: *Operativa* → costo fijo de producción; *Administrativa* → gasto "
                "de administración; *Ventas* → gasto de ventas.")
    df_nom = st.data_editor(pd.DataFrame(ini["nomina"]), num_rows="dynamic", width="stretch",
                            column_config={
                                "Área": st.column_config.SelectboxColumn(options=["Operativa", "Administrativa", "Ventas"], required=True),
                                "Cantidad": st.column_config.NumberColumn(min_value=0, step=1),
                                "Salario": st.column_config.NumberColumn(help="En SMMLV (ej. 1,5) o en pesos, según la columna Unidad", format="%.2f"),
                                "Unidad": st.column_config.SelectboxColumn(options=["SMMLV", "Pesos"], required=True),
                                "Nivel de riesgo": st.column_config.SelectboxColumn(options=list(TARIFAS_ARL), required=True),
                                "Contrato": st.column_config.SelectboxColumn(options=["Laboral", "Prestación de servicios"], required=True)})
    nomina = [e for e in a_registros(df_nom, ["Cantidad", "Salario"]) if e.get("Cargo")]

# ====================================================================== 5. Fijos
with tabs[5]:
    st.subheader("Costos y gastos fijos (valor mensual del año 1)")
    st.markdown("No incluya aquí la nómina (pestaña 4) ni la depreciación (se calcula sola). Los valores crecen con el IPC.")
    df_fij = st.data_editor(pd.DataFrame(ini["fijos"]), num_rows="dynamic", width="stretch",
                            column_config={
                                "Clasificación": st.column_config.SelectboxColumn(
                                    options=["Costo fijo de producción", "Gasto de administración", "Gasto de ventas"], required=True),
                                "Valor mensual": st.column_config.NumberColumn(format="%,d")})
    fijos = [f for f in a_registros(df_fij, ["Valor mensual"]) if f.get("Concepto")]

# ====================================================================== 6. Financiación y WACC (entradas)
with tabs[6]:
    st.subheader("Entradas")
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**Crédito**")
        pct_deuda = pct_in("% de la inversión financiada con deuda", ini["pct_deuda"], 0.0, 95.0, 5.0)
        moneda = st.radio("Moneda del crédito", ["COP", "USD"], index=0 if ini["moneda_credito"] == "COP" else 1,
                          horizontal=True, help="Si el crédito es en dólares, la tasa se convierte a pesos con el diferencial de inflación.")
        tasa_credito = pct_in(f"Tasa del crédito (E.A., en {moneda})", ini["tasa_credito"], 0.0, 80.0, 0.5)
        plazo = st.number_input("Plazo (años, cuota fija anual)", 1, 30, int(ini["plazo_credito"]))
    with c2:
        st.markdown("**Costo del patrimonio (CAPM en dólares)**")
        rf = pct_in("Tasa libre de riesgo Rf (bonos del Tesoro EE. UU., %)", ini["rf"], 0.0, 20.0, 0.05)
        rm = pct_in("Rendimiento del mercado Rm (S&P 500, %)", ini["rm"], 0.0, 40.0, 0.05)
        beta_u = st.number_input("Beta desapalancado βU de la industria (Damodaran)", 0.0, 5.0, float(ini["beta_u"]), 0.01)
        embi = pct_in("Riesgo país (EMBI Colombia, %)", ini["embi"], 0.0, 20.0, 0.05)
        manual = st.checkbox("Usar una tasa de descuento manual en lugar del WACC", ini["tasa_manual"] is not None)
        tasa_manual = pct_in("Tasa de descuento manual (%)", ini["tasa_manual"] or 0.20, 0.0, 100.0, 0.5) if manual else None

# ====================================================================== cálculo
s = Supuestos(nombre=nombre, anio_inicio=int(anio_inicio), n=n, t=t, crec_smmlv_extra=crec_smmlv_extra,
              aumento_salarial_extra=aumento_salarial_extra, parametros=parametros, tarifas=tarifas,
              poblacion=poblacion, pct_segmento=pct_segmento, pct_intencion=pct_intencion,
              participacion=participacion, frecuencia=frecuencia, crec_unidades=crec_unidades, capacidad=capacidad,
              productos=productos, ajuste_real_precio=ajuste_real_precio, pct_gasto_var_ventas=pct_gasto_var,
              ica_por_mil=ica, activos=activos, diferidos=diferidos, imprevistos=imprevistos,
              dias_cartera=dias_cartera, dias_inventario=dias_inv, dias_proveedores=dias_prov, meses_caja=meses_caja,
              metodo_vt=metodo_vt, g_perpetuidad=g_perp, nomina=nomina, fijos=fijos, pct_deuda=pct_deuda,
              tasa_credito=tasa_credito, moneda_credito=moneda, plazo_credito=int(plazo), rf=rf, rm=rm,
              beta_u=beta_u, embi=embi, tasa_manual=tasa_manual)
if not productos:
    st.error("Agregue al menos un producto con mezcla mayor que 0 en la pestaña 2.")
    st.stop()
r = calcular(s)
cols = r["cols"]
cols_op = cols[1:]
ind = r["ind"]

# ---------- pestaña 3: resumen de inversión (después del cálculo)
with tabs[3]:
    st.subheader("Resumen de la inversión inicial (año 0)")
    tabla({"Activos fijos (con imprevistos)": [r["inv_activos"]], "Diferidos (con imprevistos)": [r["inv_dif"]],
           "Capital de trabajo inicial": [r["kt"][0]], "(=) Inversión total": [r["inversion_total"]]},
          ["Valor ($)"], negrilla=["(=) Inversión total"])

# ---------- pestaña 4: detalle de nómina
with tabs[4]:
    if r["detalle_nomina"]:
        st.markdown(f"**Costo mensual por trabajador en {r['anios'][0]}** (SMMLV {pesos(r['parametros'][0]['SMMLV'])}, "
                    f"auxilio {pesos(r['parametros'][0]['Auxilio de transporte'])})")
        dn = pd.DataFrame(r["detalle_nomina"]).set_index("Cargo")
        fmt = {c: num for c in dn.columns if c not in ("Área", "Factor prestacional")}
        fmt["Factor prestacional"] = lambda x: pct(x, 1)
        st.dataframe(dn.style.format(fmt), width="stretch")
        nota("Factor prestacional = cuánto cuesta el trabajador por encima de su salario. Con exoneración del "
             "art. 114-1 suele estar entre 50 % y 60 % para un salario mínimo (incluye el auxilio de transporte).")
    st.markdown("**Nómina anual por área (crece con el SMMLV o con el IPC)**")
    tabla({f"Nómina {k.lower()}": v for k, v in r["nom_area"].items()} |
          {"(=) Total nómina": [sum(x) for x in zip(*r["nom_area"].values())]}, cols_op, negrilla=["(=) Total nómina"])

# ---------- pestaña 6: WACC paso a paso
with tabs[6]:
    st.subheader("Costo de capital paso a paso")
    D, E = s.pct_deuda, 1 - s.pct_deuda
    st.markdown(f"""
Inflación promedio del horizonte: **Colombia {pct(r['ipc_col_lp'])}**, **EE. UU. {pct(r['ipc_us_lp'])}** (de la pestaña 1).

| Paso | Fórmula | Resultado |
|---|---|---|
| 1. Beta apalancado (Hamada) | βL = βU × [1 + (1 − t) × D/E] = {num(s.beta_u, 2)} × [1 + (1 − {pct(t, 0)}) × {pct(D, 0)}/{pct(E, 0)}] | **{num(r['beta_l'], 3)}** |
| 2. Ke en dólares (CAPM + riesgo país) | Rf + βL × (Rm − Rf) + EMBI = {pct(s.rf)} + {num(r['beta_l'], 3)} × {pct(s.rm - s.rf)} + {pct(s.embi)} | **{pct(r['ke_usd'])}** |
| 3. Ke en pesos (paridad de inflación) | (1 + Ke USD) × (1 + π Col) / (1 + π EE. UU.) − 1 | **{pct(r['ke_cop'])}** |
| 4. Kd en pesos | {"(1 + Kd USD) × (1 + π Col) / (1 + π EE. UU.) − 1" if s.moneda_credito == "USD" else "tasa del crédito en pesos"} | **{pct(r['kd_cop'])}** |
| 5. Kd después de impuestos | Kd × (1 − t) | **{pct(r['kd_cop'] * (1 - t))}** |
| 6. WACC | Kd × (1 − t) × D/V + Ke × E/V = {pct(r['kd_cop'] * (1 - t))} × {pct(D, 0)} + {pct(r['ke_cop'])} × {pct(E, 0)} | **{pct(r['wacc'])}** |
""")
    if s.tasa_manual:
        st.info(f"Se está usando la tasa manual de {pct(s.tasa_manual)} para descontar el flujo de caja libre.")
    nota(f"Ke sin deuda (βU): {pct(r['ku_usd'])} en USD y {pct(r['ku_cop'])} en COP. "
         "Fuentes: Rf y Rm (Damodaran, U.S. Treasury), βU por industria (Damodaran, Emerging Markets), EMBI (JP Morgan / BanRep).")
    st.subheader("Tabla de amortización del crédito")
    tabla({"Saldo inicial": [r["deuda0"]] + [None] * n,
           "Intereses": [None] + r["intereses"], "Abono a capital": [None] + r["abonos"],
           "Cuota": [None] + [a + b for a, b in zip(r["intereses"], r["abonos"])],
           "Saldo final": [r["deuda0"]] + r["saldos"]}, cols)

# ====================================================================== 7. Resultados
with tabs[7]:
    k = st.columns(5)
    k[0].metric("VPN (al " + ("WACC" if not s.tasa_manual else "tasa manual") + ")", pesos(ind["VPN"]))
    k[1].metric("TIR del proyecto", pct(ind["TIR"]), f"tasa: {pct(r['tasa'])}", delta_color="off")
    k[2].metric("Relación beneficio/costo", num(ind["B/C"], 2) if ind["B/C"] else "—")
    k[3].metric("Recuperación descontada", (num(ind["PRI"], 1) + " años") if ind["PRI"] is not None else "No se recupera")
    k[4].metric("TIRM", pct(ind["TIRM"]))
    if ind["VPN"] > 0:
        st.success(f"**El proyecto es viable financieramente**: genera {pesos(ind['VPN'])} por encima de lo que exigen "
                   f"los inversionistas y los bancos (VPN > 0; TIR {pct(ind['TIR'])} > {pct(r['tasa'])}).")
    else:
        st.error(f"**El proyecto no es viable con estos supuestos**: destruye {pesos(-ind['VPN'])} de valor "
                 f"(VPN < 0). Revise la pestaña 8 para ver qué tendría que cambiar.")

    st.subheader("Estado de resultados proyectado")
    er = {"Unidades vendidas": r["unidades"], "Ventas": r["ventas"], "(−) Costo variable de producción": r["cv_prod"],
          "(−) Costos fijos de producción (incl. nómina operativa)": r["cf_prod"],
          "(=) Utilidad bruta": r["util_bruta"], "(−) Gastos de administración": r["ga"],
          "(−) Gastos de ventas": r["gv"], "(−) Gastos variables (comisiones + ICA)": r["gasto_var"],
          "(−) Depreciación": r["dep"], "(−) Amortización de diferidos": r["amort"],
          "(=) Utilidad operacional (EBIT)": r["ebit"], "(−) Gastos financieros": r["intereses"],
          "(=) Utilidad antes de impuestos": r["uai"], "(−) Impuesto de renta": r["imp"],
          "(=) Utilidad neta": r["neta"]}
    tabla(er, cols_op, negrilla=[x for x in er if x.startswith("(=)")])
    nota("Si la utilidad antes de impuestos es negativa, el impuesto es 0 (el modelo no compensa pérdidas fiscales).")

    st.subheader("Flujo de caja libre (FCL) del proyecto")
    z = [0.0]
    fcl_t = {"(+) Utilidad operacional (EBIT)": z + r["ebit"], "(−) Impuestos operacionales": z + r["imp_operativo"],
             "(=) Utilidad operacional después de impuestos": z + r["nopat"], "(+) Depreciación y amortización":
             z + [a + b for a, b in zip(r["dep"], r["amort"])],
             "(−) Inversión en activos fijos y diferidos": [r["inv_activos"] + r["inv_dif"]] + [0.0] * n,
             "(−) Inversión / (+) recuperación de capital de trabajo": [x for x in r["inv_kt"]],
             "(+) Valor terminal": [0.0] * n + [r["vt"]], "(=) Flujo de caja libre": r["fcl"]}
    tabla(fcl_t, cols, negrilla=["(=) Flujo de caja libre", "(=) Utilidad operacional después de impuestos"])
    st.subheader("Flujo de caja del accionista (FCA)")
    fca_t = {"Flujo de caja libre": r["fcl"], "(+) Préstamo recibido": [r["deuda0"]] + [0.0] * n,
             "(−) Intereses": z + r["intereses"], "(−) Abonos a capital": z + r["abonos"],
             "(+) Escudo fiscal de los intereses": z + r["escudo"], "(=) Flujo del accionista": r["fca"]}
    tabla(fca_t, cols, negrilla=["(=) Flujo del accionista"])
    st.markdown(f"VPN del accionista (al Ke {pct(r['ke_cop'])}): **{pesos(ind['VPN accionista'])}** · "
                f"TIR del accionista: **{pct(ind['TIR accionista'])}**")

    df_g = pd.DataFrame({"Año": cols, "FCL": r["fcl"], "FCA": r["fca"]}).melt("Año", var_name="Flujo", value_name="Valor")
    st.altair_chart(alt.Chart(df_g).mark_bar(cornerRadiusEnd=3).encode(
        x=alt.X("Año:N", sort=cols, title=None, axis=alt.Axis(labelAngle=0)), xOffset="Flujo:N",
        y=alt.Y("Valor:Q", title="Pesos"), color=alt.Color("Flujo:N", scale=alt.Scale(range=[AZUL, NARANJA]),
                                                           legend=alt.Legend(orient="top", title=None)),
        tooltip=["Año", "Flujo", alt.Tooltip("Valor:Q", format=",.0f")]).properties(height=300), width="stretch")

# ====================================================================== 8. Punto de equilibrio
with tabs[8]:
    st.subheader("A. Punto de equilibrio contable (utilidad operacional = 0)")
    st.markdown("Cuántas unidades hay que vender **cada año** para cubrir todos los costos y gastos, incluida la "
                "depreciación. Con varios productos se usa el **margen de contribución ponderado** por la mezcla.")
    st.latex(r"Q_{PE} = \frac{\text{Costos y gastos fijos} + \text{Depreciación y amortización}}"
             r"{\text{Precio ponderado} \times (1 - \%\,\text{gastos variables}) - \text{CVu ponderado}}")
    pe = pd.DataFrame(r["pe"]).set_index("Año").T
    fmt_rows = {"Razón de contribución": lambda x: pct(x, 1), "Margen de seguridad": lambda x: pct(x, 1)}
    st.dataframe(pe.style.format(lambda x: num(x)).format(lambda x: pct(x, 1), subset=pd.IndexSlice[list(fmt_rows), :]),
                 width="stretch")
    nota("PE de efectivo: sin depreciación ni amortización (lo que hay que vender para no quedarse sin caja). "
         "Margen de seguridad = (unidades proyectadas − PE) / unidades proyectadas.")

    p1 = r["pe"][0]
    if p1["PE contable (unidades)"]:
        st.markdown(f"**Punto de equilibrio por producto en {r['anios'][0]}**")
        st.dataframe(pd.DataFrame({"Producto": r["productos"], "Mezcla": [pct(m, 1) for m in r["mezcla"]],
                                   "Unidades de equilibrio": [num(p1["PE contable (unidades)"] * m) for m in r["mezcla"]],
                                   "Unidades proyectadas": [num(u) for u in r["unidades_prod"][0]]}),
                     hide_index=True, width="stretch")
        qmax = max(p1["PE contable (unidades)"], r["unidades"][0]) * 1.6
        pts = [qmax * i / 40 for i in range(41)]
        cf1 = p1["Costos y gastos fijos (con depreciación)"]
        cvt = p1["Costo variable unitario ponderado"] + p1["Gasto variable por unidad (comisiones + ICA)"]
        df_pe = pd.DataFrame({"Unidades": pts * 3,
                              "Serie": ["Ingresos"] * 41 + ["Costo total"] * 41 + ["Costos fijos"] * 41,
                              "Pesos": [q * p1["Precio promedio ponderado"] for q in pts] + [cf1 + q * cvt for q in pts] + [cf1] * 41})
        lineas = alt.Chart(df_pe).mark_line(strokeWidth=2.5).encode(
            x=alt.X("Unidades:Q", title="Unidades al año"), y=alt.Y("Pesos:Q", title="Pesos"),
            color=alt.Color("Serie:N", scale=alt.Scale(domain=["Ingresos", "Costo total", "Costos fijos"],
                                                       range=[VERDE, ROJO, GRIS]), legend=alt.Legend(orient="top", title=None)),
            tooltip=[alt.Tooltip("Unidades:Q", format=",.0f"), "Serie", alt.Tooltip("Pesos:Q", format=",.0f")])
        regla = alt.Chart(pd.DataFrame({"x": [p1["PE contable (unidades)"]], "t": ["PE contable"]})).mark_rule(
            strokeDash=[5, 4], color="black").encode(x="x:Q")
        proy = alt.Chart(pd.DataFrame({"x": [r["unidades"][0]]})).mark_rule(color=AZUL).encode(x="x:Q")
        st.altair_chart((lineas + regla + proy).properties(height=320, title=f"Costo-volumen-utilidad {r['anios'][0]} "
                                                           "(línea punteada: PE; azul: unidades proyectadas)"),
                        width="stretch")

    st.divider()
    st.subheader("B. Punto de equilibrio financiero (VPN = 0)")
    st.markdown("El punto de equilibrio contable solo mira **un año** y no tiene en cuenta la inversión ni el costo "
                "del dinero. El punto de equilibrio financiero responde: **¿cuánto puede cambiar cada variable, "
                "dejando las demás iguales, antes de que el VPN sea cero?** Es decir, el nivel mínimo para recuperar "
                "la inversión y pagar el WACC.")
    with st.spinner("Buscando los valores que hacen VPN = 0…"):
        eq = equilibrio_vpn(s)
    pr1 = p1["Precio promedio ponderado"]
    cv1 = p1["Costo variable unitario ponderado"]
    fij1 = r["cf_prod"][0] + r["ga"][0] + r["gv"][0]
    filas = []

    def fila(var, base_v, f, fmt=num, sentido=""):
        if f is None:
            filas.append({"Variable": var, "Caso base": fmt(base_v), "Valor con VPN = 0": "No se alcanza en el rango",
                          "Cambio admisible": "—", "Lectura": ""})
            return
        filas.append({"Variable": var, "Caso base": fmt(base_v), "Valor con VPN = 0": fmt(base_v * f),
                      "Cambio admisible": pct(f - 1, 1), "Lectura": sentido})
    fila(f"Unidades año 1 (y siguientes, mismo crecimiento)", r["unidades"][0], eq["f_unidades"],
         sentido="mínimo a vender")
    fila("Precio promedio ponderado año 1", pr1, eq["f_precio"], pesos, "precio mínimo")
    fila("Costo variable unitario ponderado año 1", cv1, eq["f_cv"], pesos, "costo máximo")
    fila("Costos y gastos fijos año 1 (incluye nómina)", fij1, eq["f_fijos"], pesos, "máximo soportable")
    fila("Inversión en activos y diferidos", r["inv_activos"] + r["inv_dif"], eq["f_inversion"], pesos, "máxima")
    filas.append({"Variable": "Tasa de descuento", "Caso base": pct(r["tasa"]),
                  "Valor con VPN = 0": pct(eq["tasa"]) if eq["tasa"] is not None else "—",
                  "Cambio admisible": pct(eq["tasa"] - r["tasa"]) + " (puntos)" if eq["tasa"] is not None else "—",
                  "Lectura": "es la TIR"})
    st.dataframe(pd.DataFrame(filas), hide_index=True, width="stretch")

    if eq["f_unidades"] is not None and p1["PE contable (unidades)"]:
        q_vpn = r["unidades"][0] * eq["f_unidades"]
        c1, c2, c3 = st.columns(3)
        c1.metric(f"PE contable {r['anios'][0]} (unidades)", num(p1["PE contable (unidades)"]))
        c2.metric("PE financiero VPN = 0 (unidades año 1)", num(q_vpn))
        c3.metric("Unidades proyectadas año 1", num(r["unidades"][0]),
                  f"{pct(r['unidades'][0] / q_vpn - 1, 1)} frente a VPN = 0")
        # curva VPN vs unidades
        fs = [eq["f_unidades"] * x for x in [0.6 + 0.05 * i for i in range(17)]]
        fs = sorted(set(fs + [1.0]))
        curva = pd.DataFrame({"Unidades año 1": [r["unidades"][0] * f for f in fs],
                              "VPN": [calcular(s, f_unidades=f, tasa_forzada=r["tasa"], detalle=False)["VPN"] for f in fs]})
        g = alt.Chart(curva).mark_line(point=True, color=AZUL).encode(
            x=alt.X("Unidades año 1:Q", title="Unidades vendidas en el año 1"), y=alt.Y("VPN:Q", title="VPN (pesos)"),
            tooltip=[alt.Tooltip("Unidades año 1:Q", format=",.0f"), alt.Tooltip("VPN:Q", format=",.0f")])
        cero = alt.Chart(pd.DataFrame({"y": [0]})).mark_rule(color="black").encode(y="y:Q")
        v1 = alt.Chart(pd.DataFrame({"x": [p1["PE contable (unidades)"]]})).mark_rule(strokeDash=[5, 4], color=GRIS).encode(x="x:Q")
        v2 = alt.Chart(pd.DataFrame({"x": [q_vpn]})).mark_rule(strokeDash=[5, 4], color=NARANJA).encode(x="x:Q")
        st.altair_chart((g + cero + v1 + v2).properties(height=320, title="VPN según las unidades vendidas "
                        "(gris: PE contable año 1 · naranja: VPN = 0)"), width="stretch")
        nota("Normalmente el PE financiero es mayor que el contable: además de cubrir costos hay que devolver la "
             "inversión y remunerar a bancos y socios. Si el proyecto crece, el PE contable de un año puede estar "
             "por encima del financiero porque los años siguientes compensan.")

# ====================================================================== 9. Sensibilidad
with tabs[9]:
    st.subheader("¿Qué variable mueve más el VPN?")
    delta = st.slider("Variación de cada variable (±%)", 5, 30, 10, 5) / 100
    vpn_base, tor = tornado(s, delta)
    df_t = pd.DataFrame(tor)
    df_t["Rango"] = (df_t["+"] - df_t["−"]).abs()
    df_t = df_t.sort_values("Rango", ascending=False)
    largo = df_t.melt(id_vars=["Variable", "Rango"], value_vars=["−", "+"], var_name="Cambio", value_name="VPN")
    largo["Cambio"] = largo["Cambio"].map({"−": f"−{int(delta * 100)} %", "+": f"+{int(delta * 100)} %"})
    orden = list(df_t["Variable"])
    barras = alt.Chart(largo).mark_bar().encode(
        y=alt.Y("Variable:N", sort=orden, title=None), x=alt.X("VPN:Q", title="VPN (pesos)"),
        x2=alt.X2(datum=vpn_base), color=alt.Color("Cambio:N", scale=alt.Scale(range=[NARANJA, AZUL]),
                                                   legend=alt.Legend(orient="top", title=None)),
        tooltip=["Variable", "Cambio", alt.Tooltip("VPN:Q", format=",.0f")])
    linea = alt.Chart(pd.DataFrame({"x": [vpn_base]})).mark_rule(color="black").encode(x="x:Q")
    st.altair_chart((barras + linea).properties(height=300), width="stretch")
    st.dataframe(df_t.set_index("Variable")[["−", "+"]].rename(
        columns={"−": f"VPN con −{int(delta * 100)} %", "+": f"VPN con +{int(delta * 100)} %"}).style.format(num),
        width="stretch")
    nota("Se cambia una variable a la vez y se mantiene la misma tasa de descuento (salvo en la fila de la tasa).")

# ====================================================================== 10. Guardar y descargar
with tabs[10]:
    st.subheader("Guardar el escenario")
    st.markdown("Descargue el escenario para seguir trabajando después o para entregarlo. Para recuperarlo, "
                "cárguelo en la barra lateral.")
    st.download_button("⬇️ Descargar escenario (.json)", json.dumps(asdict(s), ensure_ascii=False, indent=1),
                       file_name=f"escenario_{nombre[:30].replace(' ', '_')}.json", mime="application/json")
    st.subheader("Descargar resultados en Excel")
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        pd.DataFrame([{"Indicador": "VPN", "Valor": ind["VPN"]}, {"Indicador": "TIR", "Valor": ind["TIR"]},
                      {"Indicador": "Tasa de descuento", "Valor": r["tasa"]}, {"Indicador": "WACC", "Valor": r["wacc"]},
                      {"Indicador": "Ke COP", "Valor": r["ke_cop"]}, {"Indicador": "Kd COP", "Valor": r["kd_cop"]},
                      {"Indicador": "B/C", "Valor": ind["B/C"]}, {"Indicador": "PRI descontado (años)", "Valor": ind["PRI"]},
                      {"Indicador": "VPN accionista", "Valor": ind["VPN accionista"]},
                      {"Indicador": "TIR accionista", "Valor": ind["TIR accionista"]},
                      {"Indicador": "Inversión total", "Valor": r["inversion_total"]}]).to_excel(xw, sheet_name="Indicadores", index=False)
        pd.DataFrame(r["parametros"]).to_excel(xw, sheet_name="Parametros", index=False)
        pd.DataFrame(er, index=cols_op).T.to_excel(xw, sheet_name="Estado de resultados")
        pd.DataFrame(fcl_t, index=cols).T.to_excel(xw, sheet_name="Flujo de caja libre")
        pd.DataFrame(fca_t, index=cols).T.to_excel(xw, sheet_name="Flujo accionista")
        pd.DataFrame(r["pe"]).to_excel(xw, sheet_name="Punto de equilibrio", index=False)
        pd.DataFrame(filas).to_excel(xw, sheet_name="Equilibrio VPN=0", index=False)
        if r["detalle_nomina"]:
            pd.DataFrame(r["detalle_nomina"]).to_excel(xw, sheet_name="Nomina", index=False)
    st.download_button("⬇️ Descargar resultados (.xlsx)", buf.getvalue(),
                       file_name=f"viabilidad_{nombre[:30].replace(' ', '_')}.xlsx",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
