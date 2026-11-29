import asyncio
import json
from server.database import collection ,collectionTotal
from bson import regex
from datetime import datetime, timedelta, timezone
from fastapi_pagination.ext.motor import paginate
from typing import Dict, List, Optional, Any
import mysql.connector

def bd_oficial(imei="",periodo=""):
    per_actual = datetime.now().year
    bd_ok ="STARCOOL_OFICIAL_"+str(per_actual)
    #if imei!=""and periodo!="" :
    if imei!="" :
        bd_ok = str(imei)+"_"+bd_ok
    return bd_ok


def bd_gene(imei):
    fet =datetime.now()
    #part = fet.strftime('%d_%m_%Y')
    part = fet.strftime('_%m_%Y')
    colect ="S_"+imei+part
    return colect
 
async def Guardar_Datos(ztrack_data: dict) -> dict:
    #dat = ztrack_data['fecha']
    fet =datetime.now()
    
    #part = fet.strftime('%d_%m_%Y')
    #colect ="Datos_"+part
    #print(colect)
    ztrack_data['fecha'] = fet
    #print(ztrack_data)
    comando ="sin comandos pendientes"
    Hay_dispositivo=""
    #COLECCION ESPECIFICA PARA DISPOSITIVO
    data_collection = collection(bd_gene(ztrack_data['i']))
    #COLECCION PARA TODOS LOS DISPOSITIVOS
    dispositivos_collection = collection(bd_gene('dispositivos'))
    #COLECCION ESPECIFICA PARA EL CONTROL
    control_collection = collection(bd_gene("control"))
    #AQUI SE GUARDA LA TRAMA 

    notificacion = await data_collection.insert_one(ztrack_data)

    new_notificacion = await data_collection.find_one({"_id": notificacion.inserted_id},{"_id":0})
    #Verificar que exista el dispositivo en el registro
    dispositivo_encontrado = await dispositivos_collection.find_one({"imei": ztrack_data['i'],"estado":1},{"_id":0})
    
    if dispositivo_encontrado is not None:
        try:
            Hay_dispositivo= dispositivo_encontrado['imei'] 
            print("Elemento encontrado")
        except ValueError:
            print("NO SE ENCONTRO CONTROL")
    verificar_dispositivo = await dispositivos_collection.update_one({"imei": ztrack_data['i'],"estado":1},{"$set":{"ultimo_dato":fet}}) if Hay_dispositivo else await dispositivos_collection.insert_one({"imei":ztrack_data['i'],"estado":1,"fecha":fet ,"tipo":"generador"})
    control_encontrado =    await control_collection.find_one({"imei": ztrack_data['i'],"estado":1},{"_id":0})
    #if control_encontrado['comando'] :
    if control_encontrado :
        veces_control = control_encontrado['estado']-1 if control_encontrado['comando'] else 0
        comando = control_encontrado['comando']
        actualizar_comando = await control_collection.update_one({"imei": ztrack_data['i'],"estado":1},{"$set":{"estado": veces_control,"status":2,"fecha_ejecucion":fet}})
    return comando

async def retrieve_datos(imei: str):
    notificacions = []
    data_collection = collection(bd_gene(imei))
    async for notificacion in data_collection.find({"estado":1},{"_id":0}):
        #print(notificacion)
        notificacions.append(notificacion)
    return notificacions

async def retrieve_datos_e():
    notificacions = []
    data_collection = collection(bd_gene())
    async for notificacion in data_collection.find({"estado":1},{"_id":0}):
        #print(notificacion)
        notificacions.append(notificacion)
    return notificacions


GMT5 = timezone(timedelta(hours=-5))

_CAMPOS_ULTIMO_ESTADO = [
    "temp_supply_1", "return_air", "evaporation_coil", "condensation_coil", "compress_coil_1",
    "co2_reading", "o2_reading", "cargo_1_temp", "cargo_2_temp", "cargo_3_temp", "cargo_4_temp",
    "power_kwh", "numero_alarma", "sp_ethyleno", "set_point_o2", "set_point_co2",
    "power_state", "capacity_load", "telemetria_id", "created_at", "longitud", "latitud", "set_point",
]


def _ahora_gmt5() -> datetime:
    return datetime.now(GMT5)


def _fecha_ultima_como_gmt5(fecha_ultima: Optional[datetime]) -> Optional[datetime]:
    """Interpreta la fecha almacenada (naive) como GMT-5 para comparar con ahora en GMT-5."""
    if fecha_ultima is None:
        return None
    if fecha_ultima.tzinfo is not None:
        return fecha_ultima
    return fecha_ultima.replace(tzinfo=GMT5)


def _calcular_estado_conexion(fecha_ultima: Optional[datetime]) -> str:
    """online <= 30 min, wait 30 min - 24 h, offline > 24 h. Fechas en GMT-5."""
    fecha_gmt5 = _fecha_ultima_como_gmt5(fecha_ultima)
    if fecha_gmt5 is None:
        return "offline"
    ahora = _ahora_gmt5()
    delta = ahora - fecha_gmt5
    minutos = delta.total_seconds() / 60
    if minutos <= 30:
        return "online"
    if minutos <= 24 * 60:
        return "wait"
    return "offline"


def _calcular_en_defrost(set_point: Any, temp_supply_1: Any, return_air: Any, evaporation_coil: Any) -> bool:
    try:
        sp = float(set_point)
        ts = float(temp_supply_1)
        ra = float(return_air)
        ec = float(evaporation_coil)
        return sp <= ts <= ra <= ec
    except (ValueError, TypeError):
        return False


def _calcular_en_rango(val: Any, set_point_val: Any, margen: float = 5.0) -> bool:
    try:
        v = float(val)
        sp = float(set_point_val)
        return abs(v - sp) <= margen
    except (ValueError, TypeError):
        return False


def _iso_naive(v: Any) -> Any:
    if isinstance(v, datetime):
        if v.tzinfo is not None:
            # conservar wall-clock naive (GMT-5 de negocio); no convertir a UTC
            return v.replace(tzinfo=None).isoformat()
        return v.isoformat()
    return v


def _filtrar_campos_elementales(doc: Dict[str, Any]) -> Dict[str, Any]:
    """view=compact: solo las 23 claves históricas de flota."""
    out = {}
    for k in _CAMPOS_ULTIMO_ESTADO:
        out[k] = _iso_naive(doc.get(k))
    return out


def _homologar_ultimo_dato(doc: Optional[Dict[str, Any]], imei: str) -> Dict[str, Any]:
    """
    Documento oficial completo para view=full / histórico.
    - Normaliza fechas a ISO naive
    - Cruza alarm_present <-> numero_alarma
    - Asegura imei (y codigo_unidad/modelo si ya existen en Mongo)
    """
    if not doc:
        out = {k: None for k in _CAMPOS_ULTIMO_ESTADO}
        out["imei"] = imei
        out["alarm_present"] = None
        out["numero_alarma"] = None
        return out

    out: Dict[str, Any] = {}
    for k, v in doc.items():
        if k in ("_id", "lecturas_erradas"):
            continue
        out[k] = _iso_naive(v)

    out["imei"] = out.get("imei") or imei

    # alarmas: ambos deben existir; si solo hay uno, copiar
    ap = out.get("alarm_present")
    na = out.get("numero_alarma")
    if ap is None and na is not None:
        out["alarm_present"] = na
    elif na is None and ap is not None:
        out["numero_alarma"] = ap
    else:
        # asegurar claves presentes aunque sean null
        if "alarm_present" not in out:
            out["alarm_present"] = None
        if "numero_alarma" not in out:
            out["numero_alarma"] = None

    # identidad: no inventar codigo_unidad/modelo; solo garantizar clave imei
    if "modelo" in doc and "modelo" not in out:
        out["modelo"] = doc.get("modelo")
    if "codigo_unidad" in doc and "codigo_unidad" not in out:
        out["codigo_unidad"] = doc.get("codigo_unidad")

    return out


async def _cargar_ultimo_oficial(imei: str) -> Optional[Dict[str, Any]]:
    coll_oficial = collection(bd_oficial(imei))
    return await coll_oficial.find_one({}, {"_id": 0}, sort=[("_id", -1)])


async def _armar_dispositivo(imei: str, view: str, ahora_gmt5: datetime) -> Dict[str, Any]:
    ultimo = await _cargar_ultimo_oficial(imei)
    fecha_ultima: Optional[datetime] = ultimo.get("created_at") if ultimo else None
    if isinstance(fecha_ultima, str):
        try:
            fecha_ultima = datetime.fromisoformat(fecha_ultima)
        except ValueError:
            fecha_ultima = None

    fecha_gmt5 = _fecha_ultima_como_gmt5(fecha_ultima)
    estado_conexion = _calcular_estado_conexion(fecha_ultima)

    if fecha_gmt5 is not None and fecha_ultima is not None:
        minutos_desde = (ahora_gmt5 - fecha_gmt5).total_seconds() / 60
        ultima_actualizacion = _iso_naive(fecha_ultima)
    else:
        minutos_desde = None
        ultima_actualizacion = None

    if ultimo:
        if view == "compact":
            dato = _filtrar_campos_elementales(ultimo)
            if dato.get("created_at") is None and fecha_ultima:
                dato["created_at"] = _iso_naive(fecha_ultima)
        else:
            dato = _homologar_ultimo_dato(ultimo, imei)

        power_state = ultimo.get("power_state")
        power_state_texto = "on" if power_state == 1 else "off"
        en_rango = _calcular_en_rango(ultimo.get("return_air"), ultimo.get("set_point"))
        en_defrost = _calcular_en_defrost(
            ultimo.get("set_point"),
            ultimo.get("temp_supply_1"),
            ultimo.get("return_air"),
            ultimo.get("evaporation_coil"),
        )
    else:
        if view == "compact":
            dato = {k: None for k in _CAMPOS_ULTIMO_ESTADO}
        else:
            dato = _homologar_ultimo_dato(None, imei)
        power_state_texto = None
        en_rango = None
        en_defrost = None

    return {
        "imei": imei,
        "estado_conexion": estado_conexion,
        "ultima_actualizacion": ultima_actualizacion,
        "minutos_desde_ultimo_dato": round(minutos_desde, 1) if minutos_desde is not None else None,
        "power_state_texto": power_state_texto,
        "en_rango": en_rango,
        "en_defrost": en_defrost,
        "ultimo_dato": dato,
    }


async def ultimo_estado_dispositivos_starcool(view: str = "full") -> Dict[str, Any]:
    """
    Flota StarCool. view=full (default): ultimo_dato = documento oficial completo
    (mismo set que buscar_datos_oficiales). view=compact: 23 claves históricas.
    """
    view_norm = (view or "full").strip().lower()
    if view_norm not in ("full", "compact"):
        view_norm = "full"

    data_proceso_actual = collection(bd_gene("dispositivos"))
    ahora_gmt5 = _ahora_gmt5()
    imeis: List[str] = []
    async for notificacion in data_proceso_actual.find(
        {"estado": 1}, {"_id": 0, "imei": 1}
    ):
        imei = notificacion.get("imei")
        if imei:
            imeis.append(str(imei))

    if imeis:
        dispositivos = await asyncio.gather(
            *[_armar_dispositivo(imei, view_norm, ahora_gmt5) for imei in imeis]
        )
        dispositivos = list(dispositivos)
    else:
        dispositivos = []

    online = sum(1 for d in dispositivos if d["estado_conexion"] == "online")
    wait = sum(1 for d in dispositivos if d["estado_conexion"] == "wait")
    offline = sum(1 for d in dispositivos if d["estado_conexion"] == "offline")
    en_defrost_count = sum(1 for d in dispositivos if d.get("en_defrost") is True)
    power_on_count = sum(1 for d in dispositivos if d.get("power_state_texto") == "on")
    power_off_count = sum(1 for d in dispositivos if d.get("power_state_texto") == "off")

    return {
        "resumen": {
            "total_dispositivos": len(dispositivos),
            "online": online,
            "wait": wait,
            "offline": offline,
            "en_defrost": en_defrost_count,
            "power_on": power_on_count,
            "power_off": power_off_count,
            "zona_horaria": "GMT-5",
            "view": view_norm,
        },
        "dispositivos": dispositivos,
    }


async def buscar_datos_oficiales(imei: str, fecha_inicial: str, fecha_final: str):
    """Histórico oficial; cada fila homologada (alarmas, imei, codigo_unidad si existe)."""
    formato = "%Y-%m-%d_%H-%M-%S"
    if fecha_inicial is None:
        fecha_inicial = datetime.now(GMT5) - timedelta(hours=12)
    else:
        try:
            fecha_inicial = datetime.strptime(fecha_inicial, formato)
        except ValueError:
            return "Formato de fecha inválido"
    if fecha_final is None:
        fecha_final = datetime.now(GMT5)
    else:
        try:
            fecha_final = datetime.strptime(fecha_final, formato)
        except ValueError:
            return "Formato de fecha inválido"

    # comparar naive GMT-5 wall-clock contra created_at naive en Mongo
    if getattr(fecha_inicial, "tzinfo", None) is not None:
        fecha_inicial = fecha_inicial.replace(tzinfo=None)
    if getattr(fecha_final, "tzinfo", None) is not None:
        fecha_final = fecha_final.replace(tzinfo=None)

    coll_oficial = collection(bd_oficial(imei))
    res = []
    total_datos = await coll_oficial.count_documents(
        {"created_at": {"$gte": fecha_inicial, "$lte": fecha_final}}
    )
    if total_datos > 0:
        async for dato in coll_oficial.find(
            {"created_at": {"$gte": fecha_inicial, "$lte": fecha_final}},
            {"_id": 0, "lecturas_erradas": 0},
        ).sort([("created_at", -1)]):
            res.append(_homologar_ultimo_dato(dato, imei))
    else:
        return "No hay datos entre las fechas"

    return {
        "imei": imei,
        "fecha_inicial": fecha_inicial.isoformat()
        if isinstance(fecha_inicial, datetime)
        else fecha_inicial,
        "fecha_final": fecha_final.isoformat()
        if isinstance(fecha_final, datetime)
        else fecha_final,
        "total_datos": total_datos,
        "datos": res,
    }
