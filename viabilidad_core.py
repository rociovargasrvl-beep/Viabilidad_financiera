"""
Cálculos del modelo de viabilidad financiera (curso Evaluación Financiera de Proyectos).

Todo en pesos colombianos (COP) corrientes, periodos anuales.
Las tasas se manejan en decimales (0,35 = 35 %).

Bloques:
  1. Parámetros normativos por año (SMMLV, auxilio de transporte, UVT, IPC) y tarifas de nómina.
  2. Mercado: embudo sencillo  población → segmento → intención de compra → participación → frecuencia.
  3. Nómina con prestaciones, seguridad social y parafiscales (normatividad colombiana).
  4. Inversión, depreciación, capital de trabajo.
  5. Deuda (cuota fija) y WACC: CAPM + EMBI en dólares y paso a pesos por paridad de inflación.
  6. Estado de resultados, flujo de caja libre (FCL), flujo del accionista (FCA), VPN, TIR, TIRM, B/C, PRI.
  7. Punto de equilibrio contable (multiproducto) y punto de equilibrio financiero (VPN = 0).
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field

# ============================================================ Normatividad (valores por defecto)
# Actualice cada año. Fuentes en LEEME.md.
PARAMETROS_ANIO = [
    # año, SMMLV, auxilio de transporte, UVT, IPC Colombia esperado, IPC EE. UU. esperado
    {"Año": 2025, "SMMLV": 1_423_500, "Auxilio de transporte": 200_000, "UVT": 49_799,
     "IPC Colombia (%)": 5.10, "IPC EE. UU. (%)": 2.70},
    {"Año": 2026, "SMMLV": 1_750_905, "Auxilio de transporte": 249_095, "UVT": 52_374,
     "IPC Colombia (%)": 6.62, "IPC EE. UU. (%)": 2.70},
    {"Año": 2027, "SMMLV": 1_927_746, "Auxilio de transporte": 294_254, "UVT": 55_673,
     "IPC Colombia (%)": 5.00, "IPC EE. UU. (%)": 2.50},
]

TARIFAS_ARL = {"Riesgo I": 0.00522, "Riesgo II": 0.01044, "Riesgo III": 0.02436,
               "Riesgo IV": 0.04350, "Riesgo V": 0.06960}

TIPOS_ACTIVO = {  # vida útil fiscal de referencia (art. 137 E.T., Decreto 1625/2016)
    "Terrenos (no se deprecia)": 0,
    "Construcciones y edificaciones": 45,
    "Maquinaria y equipo": 10,
    "Muebles y enseres": 10,
    "Equipo de cómputo y comunicación": 5,
    "Vehículos": 10,
    "Otros activos": 10,
}


@dataclass
class TarifasNomina:
    salud_empleador: float = 0.085
    pension_empleador: float = 0.12
    caja_compensacion: float = 0.04
    icbf: float = 0.03
    sena: float = 0.02
    exonerado_114_1: bool = True      # art. 114-1 E.T.: sin salud, ICBF, SENA si salario < 10 SMMLV
    prima: float = 0.0833
    cesantias: float = 0.0833
    int_cesantias: float = 0.12       # anual, sobre las cesantías
    vacaciones: float = 0.0417
    tope_auxilio_smmlv: float = 2.0   # auxilio de transporte hasta 2 SMMLV
    tope_exoneracion_smmlv: float = 10.0
    arl: dict = field(default_factory=lambda: dict(TARIFAS_ARL))


def completar_parametros(tabla, anio_inicio, n, crec_smmlv_extra=0.01):
    """Devuelve una lista de diccionarios para los años anio_inicio .. anio_inicio + n - 1.

    Si un año no está en la tabla, se proyecta desde el último conocido:
    SMMLV y auxilio crecen IPC + crec_smmlv_extra; la UVT crece con el IPC.
    """
    por_anio = {int(f["Año"]): dict(f) for f in tabla}
    conocidos = sorted(por_anio)
    salida = []
    for a in range(anio_inicio, anio_inicio + n):
        if a in por_anio:
            fila = dict(por_anio[a]); fila["Proyectado"] = False
        else:
            base_a = max([x for x in conocidos if x < a] or [conocidos[0]])
            base = salida[-1] if salida and salida[-1]["Año"] == a - 1 else por_anio[base_a]
            ipc = base["IPC Colombia (%)"] / 100
            fila = {"Año": a,
                    "SMMLV": round(base["SMMLV"] * (1 + ipc + crec_smmlv_extra)),
                    "Auxilio de transporte": round(base["Auxilio de transporte"] * (1 + ipc + crec_smmlv_extra)),
                    "UVT": round(base["UVT"] * (1 + ipc)),
                    "IPC Colombia (%)": base["IPC Colombia (%)"],
                    "IPC EE. UU. (%)": base["IPC EE. UU. (%)"],
                    "Proyectado": True}
        salida.append(fila)
    return salida


# ============================================================ Utilidades financieras
def vpn(tasa, flujos):
    """VPN con el flujo del año 0 sin descontar (= F0 + VNA(tasa; F1:Fn) de Excel)."""
    return sum(f / (1 + tasa) ** i for i, f in enumerate(flujos))


def tir(flujos, lo=-0.99, hi=10.0, tol=1e-9):
    f_lo, f_hi = vpn(lo, flujos), vpn(hi, flujos)
    if f_lo * f_hi > 0:
        return None
    for _ in range(300):
        mid = (lo + hi) / 2
        f_mid = vpn(mid, flujos)
        if abs(f_mid) < tol:
            return mid
        if f_lo * f_mid < 0:
            hi = mid
        else:
            lo, f_lo = mid, f_mid
    return (lo + hi) / 2


def tirm(flujos, tasa_fin, tasa_reinv):
    n = len(flujos) - 1
    vp_neg = sum(f / (1 + tasa_fin) ** i for i, f in enumerate(flujos) if f < 0)
    vf_pos = sum(f * (1 + tasa_reinv) ** (n - i) for i, f in enumerate(flujos) if f > 0)
    if vp_neg >= 0 or vf_pos <= 0:
        return None
    return (vf_pos / -vp_neg) ** (1 / n) - 1


def relacion_bc(tasa, flujos):
    vp_pos = sum(f / (1 + tasa) ** i for i, f in enumerate(flujos) if f > 0)
    vp_neg = -sum(f / (1 + tasa) ** i for i, f in enumerate(flujos) if f < 0)
    return vp_pos / vp_neg if vp_neg > 0 else None


def pri_descontado(tasa, flujos):
    """Periodo de recuperación descontado (años, con fracción). None si no se recupera."""
    acum = 0.0
    for i, f in enumerate(flujos):
        vp = f / (1 + tasa) ** i
        if i > 0 and acum < 0 <= acum + vp:
            return i - 1 + (-acum / vp if vp else 0)
        acum += vp
    return None


def convertir_tasa_a_pesos(tasa_usd, inflacion_col, inflacion_eeuu):
    """Paridad de inflación: (1 + tasa USD) × (1 + π Col) / (1 + π EE. UU.) − 1."""
    return (1 + tasa_usd) * (1 + inflacion_col) / (1 + inflacion_eeuu) - 1


def cuota_fija(monto, tasa, n):
    if n <= 0:
        return 0.0
    if tasa == 0:
        return monto / n
    return monto * tasa / (1 - (1 + tasa) ** -n)


def biseccion(f, lo, hi, tol=1e-7, it=200):
    """Raíz de f en [lo, hi]. None si no hay cambio de signo."""
    f_lo, f_hi = f(lo), f(hi)
    if f_lo == 0:
        return lo
    if f_lo * f_hi > 0:
        return None
    for _ in range(it):
        mid = (lo + hi) / 2
        f_mid = f(mid)
        if abs(hi - lo) < tol:
            break
        if f_lo * f_mid <= 0:
            hi = mid
        else:
            lo, f_lo = mid, f_mid
    return (lo + hi) / 2


# ============================================================ Nómina
def costo_empleado(salario, nivel_riesgo, contrato, smmlv, aux_transp, tar: TarifasNomina):
    """Costo mensual de un trabajador para el empleador. Devuelve un diccionario por concepto."""
    if contrato == "Prestación de servicios":
        return {"Salario": salario, "Auxilio de transporte": 0, "Salud": 0, "Pensión": 0, "ARL": 0,
                "Caja de compensación": 0, "ICBF": 0, "SENA": 0, "Prima": 0, "Cesantías": 0,
                "Intereses cesantías": 0, "Vacaciones": 0, "Total mes": salario}
    aux = aux_transp if 0 < salario <= tar.tope_auxilio_smmlv * smmlv else 0
    exo = tar.exonerado_114_1 and salario < tar.tope_exoneracion_smmlv * smmlv
    c = {"Salario": salario, "Auxilio de transporte": aux}
    c["Salud"] = 0 if exo else salario * tar.salud_empleador
    c["Pensión"] = salario * tar.pension_empleador
    c["ARL"] = salario * tar.arl.get(nivel_riesgo, 0)
    c["Caja de compensación"] = salario * tar.caja_compensacion
    c["ICBF"] = 0 if exo else salario * tar.icbf
    c["SENA"] = 0 if exo else salario * tar.sena
    c["Prima"] = (salario + aux) * tar.prima
    c["Cesantías"] = (salario + aux) * tar.cesantias
    c["Intereses cesantías"] = c["Cesantías"] * tar.int_cesantias
    c["Vacaciones"] = salario * tar.vacaciones
    c["Total mes"] = sum(v for k, v in c.items())
    return c


# ============================================================ Supuestos del modelo
@dataclass
class Supuestos:
    nombre: str = "Café de origen"
    anio_inicio: int = 2027
    n: int = 5
    t: float = 0.35                      # impuesto de renta personas jurídicas (art. 240 E.T.)
    crec_smmlv_extra: float = 0.01       # puntos por encima del IPC para proyectar SMMLV
    aumento_salarial_extra: float = 0.0  # puntos por encima del IPC para salarios en pesos
    parametros: list = field(default_factory=lambda: copy.deepcopy(PARAMETROS_ANIO))
    tarifas: TarifasNomina = field(default_factory=TarifasNomina)

    # Mercado (embudo)
    poblacion: float = 1_200_000         # personas u hogares de la plaza
    pct_segmento: float = 0.35           # cumplen el perfil del cliente
    pct_intencion: float = 0.30          # dicen que comprarían (encuesta)
    participacion: float = 0.05          # participación que espera captar el proyecto
    frecuencia: float = 6.0              # unidades por cliente al año
    crec_unidades: float = 0.08          # crecimiento real anual de las unidades
    capacidad: float = 0.0               # capacidad máxima anual (0 = sin límite)

    # Productos: nombre, % de la mezcla, precio año 1, costo variable unitario año 1
    productos: list = field(default_factory=lambda: [
        {"Producto": "Café 250 g", "Mezcla (%)": 60.0, "Precio (sin IVA)": 24_000, "Costo variable unitario": 11_500},
        {"Producto": "Café 500 g", "Mezcla (%)": 30.0, "Precio (sin IVA)": 42_000, "Costo variable unitario": 21_000},
        {"Producto": "Kit regalo", "Mezcla (%)": 10.0, "Precio (sin IVA)": 75_000, "Costo variable unitario": 38_000},
    ])
    ajuste_real_precio: float = 0.0      # puntos por encima del IPC para el precio
    pct_gasto_var_ventas: float = 0.05   # comisiones, pasarela de pago, fletes (% de ventas)
    ica_por_mil: float = 6.9             # ICA (por mil sobre ventas), según municipio y actividad

    # Inversión
    activos: list = field(default_factory=lambda: [
        {"Activo": "Tostadora 15 kg", "Tipo": "Maquinaria y equipo", "Valor": 95_000_000, "Vida útil (años)": 10},
        {"Activo": "Molino y empacadora", "Tipo": "Maquinaria y equipo", "Valor": 38_000_000, "Vida útil (años)": 10},
        {"Activo": "Adecuación del local", "Tipo": "Construcciones y edificaciones", "Valor": 25_000_000, "Vida útil (años)": 45},
        {"Activo": "Muebles", "Tipo": "Muebles y enseres", "Valor": 9_000_000, "Vida útil (años)": 10},
        {"Activo": "Computadores y POS", "Tipo": "Equipo de cómputo y comunicación", "Valor": 8_000_000, "Vida útil (años)": 5},
    ])
    diferidos: list = field(default_factory=lambda: [
        {"Concepto": "Registro de marca y legalización", "Valor": 4_000_000, "Años de amortización": 5},
        {"Concepto": "Página web y lanzamiento", "Valor": 10_000_000, "Años de amortización": 5},
    ])
    imprevistos: float = 0.05
    dias_cartera: float = 15
    dias_inventario: float = 30
    dias_proveedores: float = 20
    meses_caja: float = 1.0              # caja mínima: meses de costos y gastos fijos en efectivo
    metodo_vt: str = "libros"            # "libros" | "perpetuidad" | "ninguno"
    g_perpetuidad: float = 0.03

    # Nómina: cargo, área, cantidad, salario, unidad del salario, nivel de riesgo, contrato
    nomina: list = field(default_factory=lambda: [
        {"Cargo": "Operario de tostión", "Área": "Operativa", "Cantidad": 2, "Salario": 1.0, "Unidad": "SMMLV",
         "Nivel de riesgo": "Riesgo III", "Contrato": "Laboral"},
        {"Cargo": "Jefe de producción", "Área": "Operativa", "Cantidad": 1, "Salario": 2.0, "Unidad": "SMMLV",
         "Nivel de riesgo": "Riesgo II", "Contrato": "Laboral"},
        {"Cargo": "Gerente", "Área": "Administrativa", "Cantidad": 1, "Salario": 5_500_000, "Unidad": "Pesos",
         "Nivel de riesgo": "Riesgo I", "Contrato": "Laboral"},
        {"Cargo": "Auxiliar contable", "Área": "Administrativa", "Cantidad": 1, "Salario": 1.3, "Unidad": "SMMLV",
         "Nivel de riesgo": "Riesgo I", "Contrato": "Laboral"},
        {"Cargo": "Vendedor", "Área": "Ventas", "Cantidad": 2, "Salario": 1.2, "Unidad": "SMMLV",
         "Nivel de riesgo": "Riesgo I", "Contrato": "Laboral"},
        {"Cargo": "Contador (externo)", "Área": "Administrativa", "Cantidad": 1, "Salario": 1_200_000, "Unidad": "Pesos",
         "Nivel de riesgo": "Riesgo I", "Contrato": "Prestación de servicios"},
    ])

    # Costos y gastos fijos (valor mensual del año 1; crecen con el IPC)
    fijos: list = field(default_factory=lambda: [
        {"Concepto": "Arriendo planta", "Clasificación": "Costo fijo de producción", "Valor mensual": 4_500_000},
        {"Concepto": "Servicios públicos planta", "Clasificación": "Costo fijo de producción", "Valor mensual": 1_300_000},
        {"Concepto": "Mantenimiento", "Clasificación": "Costo fijo de producción", "Valor mensual": 500_000},
        {"Concepto": "Arriendo oficina", "Clasificación": "Gasto de administración", "Valor mensual": 1_500_000},
        {"Concepto": "Internet, software y papelería", "Clasificación": "Gasto de administración", "Valor mensual": 600_000},
        {"Concepto": "Seguros", "Clasificación": "Gasto de administración", "Valor mensual": 400_000},
        {"Concepto": "Publicidad digital", "Clasificación": "Gasto de ventas", "Valor mensual": 2_500_000},
        {"Concepto": "Ferias y degustaciones", "Clasificación": "Gasto de ventas", "Valor mensual": 700_000},
    ])

    # Financiación
    pct_deuda: float = 0.40
    tasa_credito: float = 0.22           # E.A. en la moneda del crédito
    moneda_credito: str = "COP"          # "COP" | "USD"
    plazo_credito: int = 5
    # WACC (dólares)
    rf: float = 0.0122                   # tasa libre de riesgo en USD (bonos del Tesoro de EE. UU.)
    rm: float = 0.1575                   # rendimiento esperado del mercado (S&P 500)
    beta_u: float = 0.70                 # beta desapalancado de la industria (Damodaran)
    embi: float = 0.0809                 # riesgo país (EMBI Colombia)
    tasa_manual: float | None = None     # si se da, reemplaza al WACC


# ============================================================ Modelo
def calcular(s: Supuestos, f_unidades=1.0, f_precio=1.0, f_cv=1.0, f_fijos=1.0, f_inversion=1.0,
             tasa_forzada=None, detalle=True):
    """Calcula el modelo completo. Los factores f_* sirven para sensibilidad y puntos de equilibrio."""
    n, t = s.n, s.t
    tar = s.tarifas
    par = completar_parametros(s.parametros, s.anio_inicio, n, s.crec_smmlv_extra)
    anios = [p["Año"] for p in par]
    cols = ["Año 0"] + [f"Año {i} ({a})" for i, a in enumerate(anios, 1)]
    ipc = [p["IPC Colombia (%)"] / 100 for p in par]
    ipc_us = [p["IPC EE. UU. (%)"] / 100 for p in par]
    # factor de inflación acumulado (año 1 = 1)
    fac = [1.0]
    for i in range(1, n):
        fac.append(fac[-1] * (1 + ipc[i]))
    fac_precio = [1.0]
    for i in range(1, n):
        fac_precio.append(fac_precio[-1] * (1 + ipc[i] + s.ajuste_real_precio))

    # ---------------- Mercado
    clientes = s.poblacion * s.pct_segmento * s.pct_intencion * s.participacion
    demanda1 = clientes * s.frecuencia
    demanda = [demanda1 * (1 + s.crec_unidades) ** i for i in range(n)]
    unidades = [min(d, s.capacidad) if s.capacidad > 0 else d for d in demanda]
    unidades = [u * f_unidades for u in unidades]
    prods = [p for p in s.productos if p.get("Mezcla (%)", 0) > 0]
    tot_mezcla = sum(p["Mezcla (%)"] for p in prods) or 1
    mezcla = [p["Mezcla (%)"] / tot_mezcla for p in prods]
    precio1 = [p["Precio (sin IVA)"] * f_precio for p in prods]
    cvu1 = [p["Costo variable unitario"] * f_cv for p in prods]
    precio_pond1 = sum(m * p for m, p in zip(mezcla, precio1))
    cvu_pond1 = sum(m * c for m, c in zip(mezcla, cvu1))
    pct_var = s.pct_gasto_var_ventas + s.ica_por_mil / 1000

    ventas, cv_prod, gasto_var = [], [], []
    unidades_prod = []
    for i in range(n):
        u = unidades[i]
        up = [u * m for m in mezcla]
        unidades_prod.append(up)
        v = sum(q * p * fac_precio[i] for q, p in zip(up, precio1))
        c = sum(q * cu * fac[i] for q, cu in zip(up, cvu1))
        ventas.append(v); cv_prod.append(c); gasto_var.append(v * pct_var)

    # ---------------- Nómina
    nom_area = {"Operativa": [0.0] * n, "Administrativa": [0.0] * n, "Ventas": [0.0] * n}
    detalle_nomina = []
    for i in range(n):
        smmlv, aux = par[i]["SMMLV"], par[i]["Auxilio de transporte"]
        for e in s.nomina:
            cant = e.get("Cantidad", 0) or 0
            if cant <= 0:
                continue
            if e.get("Unidad") == "SMMLV":
                sal = e["Salario"] * smmlv
            else:
                f_sal = 1.0
                for k in range(1, i + 1):
                    f_sal *= 1 + ipc[k] + s.aumento_salarial_extra
                sal = e["Salario"] * f_sal
            c = costo_empleado(sal, e.get("Nivel de riesgo", "Riesgo I"), e.get("Contrato", "Laboral"),
                               smmlv, aux, tar)
            anual = c["Total mes"] * 12 * cant
            area = e.get("Área", "Administrativa")
            nom_area.setdefault(area, [0.0] * n)
            nom_area[area][i] += anual
            if i == 0 and detalle:
                fila = {"Cargo": e.get("Cargo", ""), "Área": area, "Cantidad": cant}
                fila.update({k: v for k, v in c.items()})
                fila["Factor prestacional"] = c["Total mes"] / sal - 1 if sal else 0
                fila["Costo anual (todos)"] = anual
                detalle_nomina.append(fila)

    # ---------------- Costos y gastos fijos
    fijos = {"Costo fijo de producción": [0.0] * n, "Gasto de administración": [0.0] * n, "Gasto de ventas": [0.0] * n}
    for f in s.fijos:
        cl = f.get("Clasificación", "Gasto de administración")
        fijos.setdefault(cl, [0.0] * n)
        for i in range(n):
            fijos[cl][i] += (f.get("Valor mensual", 0) or 0) * 12 * fac[i] * f_fijos
    for k in nom_area:
        nom_area[k] = [x * f_fijos for x in nom_area[k]]

    # ---------------- Inversión
    inv_activos = sum(a.get("Valor", 0) or 0 for a in s.activos) * f_inversion
    inv_dif = sum(d.get("Valor", 0) or 0 for d in s.diferidos) * f_inversion
    imprevistos = (inv_activos + inv_dif) * s.imprevistos
    dep = [0.0] * n
    for a in s.activos:
        vida = a.get("Vida útil (años)", 0) or 0
        if vida > 0:
            anual = (a.get("Valor", 0) or 0) * f_inversion * (1 + s.imprevistos) / vida
            for i in range(min(n, int(vida))):
                dep[i] += anual
    amort = [0.0] * n
    for d in s.diferidos:
        anos = d.get("Años de amortización", 0) or 0
        if anos > 0:
            anual = (d.get("Valor", 0) or 0) * f_inversion * (1 + s.imprevistos) / anos
            for i in range(min(n, int(anos))):
                amort[i] += anual
    activos_brutos = inv_activos * (1 + s.imprevistos)
    valor_libros = activos_brutos - sum(dep)

    # ---------------- Capital de trabajo
    fijos_efectivo = [fijos["Costo fijo de producción"][i] + fijos["Gasto de administración"][i]
                      + fijos["Gasto de ventas"][i] + sum(nom_area[k][i] for k in nom_area) for i in range(n)]
    kt = [ventas[i] * s.dias_cartera / 360 + cv_prod[i] * s.dias_inventario / 360
          - cv_prod[i] * s.dias_proveedores / 360 + fijos_efectivo[i] / 12 * s.meses_caja for i in range(n)]
    kt = [max(0.0, x) for x in kt]
    # inversión en KT: año 0 = KT del año 1; año i = KT(i+1) − KT(i); último año se recupera todo
    inv_kt = [kt[0]] + [(kt[i] - kt[i - 1]) for i in range(1, n)] + [-kt[-1]]
    inversion_total = activos_brutos + inv_dif * (1 + s.imprevistos) + kt[0]

    # ---------------- WACC
    ipc_col_lp = sum(ipc) / n
    ipc_us_lp = sum(ipc_us) / n
    deuda0 = inversion_total * s.pct_deuda
    patrimonio0 = inversion_total - deuda0
    kd_cop = (convertir_tasa_a_pesos(s.tasa_credito, ipc_col_lp, ipc_us_lp)
              if s.moneda_credito == "USD" else s.tasa_credito)
    D, E = s.pct_deuda, 1 - s.pct_deuda
    beta_l = s.beta_u * (1 + (1 - t) * D / E) if E > 0 else float("nan")
    ke_usd = s.rf + beta_l * (s.rm - s.rf) + s.embi
    ke_cop = convertir_tasa_a_pesos(ke_usd, ipc_col_lp, ipc_us_lp)
    ku_usd = s.rf + s.beta_u * (s.rm - s.rf) + s.embi
    ku_cop = convertir_tasa_a_pesos(ku_usd, ipc_col_lp, ipc_us_lp)
    wacc = kd_cop * (1 - t) * D + ke_cop * E
    tasa = tasa_forzada if tasa_forzada is not None else (s.tasa_manual if s.tasa_manual else wacc)

    # ---------------- Deuda (cuota fija anual)
    plazo = max(1, int(s.plazo_credito))
    cuota = cuota_fija(deuda0, kd_cop, plazo)
    saldo = deuda0
    intereses, abonos, saldos = [], [], []
    for i in range(n):
        if i < plazo and saldo > 0.005:
            it = saldo * kd_cop
            ab = cuota - it
            if i == n - 1 and plazo > n:      # el proyecto termina: se cancela el saldo
                ab = saldo
        else:
            it, ab = 0.0, 0.0
        saldo -= ab
        intereses.append(it); abonos.append(ab); saldos.append(max(saldo, 0.0))

    # ---------------- Estado de resultados
    cf_prod = [fijos["Costo fijo de producción"][i] + nom_area["Operativa"][i] for i in range(n)]
    ga = [fijos["Gasto de administración"][i] + nom_area["Administrativa"][i] for i in range(n)]
    gv = [fijos["Gasto de ventas"][i] + nom_area["Ventas"][i] for i in range(n)]
    for k in nom_area:
        if k not in ("Operativa", "Administrativa", "Ventas"):
            ga = [ga[i] + nom_area[k][i] for i in range(n)]
    for k in fijos:
        if k not in ("Costo fijo de producción", "Gasto de administración", "Gasto de ventas"):
            ga = [ga[i] + fijos[k][i] for i in range(n)]
    util_bruta = [ventas[i] - cv_prod[i] - cf_prod[i] for i in range(n)]
    ebit = [util_bruta[i] - ga[i] - gv[i] - gasto_var[i] - dep[i] - amort[i] for i in range(n)]
    uai = [ebit[i] - intereses[i] for i in range(n)]
    imp = [max(0.0, x) * t for x in uai]
    neta = [uai[i] - imp[i] for i in range(n)]
    imp_operativo = [max(0.0, x) * t for x in ebit]
    escudo = [imp_operativo[i] - imp[i] for i in range(n)]

    # ---------------- Flujo de caja libre
    vt = 0.0
    nopat = [ebit[i] - imp_operativo[i] for i in range(n)]
    fcl_oper = [nopat[i] + dep[i] + amort[i] for i in range(n)]
    if s.metodo_vt == "libros":
        vt = valor_libros
    fcl = [-(activos_brutos + inv_dif * (1 + s.imprevistos)) - inv_kt[0]]
    for i in range(n):
        f = fcl_oper[i] - inv_kt[i + 1]
        fcl.append(f)
    if s.metodo_vt == "perpetuidad" and tasa > s.g_perpetuidad:
        fcl[-1] -= kt[-1]          # en perpetuidad el capital de trabajo no se recupera
        vt = fcl[-1] * (1 + s.g_perpetuidad) / (tasa - s.g_perpetuidad)
    fcl[-1] += vt

    # ---------------- Flujo del accionista
    fca = [fcl[0] + deuda0] + [fcl[i + 1] - intereses[i] - abonos[i] + escudo[i] for i in range(n)]

    ind = {
        "VPN": vpn(tasa, fcl), "TIR": tir(fcl), "TIRM": tirm(fcl, tasa, tasa),
        "B/C": relacion_bc(tasa, fcl), "PRI": pri_descontado(tasa, fcl),
        "VPN accionista": vpn(ke_cop, fca), "TIR accionista": tir(fca),
    }
    res = {"tasa": tasa, "wacc": wacc, "VPN": ind["VPN"], "ind": ind}
    if not detalle:
        return res

    # ---------------- Punto de equilibrio contable por año
    pe = []
    for i in range(n):
        p_pond = precio_pond1 * fac_precio[i]
        c_pond = cvu_pond1 * fac[i]
        mcu = p_pond * (1 - pct_var) - c_pond
        cf_desemb = cf_prod[i] + ga[i] + gv[i]
        cf_cont = cf_desemb + dep[i] + amort[i]
        q_cont = cf_cont / mcu if mcu > 0 else None
        q_caja = cf_desemb / mcu if mcu > 0 else None
        q_fin = (cf_cont + intereses[i]) / mcu if mcu > 0 else None
        pe.append({"Año": anios[i], "Precio promedio ponderado": p_pond,
                   "Costo variable unitario ponderado": c_pond,
                   "Gasto variable por unidad (comisiones + ICA)": p_pond * pct_var,
                   "Margen de contribución unitario": mcu,
                   "Razón de contribución": mcu / p_pond if p_pond else 0,
                   "Costos y gastos fijos (con depreciación)": cf_cont,
                   "PE contable (unidades)": q_cont,
                   "PE contable (ventas $)": q_cont * p_pond if q_cont else None,
                   "PE de efectivo (unidades, sin depreciación)": q_caja,
                   "PE con gastos financieros (unidades)": q_fin,
                   "Unidades proyectadas": unidades[i],
                   "Margen de seguridad": (unidades[i] - q_cont) / unidades[i] if q_cont and unidades[i] else None})

    res.update({
        "cols": cols, "anios": anios, "parametros": par,
        "clientes": clientes, "demanda": demanda, "unidades": unidades, "unidades_prod": unidades_prod,
        "productos": [p["Producto"] for p in prods], "mezcla": mezcla, "precio1": precio1, "cvu1": cvu1,
        "fac": fac, "fac_precio": fac_precio, "pct_var": pct_var,
        "ventas": ventas, "cv_prod": cv_prod, "gasto_var": gasto_var, "cf_prod": cf_prod, "ga": ga, "gv": gv,
        "nom_area": nom_area, "fijos": fijos, "detalle_nomina": detalle_nomina,
        "dep": dep, "amort": amort, "util_bruta": util_bruta, "ebit": ebit, "intereses": intereses,
        "uai": uai, "imp": imp, "neta": neta, "imp_operativo": imp_operativo, "escudo": escudo,
        "nopat": nopat, "fcl_oper": fcl_oper, "inv_kt": inv_kt, "kt": kt, "vt": vt, "valor_libros": valor_libros,
        "fcl": fcl, "fca": fca, "abonos": abonos, "saldos": saldos, "cuota": cuota,
        "inv_activos": activos_brutos, "inv_dif": inv_dif * (1 + s.imprevistos), "imprevistos": imprevistos,
        "inversion_total": inversion_total, "deuda0": deuda0, "patrimonio0": patrimonio0,
        "kd_cop": kd_cop, "beta_l": beta_l, "ke_usd": ke_usd, "ke_cop": ke_cop, "ku_usd": ku_usd, "ku_cop": ku_cop,
        "ipc_col_lp": ipc_col_lp, "ipc_us_lp": ipc_us_lp, "pe": pe,
    })
    return res


# ============================================================ Puntos de equilibrio financieros (VPN = 0)
def equilibrio_vpn(s: Supuestos):
    """Valor de cada variable que hace VPN = 0, manteniendo las demás constantes.

    Devuelve factores (1 = caso base) y la tasa a la que VPN = 0 (la TIR).
    """
    base = calcular(s, detalle=False)
    tasa = base["tasa"]

    def raiz(nombre, lo, hi):
        return biseccion(lambda x: calcular(s, tasa_forzada=tasa, detalle=False, **{nombre: x})["VPN"], lo, hi)

    return {
        "f_unidades": raiz("f_unidades", 0.0, 50.0),
        "f_precio": raiz("f_precio", 0.0, 20.0),
        "f_cv": raiz("f_cv", 0.0, 50.0),
        "f_fijos": raiz("f_fijos", 0.0, 50.0),
        "f_inversion": raiz("f_inversion", 0.0, 50.0),
        "tasa": base["ind"]["TIR"],
    }


def tornado(s: Supuestos, delta=0.10):
    base = calcular(s, detalle=False)
    tasa = base["tasa"]
    out = []
    for etiqueta, nombre in [("Unidades vendidas", "f_unidades"), ("Precio de venta", "f_precio"),
                             ("Costo variable unitario", "f_cv"), ("Costos y gastos fijos", "f_fijos"),
                             ("Inversión inicial", "f_inversion")]:
        baja = calcular(s, tasa_forzada=tasa, detalle=False, **{nombre: 1 - delta})["VPN"]
        alta = calcular(s, tasa_forzada=tasa, detalle=False, **{nombre: 1 + delta})["VPN"]
        out.append({"Variable": etiqueta, "−": baja, "+": alta})
    out.append({"Variable": "Tasa de descuento",
                "−": calcular(s, tasa_forzada=tasa * (1 - delta), detalle=False)["VPN"],
                "+": calcular(s, tasa_forzada=tasa * (1 + delta), detalle=False)["VPN"]})
    return base["VPN"], out


# ============================================================ Formatos
def pct(x, dec=2):
    if x is None:
        return "—"
    return f"{x * 100:,.{dec}f} %".replace(",", "X").replace(".", ",").replace("X", ".")


def num(x, dec=0):
    if x is None:
        return "—"
    return f"{x:,.{dec}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def pesos(x, dec=0):
    if x is None:
        return "—"
    return ("-$ " if x < 0 else "$ ") + num(abs(x), dec)


if __name__ == "__main__":
    s = Supuestos()
    r = calcular(s)
    print("Unidades año 1:", num(r["unidades"][0]), "| clientes:", num(r["clientes"]))
    print("Ventas:", [num(v / 1e6, 1) for v in r["ventas"]])
    print("EBIT:", [num(v / 1e6, 1) for v in r["ebit"]])
    print("Inversión total:", pesos(r["inversion_total"]))
    print("Ke USD", pct(r["ke_usd"]), "Ke COP", pct(r["ke_cop"]), "Kd", pct(r["kd_cop"]), "WACC", pct(r["wacc"]))
    print("FCL:", [num(v / 1e6, 1) for v in r["fcl"]])
    print("VPN:", pesos(r["VPN"]), "TIR:", pct(r["ind"]["TIR"]), "B/C", r["ind"]["B/C"], "PRI", r["ind"]["PRI"])
    print("VPN acc:", pesos(r["ind"]["VPN accionista"]), "TIR acc:", pct(r["ind"]["TIR accionista"]))
    for p in r["pe"]:
        print(p["Año"], "PE u:", num(p["PE contable (unidades)"]), "proy:", num(p["Unidades proyectadas"]),
              "MS:", pct(p["Margen de seguridad"]))
    eq = equilibrio_vpn(s)
    print("Equilibrio VPN=0:", {k: (round(v, 4) if v else v) for k, v in eq.items()})
