"""
=============================================================================
SINCRONIZADOR HISTÃ“RICO MASIVO (SOFT RESTAURANT 11 -> DC RESTAURANTES)
Desarrollado para DC AsesorÃ­as Empresariales
=============================================================================
"""

import os
import sys
import json
import unicodedata
import urllib.request
import urllib.error
import datetime
from pathlib import Path
import queries_sr11 as queries

# Configurar codificaciÃ³n segura de consola en Windows
if hasattr(sys.stdout, 'reconfigure'):
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
        sys.stderr.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

if getattr(sys, 'frozen', False):
    CURRENT_DIR = Path(sys.executable).resolve().parent
else:
    CURRENT_DIR = Path(__file__).resolve().parent

CONFIG_PATH = CURRENT_DIR / "config.json"

DIAS_ESPANOL = {
    "monday": "Lunes", "tuesday": "Martes", "wednesday": "MiÃ©rcoles",
    "thursday": "Jueves", "friday": "Viernes", "saturday": "SÃ¡bado", "sunday": "Domingo",
    "lunes": "Lunes", "martes": "Martes", "miÃ©rcoles": "MiÃ©rcoles", "miercoles": "MiÃ©rcoles",
    "jueves": "Jueves", "viernes": "Viernes", "sÃ¡bado": "SÃ¡bado", "sabado": "SÃ¡bado", "domingo": "Domingo"
}


def cargar_config():
    if not CONFIG_PATH.exists():
        print(f"[ERROR] No se encontro config.json en: {CONFIG_PATH}")
        sys.exit(1)
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def obtener_conexion_sql(config):
    try:
        import pyodbc
    except ImportError:
        print("[ERROR] pyodbc no esta instalado.")
        sys.exit(1)

    sql_cfg = config.get("sql_server", {})
    servidor_raw = str(sql_cfg.get("servidor", ".\\NATIONALSOFT") or ".\\NATIONALSOFT").strip()
    while "\\\\" in servidor_raw:
        servidor_raw = servidor_raw.replace("\\\\", "\\")
    servidor = servidor_raw
    base_datos = str(sql_cfg.get("base_datos", "softrestaurant11") or "softrestaurant11").strip()
    usuario = str(sql_cfg.get("usuario", "sa") or "sa").strip()
    clave = str(sql_cfg.get("clave", "") or "")
    driver = str(sql_cfg.get("driver", "ODBC Driver 11 for SQL Server") or "").strip()
    usar_win = bool(sql_cfg.get("usar_autenticacion_windows", True))

    drivers_instalados = []
    try:
        drivers_instalados = pyodbc.drivers()
    except Exception:
        drivers_instalados = []

    drivers_a_probar = [
        driver,
        "ODBC Driver 17 for SQL Server",
        "ODBC Driver 18 for SQL Server",
        "ODBC Driver 11 for SQL Server",
        "SQL Server Native Client 11.0",
        "SQL Server"
    ]
    drivers_unicos = []
    for d in drivers_a_probar:
        if d and d not in drivers_unicos:
            if not drivers_instalados or d in drivers_instalados:
                drivers_unicos.append(d)
    if not drivers_unicos:
        drivers_unicos = [d for d in drivers_a_probar if d]

    partes_srv = [p for p in servidor.split("\\") if p]
    instancia = partes_srv[-1] if len(partes_srv) >= 2 else ""
    servidores_a_probar = []
    for cand in ([servidor] + ([f".\\{instancia}", f"localhost\\{instancia}", f"(local)\\{instancia}"] if instancia else [])):
        if cand and cand not in servidores_a_probar:
            servidores_a_probar.append(cand)

    modos_auth = [True, False] if usar_win else [False, True]
    ultimo_error = ""

    for modo_win in modos_auth:
        if not modo_win and not usuario:
            continue
        for srv in servidores_a_probar:
            for drv in drivers_unicos:
                try:
                    extra_tls = "TrustServerCertificate=yes;" if ("17" in drv or "18" in drv) else ""
                    if modo_win:
                        conn_str = f"DRIVER={{{drv}}};SERVER={srv};DATABASE={base_datos};Trusted_Connection=yes;{extra_tls}"
                    else:
                        conn_str = f"DRIVER={{{drv}}};SERVER={srv};DATABASE={base_datos};UID={usuario};PWD={clave};{extra_tls}"
                    conn = pyodbc.connect(conn_str, timeout=6)
                    return conn
                except Exception as e:
                    ultimo_error = str(e)
                    continue

    detalle = f" | Detalle: {ultimo_error[:220]}" if ultimo_error else ""
    raise Exception(f"No fue posible conectar con SQL Server en [{servidor}] base de datos [{base_datos}]{detalle}")


def ejecutar_query(conn, query, params=None):
    cursor = conn.cursor()
    if params:
        cursor.execute(query, params)
    else:
        cursor.execute(query)
    columnas = [col[0].lower() for col in cursor.description]
    filas = cursor.fetchall()
    resultados = []
    for f in filas:
        item = {}
        for idx, val in enumerate(f):
            col = columnas[idx]
            if isinstance(val, (datetime.date, datetime.datetime)):
                item[col] = str(val)
            elif isinstance(val, (float, int)):
                item[col] = float(val) if isinstance(val, float) else int(val)
            elif val is None:
                item[col] = 0 if any(k in col for k in ["total", "monto", "cant", "precio", "subtotal", "impo", "propina", "descuento", "pax", "ctas", "alimento", "bebida"]) else ""
            elif hasattr(val, '__float__'):
                item[col] = float(val)
            else:
                item[col] = str(val).strip()
        resultados.append(item)
    cursor.close()
    return resultados


def formatear_dia_espanol(nombre_dia, fecha_str):
    if nombre_dia and str(nombre_dia).strip().lower() in DIAS_ESPANOL:
        return DIAS_ESPANOL[str(nombre_dia).strip().lower()]
    try:
        dt = datetime.datetime.strptime(fecha_str[:10], "%Y-%m-%d")
        dias = ["Lunes", "Martes", "Miercoles", "Jueves", "Viernes", "Sabado", "Domingo"]
        return dias[dt.weekday()]
    except Exception:
        return "Lunes"


def from_firestore_value(val_dict):
    if not isinstance(val_dict, dict):
        return val_dict
    if "stringValue" in val_dict:
        return val_dict["stringValue"]
    if "integerValue" in val_dict:
        try:
            return int(val_dict["integerValue"])
        except Exception:
            return val_dict["integerValue"]
    if "doubleValue" in val_dict:
        return float(val_dict["doubleValue"])
    if "booleanValue" in val_dict:
        return val_dict["booleanValue"]
    if "nullValue" in val_dict:
        return None
    if "mapValue" in val_dict:
        fields = val_dict.get("mapValue", {}).get("fields", {})
        return {k: from_firestore_value(v) for k, v in fields.items()}
    if "arrayValue" in val_dict:
        values = val_dict.get("arrayValue", {}).get("values", [])
        return [from_firestore_value(v) for v in values]
    return val_dict


def to_firestore_value(val):
    if isinstance(val, bool):
        return {"booleanValue": val}
    elif isinstance(val, int):
        return {"integerValue": str(val)}
    elif isinstance(val, float):
        return {"doubleValue": float(val)}
    elif isinstance(val, str):
        return {"stringValue": val}
    elif isinstance(val, list):
        return {"arrayValue": {"values": [to_firestore_value(x) for x in val]}}
    elif isinstance(val, dict):
        return {"mapValue": {"fields": {k: to_firestore_value(v) for k, v in val.items()}}}
    elif val is None:
        return {"nullValue": None}
    else:
        return {"stringValue": str(val)}


# =========================================================================
# CONSULTAS HISTÃ“RICAS
# =========================================================================

# Importar consultas oficiales centralizadas
import queries_sr11 as queries

QUERY_MESES_HISTORICOS = queries.QUERY_MESES_HISTORICOS
QUERY_VENTAS_MES = queries.QUERY_VENTAS_MES
QUERY_PAGOS_MES = queries.QUERY_PAGOS_MES
QUERY_PRODUCTOS_MES = queries.QUERY_PRODUCTOS_MES
QUERY_COMPRAS_PROVEEDORES_MES = queries.QUERY_COMPRAS_PROVEEDORES_MES
QUERY_COMPRAS_INSUMOS_MES = queries.QUERY_COMPRAS_INSUMOS_MES


def subir_compras_a_netcup(netcup_url, empresa_id, period_key, suppliers_list, supplies_list, staff_lunch_list=None, waste_list=None, token="dc_restodata_secure_token_2026"):
    """
    Envía compras por proveedor, insumos, comida personal y mermas directamente a la API de Netcup VPS sin pasar por Firebase
    (evitando el límite de 1MB por documento de Firestore).
    """
    if not suppliers_list and not supplies_list and not staff_lunch_list and not waste_list:
        return True

    base_url = (netcup_url or "https://restodata.dcasesoriaslatam.com").rstrip("/")
    endpoint = f"{base_url}/api/compras"

    payload = {
        "empresa_id": empresa_id,
        "period_key": period_key,
        "suppliers": suppliers_list or [],
        "supplies": supplies_list or [],
        "staffLunch": staff_lunch_list or [],
        "waste": waste_list or [],
        "token": token
    }

    try:
        raw_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            endpoint,
            data=raw_bytes,
            headers={
                "Content-Type": "application/json",
                "User-Agent": "DC-Restaurantes-Historical/1.0"
            },
            method="POST"
        )
        with urllib.request.urlopen(req, timeout=45) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            if data.get("success"):
                recs = data.get("recordsCount", {})
                print(f" [Netcup VPS: {recs.get('suppliers', len(suppliers_list or []))} compras, {recs.get('supplies', len(supplies_list or []))} insumos, {recs.get('staffLunch', len(staff_lunch_list or []))} almuerzos, {recs.get('waste', len(waste_list or []))} mermas OK]", end="", flush=True)
                return True
    except Exception as e:
        print(f" [Netcup Aviso: {e}]", end="", flush=True)
        return False


def extraer_recetas_sql(conn):
    rows = []
    try:
        rows = ejecutar_query(conn, queries.QUERY_RECETAS_POS)
    except Exception:
        try:
            rows = ejecutar_query(conn, queries.QUERY_RECETAS_POS_SIMPLE)
        except Exception as e2:
            print(f"  [RECETAS AVISO] No se pudieron consultar recetas en SQL Server: {e2}")
            return []

    if not rows:
        return []

    recetas_map = {}
    for r in rows:
        prod_id = str(r.get("idproducto") or "").strip()
        prod_name = str(r.get("producto") or "").strip()
        if not prod_name:
            continue
        key = prod_id or prod_name.lower()
        qty = float(r.get("cantidad") or 0)
        unit_cost = float(r.get("costo_unitario") or 0)
        if qty <= 0:
            continue

        if key not in recetas_map:
            sale_price = round(float(r.get("precio_venta") or 0))
            recetas_map[key] = {
                "id": f"rec_pos_{prod_id or abs(hash(prod_name))}",
                "posProductId": prod_id,
                "name": prod_name,
                "category": str(r.get("categoria") or "General").strip() or "General",
                "portion": "1 porción",
                "prepTime": "15 min",
                "salePrice": sale_price,
                "suggestedMargin": 68,
                "notes": "Sincronizada automáticamente desde Soft Restaurant POS.",
                "source": "pos_connector",
                "ingredients": []
            }

        subtotal = round(qty * unit_cost, 2)
        recetas_map[key]["ingredients"].append({
            "name": str(r.get("insumo") or "Insumo").strip(),
            "qty": round(qty, 4),
            "unit": str(r.get("unidad") or "und").strip().lower(),
            "unitCost": round(unit_cost, 2),
            "subtotal": round(subtotal)
        })

    return [rec for rec in recetas_map.values() if rec["ingredients"]]


def subir_recetas_a_netcup(netcup_url, empresa_id, recipes_list, token="dc_restodata_secure_token_2026"):
    if not recipes_list:
        return True
    base_url = (netcup_url or "https://restodata.dcasesoriaslatam.com").rstrip("/")
    endpoint = f"{base_url}/api/recetas"
    payload = {
        "empresa_id": empresa_id,
        "recipes": recipes_list,
        "source": "pos_connector",
        "token": token
    }
    try:
        raw_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            endpoint,
            data=raw_bytes,
            headers={
                "Content-Type": "application/json",
                "User-Agent": "DC-Restaurantes-Historical/2.1"
            },
            method="POST"
        )
        with urllib.request.urlopen(req, timeout=45) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            if data.get("success"):
                print(f"  -> [NETCUP RECETARIO] {data.get('count', len(recipes_list))} fichas técnicas subidas automáticamente al Recetario.")
                return True
            else:
                print(f"  -> [NETCUP RECETARIO AVISO] {data.get('message')}")
                return False
    except Exception as e:
        print(f"  -> [NETCUP RECETARIO AVISO] No se pudieron subir recetas ({e}).")
        return False


def sincronizar_historial_completo():
    config = cargar_config()
    empresa_cfg = config.get("empresa", {})
    empresa_id = empresa_cfg.get("empresa_id", "comp_1791483439223_u53rxi3")
    nombre_rest = empresa_cfg.get("nombre_restaurante", "La Margarita de San Fernando")

    print("\n" + "="*70)
    print("  DC RESTAURANTES - CARGA HISTORICA MASIVA DESDE SOFT RESTAURANT 11")
    print(f"  Empresa : {nombre_rest} (ID: {empresa_id})")
    print("="*70 + "\n")

    conn = obtener_conexion_sql(config)

    print("[1/3] Explorando historial de ventas en Soft Restaurant 11...")
    meses = ejecutar_query(conn, QUERY_MESES_HISTORICOS)
    if not meses:
        print("[AVISO] No se encontraron meses con ventas registradas en la base de datos.")
        conn.close()
        return

    print(f" -> Se encontraron {len(meses)} período(s) con ventas registradas:")
    total_general = 0.0
    for m in meses:
        periodo = m["periodo"]
        facturas = int(m.get("total_facturas", 0))
        ventas = float(m.get("total_ventas", 0))
        total_general += ventas
        print(f"    * Período {periodo}: {facturas:,} facturas ventas (${ventas:,.0f} COP)")

    print(f"\n -> Ventas Históricas Totales : ${total_general:,.0f} COP\n")

    # Leer documento actual de Firestore para mergear sin perder datos
    project_id = "dcasesorias-col"
    doc_url = f"https://firestore.googleapis.com/v1/projects/{project_id}/databases/(default)/documents/companies/{empresa_id}"
    req = urllib.request.Request(doc_url, headers={"User-Agent": "DC-Restaurantes-Historical/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            doc_data = json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        print(f"[ERROR NUBE] No se pudo conectar a Firebase para leer la empresa {empresa_id}: {e}")
        conn.close()
        return

    fields = doc_data.get("fields", {})
    periods = from_firestore_value(fields.get("periods", {})) or {}

    out_dir = CURRENT_DIR / "exportaciones_turnos"
    out_dir.mkdir(exist_ok=True)

    print("[2/3] Procesando y extrayendo cada mes detallado (Ventas, Formas de Pago, Productos)...")

    for idx, m in enumerate(meses, start=1):
        periodo = m["periodo"]
        print(f"\n [{idx}/{len(meses)}] Procesando perÃ­odo {periodo}...")

        # 1. Ventas diarias del mes
        ventas_raw = ejecutar_query(conn, QUERY_VENTAS_MES, [periodo])
        sales_list = []
        for v in ventas_raw:
            f_vta = v.get("fecha")
            no_pax = int(v.get("no_pax", 1)) or 1
            no_ctas = int(v.get("no_ctas", 1)) or 1
            tot_vta = float(v.get("total_vta", 0))
            sales_list.append({
                "fecha": f_vta,
                "dia": formatear_dia_espanol(v.get("dia"), f_vta),
                "no_ctas": no_ctas,
                "no_pax": no_pax,
                "fact_ini": str(v.get("fact_ini", "")),
                "fact_fin": str(v.get("fact_fin", "")),
                "alimentos": float(v.get("alimentos", 0)),
                "bebidas": float(v.get("bebidas", 0)),
                "otros": float(v.get("otros", 0)),
                "vta_bruta": float(v.get("vta_bruta", 0)),
                "descuentos": float(v.get("descuentos", 0)),
                "cortesias": float(v.get("cortesias", 0)),
                "impo": float(v.get("impo", 0)),
                "propina": float(v.get("propina", 0)),
                "total_vta": tot_vta,
                "prom_x_pax": round(tot_vta / no_pax) if no_pax > 0 else 0,
                "prom_x_cuenta": round(tot_vta / no_ctas) if no_ctas > 0 else 0
            })

        # Mapa rápido de folios exactos por día desde cheques (sales_list)
        folios_por_fecha = {}
        for s in sales_list:
            f_key = s.get("fecha")
            if not f_key:
                continue
            try:
                fi = int(str(s.get("fact_ini", "0")).strip() or 0)
            except Exception:
                fi = 0
            try:
                ff = int(str(s.get("fact_fin", "0")).strip() or 0)
            except Exception:
                ff = 0
            folios_por_fecha[f_key] = {
                "folio_ini": fi,
                "folio_fin": ff,
                "no_folios": int(s.get("no_ctas", 0) or 0)
            }

        def _norm_fp(texto):
            raw = unicodedata.normalize("NFKD", str(texto or ""))
            raw = "".join(ch for ch in raw if not unicodedata.combining(ch))
            return " ".join(raw.lower().strip().split())

        def _clasificar_forma_pago(descripcion, tipo_fp=0):
            fp = _norm_fp(descripcion)
            try:
                t_num = int(tipo_fp or 0)
            except Exception:
                t_num = 0
            # 1. Efectivo
            if any(k in fp for k in ["efectivo", "cash", "contado", "caja"]):
                return "efectivo"
            # 2. Tarjetas (Crédito/Débito/Datáfono/POS/Visa/Master/Redeban/Credibanco/Bold)
            es_tarjeta = (t_num == 2) or any(k in fp for k in [
                "tarjeta", "debito", "t.credito", "t credito", "t. credito",
                "t.debito", "t debito", "tc ", "td ", "visa", "master",
                "amex", "american", "diners", "datafono", "pos", "redeban",
                "credibanco", "bold", "sumup", "maestro"
            ]) or fp in ("tc", "td", "t/c", "t/d")
            if es_tarjeta:
                return "tarjetas"
            # 3. Pagos QR / Bre-B
            if any(k in fp for k in ["qr", "bre-b", "breb", "llave"]):
                return "qr"
            # 4. Transferencias digitales explícitas (Nequi, Transferencia, Bancolombia, Daviplata, PSE)
            if any(k in fp for k in [
                "transferencia", "transfer", "nequi", "bancolombia", "daviplata",
                "pse", "consignacion", "ahorro", "corriente", "rappi", "domicilio"
            ]):
                return "nequi"
            # 5. Ventas a Crédito / Cuentas por Cobrar (solo por nombre explícito; tipo=4 en SR11 es OTROS)
            es_credito = any(k in fp for k in [
                "credito", "cxc", "c x c", "cuenta por cobrar", "cuentas por cobrar",
                "por cobrar", "cartera", "fiado", "a cuenta", "convenio",
                "pendiente", "vale empleado", "consumo interno", "consumo empleado"
            ])
            if es_credito:
                return "creditos"
            # 6. Cualquier otro medio digital/otros -> Transferencias (nequi)
            return "nequi"

        # 2. Formas de pago del mes (con folio inicial/final y soporte de Créditos y QR)
        try:
            pagos_raw = ejecutar_query(conn, queries.QUERY_PAGOS_MES_CON_TIPO, [periodo])
        except Exception:
            pagos_raw = ejecutar_query(conn, QUERY_PAGOS_MES, [periodo])

        pagos_por_dia = {}
        for p in pagos_raw:
            f = p.get("fecha")
            if not f:
                continue
            if f not in pagos_por_dia:
                pagos_por_dia[f] = {
                    "efectivo": 0.0,
                    "tarjetas": 0.0,
                    "nequi": 0.0,
                    "creditos": 0.0,
                    "qr": 0.0,
                    "total": 0.0,
                    "dia": p.get("dia", ""),
                    "folios": 0,
                    "folio_ini": 0,
                    "folio_fin": 0
                }
            categoria = _clasificar_forma_pago(p.get("forma_pago", ""), p.get("tipo_fp", 0))
            monto = float(p.get("monto", 0))
            pagos_por_dia[f]["total"] += monto
            pagos_por_dia[f]["folios"] += int(p.get("transacciones", 1) or 0)
            pagos_por_dia[f][categoria] += monto
            try:
                p_ini = int(p.get("folio_ini") or 0)
                p_fin = int(p.get("folio_fin") or 0)
                if p_ini > 0 and (pagos_por_dia[f]["folio_ini"] == 0 or p_ini < pagos_por_dia[f]["folio_ini"]):
                    pagos_por_dia[f]["folio_ini"] = p_ini
                if p_fin > pagos_por_dia[f]["folio_fin"]:
                    pagos_por_dia[f]["folio_fin"] = p_fin
            except Exception:
                pass

        payment_methods_list = []
        for f, datos in sorted(pagos_por_dia.items()):
            f_info = folios_por_fecha.get(f, {})
            folio_ini = f_info.get("folio_ini") or datos.get("folio_ini", 0)
            folio_fin = f_info.get("folio_fin") or datos.get("folio_fin", 0)
            no_folios = f_info.get("no_folios") or datos.get("folios", 0)
            payment_methods_list.append({
                "fecha": f,
                "dia": formatear_dia_espanol(datos["dia"], f),
                "folio_ini": int(folio_ini or 0),
                "folio_fin": int(folio_fin or 0),
                "no_folios": int(no_folios or 0),
                "efectivo": datos["efectivo"],
                "tarjetas": datos["tarjetas"],
                "nequi": datos["nequi"],
                "creditos": datos["creditos"],
                "daviplata": datos["creditos"],
                "cxc_pendientes": datos["creditos"],
                "qr": datos["qr"],
                "venta_dia": datos["total"]
            })

        # 3. Productos vendidos del mes
        prods_raw = ejecutar_query(conn, QUERY_PRODUCTOS_MES, [periodo])
        daily_products_list = []
        for pr in prods_raw:
            f = pr.get("fecha")
            cant = float(pr.get("cant", 0))
            precio = float(pr.get("precio", 0))
            venta_total = round(cant * precio, 2) if (cant > 0 and precio > 0) else float(pr.get("total", 0))
            costo_unit = float(pr.get("costo_unit", 0))
            costo_total = round(cant * costo_unit, 2) if (cant > 0 and costo_unit > 0) else float(pr.get("costo_total", 0))
            daily_products_list.append({
                "fecha": f,
                "dia": formatear_dia_espanol(pr.get("dia"), f),
                "grupo": pr.get("grupo") or "General",
                "producto": pr.get("producto", ""),
                "cantidad": cant,
                "precio": precio,
                "venta_total": venta_total,
                "costo_unit": costo_unit,
                "costo": costo_unit,
                "costo_total": costo_total,
                "venta_costo": costo_total
            })

        # Consolidar productos mensuales para el modulo de Productos Mensuales
        monthly_prods_map = {}
        for pr in prods_raw:
            p_name = pr.get("producto", "").strip()
            if not p_name:
                continue
            g_name = pr.get("grupo") or "General"
            cant = float(pr.get("cant", 0))
            precio = float(pr.get("precio", 0))
            v_tot = round(cant * precio, 2) if (cant > 0 and precio > 0) else float(pr.get("total", 0))
            costo_unit = float(pr.get("costo_unit", 0))
            costo_total = round(cant * costo_unit, 2) if (cant > 0 and costo_unit > 0) else float(pr.get("costo_total", 0))
            key = p_name.lower()
            if key not in monthly_prods_map:
                monthly_prods_map[key] = {
                    "codigo": pr.get("codigo", ""),
                    "producto": p_name,
                    "grupo": g_name,
                    "cantidad": 0.0,
                    "precio": precio,
                    "total": 0.0,
                    "costo": costo_unit,
                    "costo_total": 0.0
                }
            monthly_prods_map[key]["cantidad"] += cant
            monthly_prods_map[key]["total"] += v_tot
            monthly_prods_map[key]["costo_total"] += costo_total

        tot_mes_prods = sum(item["total"] for item in monthly_prods_map.values())
        monthly_products_list = []
        cogs_auto_list = []
        for key, item in sorted(monthly_prods_map.items(), key=lambda x: x[1]["total"], reverse=True):
            cant = item["cantidad"]
            tot = item["total"]
            unit_p = round(tot / cant) if cant > 0 else item["precio"]
            unit_c = round(item["costo_total"] / cant, 2) if (cant > 0 and item["costo_total"] > 0) else item["costo"]
            item["precio"] = unit_p
            item["costo"] = unit_c
            item["participacion"] = round((tot / tot_mes_prods * 100), 1) if tot_mes_prods > 0 else 0
            monthly_products_list.append(item)

            vta_sin_impo = round(tot / 1.08, 2)
            c_tot = round(item["costo_total"], 2)
            util = round(vta_sin_impo - c_tot, 2)
            cogs_auto_list.append({
                "producto": item["producto"],
                "name": item["producto"],
                "grupo": item["grupo"],
                "category": item["grupo"],
                "precio_venta": unit_p,
                "cant": cant,
                "cantidad": cant,
                "vta_total_sin_impo": vta_sin_impo,
                "costo_unit": unit_c,
                "costo": unit_c,
                "venta_costo": c_tot,
                "utilidad": util,
                "margen_pct": round((util / vta_sin_impo * 100), 1) if vta_sin_impo > 0 else 0
            })

        # Preparar periodo en memoria
        # El conector sube EXCLUSIVAMENTE los 3 ítems operativos de Soft Restaurant:
        # 1. Ventas Diarias (sales)
        # 2. Formas de Pago (paymentMethods)
        # 3. Productos Vendidos (monthlyProducts y dailyProducts para el mes activo)
        # Las compras, gastos, etc. se gestionan manualmente vía Excel.
        is_current_active_period = (idx == len(meses))

        # monthlyProducts compacto (solo campos esenciales y ventas > 0, top 150)
        compact_mp = []
        for p in monthly_products_list:
            tot_p = float(p.get("total", p.get("total_venta", 0)))
            cant_p = float(p.get("cantidad", 0))
            if cant_p > 0 or tot_p > 0:
                compact_mp.append({
                    "producto": p.get("producto", ""),
                    "grupo": p.get("grupo", "General"),
                    "cantidad": cant_p,
                    "precio": float(p.get("precio", p.get("precio_unitario", 0))),
                    "total": tot_p,
                    "costo": float(p.get("costo", p.get("costo_unit", 0))),
                    "costo_total": float(p.get("costo_total", 0))
                })
        compact_mp = compact_mp[:150]

        if periodo not in periods:
            periods[periodo] = {}
        periods[periodo]["sales"] = sales_list
        periods[periodo]["paymentMethods"] = [pm for pm in payment_methods_list if float(pm.get("venta_dia", pm.get("monto", 0))) > 0] or payment_methods_list
        periods[periodo]["monthlyProducts"] = compact_mp
        periods[periodo]["dailyProducts"] = daily_products_list if is_current_active_period else []

        # 4. Compras por proveedor y por insumos de este mes
        suppliers_m = []
        try:
            compras_prov_raw = ejecutar_query(conn, QUERY_COMPRAS_PROVEEDORES_MES, [periodo])
            for c in compras_prov_raw:
                suppliers_m.append({
                    "fecha": c.get("fecha", ""),
                    "folio": str(c.get("folio", "")),
                    "factura": str(c.get("factura", "")),
                    "proveedor": str(c.get("proveedor", "Proveedor General")),
                    "nit": str(c.get("nit", "")),
                    "subtotal": float(c.get("subtotal", 0)),
                    "iva": float(c.get("iva", 0)),
                    "total": float(c.get("total", 0))
                })
        except Exception as e_prov:
            print(f" [Aviso Compras: {e_prov}]", end="", flush=True)

        supplies_m = []
        try:
            compras_ins_raw = ejecutar_query(conn, QUERY_COMPRAS_INSUMOS_MES, [periodo])
            for ci in compras_ins_raw:
                supplies_m.append({
                    "fecha": ci.get("fecha", ""),
                    "factura": str(ci.get("factura", "")),
                    "proveedor": str(ci.get("proveedor", "Proveedor General")),
                    "grupo": str(ci.get("grupo", "General")),
                    "insumo": str(ci.get("insumo", "Insumo")),
                    "unidad": str(ci.get("unidad", "UND")),
                    "cantidad": float(ci.get("cantidad", 0)),
                    "costo": float(ci.get("costo", 0)),
                    "subtotal": float(ci.get("subtotal", 0)),
                    "total": float(ci.get("total", 0))
                })
        except Exception as e_ins:
            print(f" [Aviso Insumos: {e_ins}]", end="", flush=True)

        # 5. Almuerzo de Personal (Comida de Empleados)
        staff_lunch_m = []
        cfg_conceptos = config.get("conceptos_almacen", {})
        kw_lunch = cfg_conceptos.get("palabras_comida_personal") or ["personal", "empleado", "almuerzo", "comida", "alimenta", "cuadrilla"]
        kw_waste = cfg_conceptos.get("palabras_bajas_mermas") or ["merma", "desperdicio", "baja", "caduc", "rotura", "deterioro", "descarte"]

        try:
            q_lunch = queries.get_query_movimientos_almacen_mes("movalmacen", "movalmacendetalle", "conceptosmovalmacen", kw_lunch)
            raw_lunch = ejecutar_query(conn, q_lunch, [periodo])
            for r in raw_lunch:
                c_cant = float(r.get("cantidad", 0))
                c_cost = float(r.get("costo", 0))
                c_tot = float(r.get("costo_total", 0))
                if c_cant > 0 or c_tot > 0:
                    staff_lunch_m.append({
                        "grupo": str(r.get("grupo") or "General").strip(),
                        "insumo": str(r.get("insumo") or "Insumo").strip(),
                        "und": str(r.get("und") or "UND").strip().upper(),
                        "cantidad": c_cant,
                        "cant": c_cant,
                        "costo": c_cost,
                        "costo_unit": c_cost,
                        "costo_total": c_tot
                    })
        except Exception:
            try:
                q_lunch_sal = queries.get_query_movimientos_almacen_mes("salidas", "salidasmovtos", "conceptossalida", kw_lunch)
                raw_lunch = ejecutar_query(conn, q_lunch_sal, [periodo])
                for r in raw_lunch:
                    c_cant = float(r.get("cantidad", 0))
                    c_cost = float(r.get("costo", 0))
                    c_tot = float(r.get("costo_total", 0))
                    if c_cant > 0 or c_tot > 0:
                        staff_lunch_m.append({
                            "grupo": str(r.get("grupo") or "General").strip(),
                            "insumo": str(r.get("insumo") or "Insumo").strip(),
                            "und": str(r.get("und") or "UND").strip().upper(),
                            "cantidad": c_cant,
                            "cant": c_cant,
                            "costo": c_cost,
                            "costo_unit": c_cost,
                            "costo_total": c_tot
                        })
            except Exception:
                pass

        # 6. Bajas, Desperdicios y Mermas de Almacén
        waste_m = []
        try:
            q_waste = queries.get_query_movimientos_almacen_mes("movalmacen", "movalmacendetalle", "conceptosmovalmacen", kw_waste)
            raw_waste = ejecutar_query(conn, q_waste, [periodo])
            for r in raw_waste:
                w_cant = float(r.get("cantidad", 0))
                w_cost = float(r.get("costo", 0))
                w_tot = float(r.get("costo_total", 0))
                if w_cant > 0 or w_tot > 0:
                    waste_m.append({
                        "grupo": str(r.get("grupo") or "General").strip(),
                        "insumo": str(r.get("insumo") or "Insumo").strip(),
                        "und": str(r.get("und") or "UND").strip().upper(),
                        "cantidad": w_cant,
                        "cant": w_cant,
                        "costo": w_cost,
                        "costo_unit": w_cost,
                        "costo_total": w_tot
                    })
        except Exception:
            try:
                q_waste_sal = queries.get_query_movimientos_almacen_mes("salidas", "salidasmovtos", "conceptossalida", kw_waste)
                raw_waste = ejecutar_query(conn, q_waste_sal, [periodo])
                for r in raw_waste:
                    w_cant = float(r.get("cantidad", 0))
                    w_cost = float(r.get("costo", 0))
                    w_tot = float(r.get("costo_total", 0))
                    if w_cant > 0 or w_tot > 0:
                        waste_m.append({
                            "grupo": str(r.get("grupo") or "General").strip(),
                            "insumo": str(r.get("insumo") or "Insumo").strip(),
                            "und": str(r.get("und") or "UND").strip().upper(),
                            "cantidad": w_cant,
                            "cant": w_cant,
                            "costo": w_cost,
                            "costo_unit": w_cost,
                            "costo_total": w_tot
                        })
            except Exception:
                pass

        # 7. Ventas por Vendedor / Mesero del mes (Módulo 9)
        tips_m = []
        try:
            raw_meseros = ejecutar_query(conn, queries.QUERY_MESEROS_MES, [periodo])
            if not raw_meseros:
                raw_meseros = ejecutar_query(conn, queries.QUERY_MESEROS_MES_FALLBACK, [periodo])
        except Exception:
            try:
                raw_meseros = ejecutar_query(conn, queries.QUERY_MESEROS_MES_FALLBACK, [periodo])
            except Exception:
                raw_meseros = []

        tot_team_m = sum(float(r.get("venta_total", 0)) for r in raw_meseros) if raw_meseros else 0
        for r in raw_meseros:
            nom = str(r.get("nombre") or "Mesero General").strip()
            if not nom:
                continue
            v_tot = float(r.get("venta_total", 0))
            prop = float(r.get("propina", 0))
            pax = int(r.get("no_personas", 1) or 1)
            efec = float(r.get("efectivo", 0))
            tarj = float(r.get("tarjetas", 0))
            otros = float(r.get("otros", 0))
            if efec == 0 and tarj == 0 and otros == 0 and v_tot > 0:
                efec = v_tot

            pct_v = round((v_tot / tot_team_m * 100), 1) if tot_team_m > 0 else 0
            pct_p = round((prop / v_tot * 100), 1) if v_tot > 0 else 0
            v_com = round(v_tot / pax, 0) if pax > 0 else 0

            tips_m.append({
                "nombre": nom,
                "facturas": int(r.get("facturas", 1) or 1),
                "no_personas": pax,
                "personas": pax,
                "venta_total": v_tot,
                "venta_sin_impo": float(r.get("venta_sin_impo", 0)),
                "impo": float(r.get("impo", 0)),
                "propina": prop,
                "efectivo": efec,
                "tarjetas": tarj,
                "otros": otros,
                "pct_venta": pct_v,
                "pct_propina": pct_p,
                "vta_comensal": v_com
            })

        if "historico_compras" not in locals():
            historico_compras = {}
        historico_compras[periodo] = {
            "suppliers": suppliers_m,
            "supplies": supplies_m,
            "staffLunch": staff_lunch_m,
            "waste": waste_m
        }

        # Guardar en periods[periodo] para almacenamiento en Firestore
        periods[periodo]["suppliers"] = suppliers_m
        periods[periodo]["purchaseCosts"] = suppliers_m
        periods[periodo]["supplies"] = supplies_m[:1200]
        if staff_lunch_m:
            periods[periodo]["staffLunch"] = staff_lunch_m
        if waste_m:
            periods[periodo]["waste"] = waste_m
        if tips_m:
            periods[periodo]["tips"] = tips_m

        # Guardar respaldo local COMPLETO en JSON (sin recortar nada en disco)
        backup_file = out_dir / f"historico_{empresa_id}_{periodo}.json"
        with open(backup_file, "w", encoding="utf-8") as bf:
            json.dump({
                "empresa_id": empresa_id,
                "periodo": periodo,
                "sales": sales_list,
                "paymentMethods": payment_methods_list,
                "monthlyProducts": compact_mp,
                "dailyProducts": daily_products_list if is_current_active_period else [],
                "suppliers": suppliers_m,
                "supplies": supplies_m,
                "staffLunch": staff_lunch_m,
                "waste": waste_m,
                "tips": tips_m
            }, bf, indent=2, ensure_ascii=False)

        print(f"    -> {len(sales_list)} dias de ventas | {len(payment_methods_list)} cierres pago | {len(compact_mp)} productos | {len(suppliers_m)} compras | {len(staff_lunch_m)} almuerzos | {len(waste_m)} mermas | {len(tips_m)} meseros")

    print("\n  -> Extrayendo catálogo completo de Recetas / Fichas Técnicas desde Soft Restaurant...")
    recipes_list = extraer_recetas_sql(conn)
    print(f"    -> {len(recipes_list)} recetas detectadas con ingredientes y costos.")

    conn.close()

    # [3/3] Subir los periodos procesados a Firestore
    print("\n[3/3] Subiendo períodos procesados a Firebase Firestore...")
    now_ts = int(datetime.datetime.now().timestamp() * 1000)
    ultimo_periodo = meses[-1]["periodo"]
    active_period = periods.get(ultimo_periodo, {})

    # Arquitectura de Alto Rendimiento: Cada período se almacena en su propio
    # documento independiente bajo la subcolección 'periods' (ej. companies/{id}/periods/{pk}).
    # Esto otorga hasta 1 MB exclusivo por cada mes, eliminando para siempre el error de límite de tamaño.
    meses_exitosos = 0
    total_periodos_a_subir = len(meses)

    for idx, m in enumerate(meses, start=1):
        pk = m["periodo"]
        period_data = periods.get(pk, {})
        if not period_data:
            continue

        period_doc_url = f"{doc_url}/periods/{pk}"
        p_payload = {
            "fields": {
                k: to_firestore_value(v) for k, v in period_data.items()
            }
        }
        p_bytes = json.dumps(p_payload).encode("utf-8")
        # Salvaguarda: si el documento excede 850 KB, recortar insumos para que nunca supere el límite de 1MB de Firestore
        if len(p_bytes) > 850 * 1024 and "supplies" in period_data:
            period_data_safe = dict(period_data)
            period_data_safe["supplies"] = period_data["supplies"][:400]
            p_payload = {
                "fields": {
                    k: to_firestore_value(v) for k, v in period_data_safe.items()
                }
            }
            p_bytes = json.dumps(p_payload).encode("utf-8")
        p_kb = len(p_bytes) / 1024
        print(f"  [{idx}/{total_periodos_a_subir}] Subiendo período {pk} ({p_kb:.1f} KB)...", end="", flush=True)

        req_p = urllib.request.Request(
            period_doc_url,
            data=p_bytes,
            headers={"Content-Type": "application/json", "User-Agent": "DC-Restaurantes-Historical/1.0"},
            method="PATCH"
        )
        try:
            with urllib.request.urlopen(req_p, timeout=40) as resp:
                if resp.status in [200, 204]:
                    meses_exitosos += 1
                    print(" [Firebase OK]", end="", flush=True)
                    # Sincronizar compras masivas, almuerzos y mermas a Netcup VPS
                    if "historico_compras" in locals() and pk in historico_compras:
                        netcup_url = config.get("sincronizacion", {}).get("netcup_api_url", "https://restodata.dcasesoriaslatam.com")
                        h_data = historico_compras[pk]
                        subir_compras_a_netcup(
                            netcup_url, empresa_id, pk,
                            h_data["suppliers"], h_data["supplies"],
                            h_data.get("staffLunch"), h_data.get("waste")
                        )
                    print("")
        except urllib.error.HTTPError as e:
            err_msg = e.read().decode("utf-8", errors="replace")
            print(f" [FALLO HTTP {e.code}: {err_msg[:120]}]")
        except Exception as e:
            print(f" [FALLO: {e}]")

    # Finalmente, actualizar businessData con el último período activo y los metadatos de sincronización
    print("  -> Actualizando panel principal (businessData y selectedPeriod)...", end="", flush=True)
    active_period_safe = dict(active_period)
    if "supplies" in active_period_safe and len(active_period_safe.get("supplies", [])) > 300:
        active_period_safe["supplies"] = active_period_safe["supplies"][:300]

    header_payload = {
        "fields": {
            "businessData": to_firestore_value(active_period_safe),
            "selectedPeriod": {"stringValue": ultimo_periodo},
            "_syncedAt": {"integerValue": str(now_ts)},
            "_updatedAt": {"integerValue": str(now_ts)},
            "periods": {"mapValue": {"fields": {}}}
        }
    }
    h_bytes = json.dumps(header_payload).encode("utf-8")
    header_url = (
        f"{doc_url}?"
        f"updateMask.fieldPaths=businessData&"
        f"updateMask.fieldPaths=selectedPeriod&"
        f"updateMask.fieldPaths=_syncedAt&"
        f"updateMask.fieldPaths=_updatedAt&"
        f"updateMask.fieldPaths=periods"
    )
    req_h = urllib.request.Request(
        header_url,
        data=h_bytes,
        headers={"Content-Type": "application/json", "User-Agent": "DC-Restaurantes-Historical/1.0"},
        method="PATCH"
    )
    try:
        with urllib.request.urlopen(req_h, timeout=40) as resp:
            if resp.status in [200, 204]:
                print(" [OK]")
    except Exception as e:
        print(f" [AVISO: {e}]")

    # Subir catálogo completo de Recetas al Recetario en Netcup VPS
    if recipes_list:
        netcup_url = config.get("sincronizacion", {}).get("netcup_api_url", "https://restodata.dcasesoriaslatam.com")
        subir_recetas_a_netcup(netcup_url, empresa_id, recipes_list)

    print("\n" + "="*70)
    print(" [EXITO TOTAL] HISTORIAL COMPLETO SINCRONIZADO CON LA NUBE!")
    print(f"  Empresa              : {nombre_rest}")
    print(f"  Meses Sincronizados  : {meses_exitosos} de {len(meses)} período(s)")
    print(f"  Facturación Total    : ${total_general:,.0f} COP")
    print(f"  Plataforma Web       : https://dcasesorias-col.web.app")
    print("="*70 + "\n")


if __name__ == "__main__":
    sincronizar_historial_completo()
