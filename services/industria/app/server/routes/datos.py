from fastapi import APIRouter, Body, Query
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse

#aqui pedimos las funciones que incluyen nuestro CRUD
from server.funciones.datos import (
    Guardar_Datos,
    retrieve_datos,
    #validar_comando,
    retrieve_datos_unico,
    listar_dispositivos,
    obtener_ultimo_estado,
    consultar_recientes,
    consultar_rango,
)
from server.funciones.fechas import FechaInvalida, validar_rango
#Aqui importamos el modelo necesario para la clase 
from server.models.datos import (
    ErrorResponseModel,
    ResponseModel,
    ResponseConsulta,
    DatosSchema,
)
router = APIRouter()


def _error_parametros(exc: FechaInvalida):
    return JSONResponse(
        status_code=400,
        content=ErrorResponseModel(str(exc), 400, "Parametros invalidos"),
    )

@router.post("/", response_description="Datos agregados a la base de datos.")
async def add_data(datos: DatosSchema = Body(...)):
    datos = jsonable_encoder(datos)   
    new_notificacion = await Guardar_Datos(datos)
    print(new_notificacion)
    text = "todo esta bien,todo esta bien,todo esta bien no tengo idea de lo que estoy haciendo"
    text =text +" Hay veces que pienso que tomar una cerveza es pecado , por lo que me todo dos para estar seguro de pecar bien :) 123"
    text = "Trama_Readout(int TipoTrama)"
    text = "Trama_Readout(5)"
    #return text 
    return new_notificacion
    #return ResponseModel(new_notificacion, "ok")

@router.get("/dispositivos", response_description="Equipos conectados y su ultimo estado")
async def get_dispositivos():
    equipos = await listar_dispositivos()
    if equipos:
        return ResponseModel(equipos, "Equipos conectados recuperados.")
    return ResponseModel(equipos, "Lista vacía devuelta")

@router.get("/estado/{imei}", response_description="Ultimo estado de un IMEI")
async def get_estado(imei: str):
    try:
        registro = await obtener_ultimo_estado(imei)
    except FechaInvalida as exc:
        return _error_parametros(exc)
    if registro:
        return ResponseModel(registro, "Ultimo estado del equipo.")
    return ResponseModel(registro, "Equipo sin lecturas")

@router.get("/reciente/{imei}", response_description="Ultimas 12 horas o ultimos 100 datos")
async def get_reciente(imei: str):
    try:
        lecturas, criterio = await consultar_recientes(imei)
    except FechaInvalida as exc:
        return _error_parametros(exc)
    if criterio == "12h":
        return ResponseConsulta(
            lecturas,
            "Lecturas de las ultimas 12 horas.",
            criterio="12h",
            total=len(lecturas),
        )
    return ResponseConsulta(
        lecturas,
        "Sin lecturas en las ultimas 12 horas. Se devuelven los ultimos 100 datos.",
        criterio="100",
        total=len(lecturas),
    )

@router.get("/rango/{imei}", response_description="Lecturas por rango de fecha_recepcion")
async def get_rango(
    imei: str,
    desde: str = Query(..., description="Inicio: ISO, YYYY-MM-DD o YYYY/MM/DD HH:MM:SS"),
    hasta: str = Query(..., description="Fin: ISO, YYYY-MM-DD o YYYY/MM/DD HH:MM:SS"),
    limite: int | None = Query(None, description="Tope de lecturas, entre 1 y 2000"),
):
    try:
        inicio, fin, tope = validar_rango(desde, hasta, limite)
        lecturas = await consultar_rango(imei, inicio, fin, tope)
    except FechaInvalida as exc:
        return _error_parametros(exc)
    return ResponseConsulta(
        lecturas,
        "Lecturas en el rango de fecha de recepcion.",
        desde=inicio.isoformat(sep=" "),
        hasta=fin.isoformat(sep=" "),
        total=len(lecturas),
        limite=tope,
    )

@router.get("/{imei}", response_description="Datos recuperados")
async def get_notificacions(imei:str):
    notificacions = await retrieve_datos(imei)
    if notificacions:
        return ResponseModel(notificacions, "Datos  recuperados exitosamente.")
    return ResponseModel(notificacions, "Lista vacía devuelta")

@router.get("/Live/{imei}", response_description="Datos recuperados")
async def get_notificacions_live(imei:str):
    try:
        notificacions = await retrieve_datos_unico(imei)
    except FechaInvalida as exc:
        return _error_parametros(exc)
    if notificacions:
        return ResponseModel(notificacions, "Datos  recuperados exitosamente.")
    return ResponseModel(notificacions, "Lista vacía devuelta")

@router.get("/validarComando/", response_description="Datos recuperados")
async def validar_comando_ok():
    notificacions = await validar_comando()
    if notificacions:
        return ResponseModel(notificacions, "Datos  recuperados exitosamente.")
    return ResponseModel(notificacions, "Lista vacía devuelta")

