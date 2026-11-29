from typing import Optional

from fastapi import APIRouter, Body, Query
from fastapi.encoders import jsonable_encoder

from server.funciones.starcool import (
    Guardar_Datos,
    retrieve_datos,
    ultimo_estado_dispositivos_starcool,
    buscar_datos_oficiales,
)
from server.models.starcool import (
    ErrorResponseModel,
    ResponseModel,
    StarcoolSchema,
)

router = APIRouter()


@router.post("/", response_description="Datos agregados a la base de datos.")
async def add_data(datos: StarcoolSchema = Body(...)):
    datos = jsonable_encoder(datos)
    new_notificacion = await Guardar_Datos(datos)
    return new_notificacion


async def _flota_response(view: Optional[str]):
    data = await ultimo_estado_dispositivos_starcool(view=view or "full")
    return ResponseModel(data, "Último estado por dispositivo recuperado correctamente.")


_VIEW_Q = Query(
    "full",
    description="full=documento oficial completo; compact=23 claves históricas",
)


# Rutas fijas ANTES de /{imei} (con y sin slash) para que no las capture el path param.
@router.get(
    "/ultimo_estado_dispositivos/",
    response_description="Resumen y último estado por dispositivo para tabla.",
)
@router.get(
    "/ultimo_estado_dispositivos",
    response_description="Resumen y último estado por dispositivo para tabla.",
    include_in_schema=False,
)
async def ultimo_estado_dispositivos_ok(view: Optional[str] = _VIEW_Q):
    """
    Flota StarCool (contrato para_9112 / homologación ZTRACK).
    Default view=full: ultimo_dato = mismo documento que buscar_datos_oficiales.
    """
    return await _flota_response(view)


@router.get(
    "/dispositivos/",
    response_description="Alias de ultimo_estado_dispositivos (contrato :9051).",
)
@router.get(
    "/dispositivos",
    response_description="Alias de ultimo_estado_dispositivos (contrato :9051).",
    include_in_schema=False,
)
async def dispositivos_alias(view: Optional[str] = _VIEW_Q):
    return await _flota_response(view)


@router.get(
    "/buscar_datos_oficiales/{imei}",
    response_description="Histórico oficial por IMEI",
)
async def buscar_datos_oficiales_ok(
    imei: str,
    fecha_inicial: str = None,
    fecha_final: str = None,
):
    data = await buscar_datos_oficiales(imei, fecha_inicial, fecha_final)
    return ResponseModel(data, "Datos oficiales recuperados correctamente.")


@router.get("/{imei}", response_description="Datos recuperados")
async def get_notificacions(imei: str):
    notificacions = await retrieve_datos(imei)
    if notificacions:
        return ResponseModel(notificacions, "Datos  recuperados exitosamente.")
    return ResponseModel(notificacions, "Lista vacía devuelta")
