import re
from datetime import datetime, timedelta

VENTANA_HORAS = 12
FALLBACK_ULTIMOS = 100
LIMITE_VENTANA = 5000
DEFAULT_LIMITE_RANGO = 2000
MAX_LIMITE_RANGO = 2000
MAX_DIAS_RANGO = 366
MAX_MESES_ATRAS = 36

FORMATOS = (
    "%Y-%m-%dT%H:%M:%S.%f",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%d %H:%M:%S",
    "%Y/%m/%d %H:%M:%S",
    "%Y-%m-%d",
    "%Y/%m/%d",
)
FORMATOS_DIA = ("%Y-%m-%d", "%Y/%m/%d")


class FechaInvalida(ValueError):
    pass


def validar_imei(imei: str) -> str:
    if imei is None:
        raise FechaInvalida("IMEI vacio")
    texto = imei.strip()
    if len(texto) < 8 or len(texto) > 20 or not texto.isalnum():
        raise FechaInvalida("IMEI invalido: use entre 8 y 20 letras o numeros")
    return texto


def parse_fecha(valor: str, fin_de_dia: bool = False) -> datetime:
    if valor is None:
        raise FechaInvalida("Fecha vacia")
    texto = valor.strip()
    if texto.endswith("Z"):
        texto = texto[:-1]
    texto = re.sub(r"[+-]\d{2}:\d{2}$", "", texto)
    if not texto:
        raise FechaInvalida("Fecha vacia")
    for fmt in FORMATOS:
        try:
            momento = datetime.strptime(texto, fmt)
        except ValueError:
            continue
        if fin_de_dia and fmt in FORMATOS_DIA:
            return momento.replace(hour=23, minute=59, second=59)
        return momento
    raise FechaInvalida(
        "Fecha invalida. Use ISO, YYYY-MM-DD o YYYY/MM/DD HH:MM:SS"
    )


def validar_limite(limite, defecto: int, maximo: int) -> int:
    if limite is None:
        return defecto
    if isinstance(limite, bool) or not isinstance(limite, int):
        raise FechaInvalida("limite debe ser un entero")
    if limite < 1 or limite > maximo:
        raise FechaInvalida(f"limite debe estar entre 1 y {maximo}")
    return limite


def validar_rango(desde: str, hasta: str, limite=None):
    inicio = parse_fecha(desde, fin_de_dia=False)
    fin = parse_fecha(hasta, fin_de_dia=True)
    if inicio > fin:
        raise FechaInvalida("La fecha inicial es posterior a la final")
    if (fin.date() - inicio.date()).days > MAX_DIAS_RANGO:
        raise FechaInvalida(f"El rango supera {MAX_DIAS_RANGO} dias")
    tope = validar_limite(limite, DEFAULT_LIMITE_RANGO, MAX_LIMITE_RANGO)
    return inicio, fin, tope


def mes_anterior(momento: datetime) -> datetime:
    ancla = momento.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    if ancla.month == 1:
        return ancla.replace(year=ancla.year - 1, month=12)
    return ancla.replace(month=ancla.month - 1)


def coleccion_mes(imei: str, momento: datetime) -> str:
    return f"D_{imei}_{momento.strftime('%m_%Y')}"


def colecciones_entre(imei: str, inicio: datetime, fin: datetime) -> list:
    nombres = []
    cursor = inicio.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    limite = fin.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    while cursor <= limite:
        nombres.append(coleccion_mes(imei, cursor))
        if cursor.month == 12:
            cursor = cursor.replace(year=cursor.year + 1, month=1)
        else:
            cursor = cursor.replace(month=cursor.month + 1)
    return nombres


def filtro_recepcion(inicio: datetime, fin: datetime) -> dict:
    return {
        "estado": 1,
        "fecha_recepcion": {"$gte": inicio, "$lte": fin},
    }


def plan_rango(imei: str, inicio: datetime, fin: datetime) -> dict:
    return {
        "colecciones": list(reversed(colecciones_entre(imei, inicio, fin))),
        "filtro": filtro_recepcion(inicio, fin),
    }


def plan_ventana(imei: str, ahora: datetime) -> dict:
    inicio = ahora - timedelta(hours=VENTANA_HORAS)
    plan = plan_rango(imei, inicio, ahora)
    plan["inicio"] = inicio
    plan["fin"] = ahora
    return plan


def plan_ultimos(imei: str, ahora: datetime, meses: int = MAX_MESES_ATRAS) -> list:
    cursor = ahora.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    nombres = []
    for _ in range(meses):
        nombres.append(coleccion_mes(imei, cursor))
        cursor = mes_anterior(cursor)
    return nombres


async def recolectar(colecciones, leer, filtro, limite: int) -> list:
    acumulado = []
    for nombre in colecciones:
        if len(acumulado) >= limite:
            break
        faltan = limite - len(acumulado)
        lote = await leer(nombre, filtro, faltan)
        if lote:
            acumulado.extend(lote[:faltan])
    return acumulado
