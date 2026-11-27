import json
from server.database import collection, collectionTotal, database
from bson import regex
from datetime import datetime,timedelta
from server.funciones.fechas import (
    FALLBACK_ULTIMOS,
    LIMITE_VENTANA,
    MAX_MESES_ATRAS,
    coleccion_mes,
    plan_rango,
    plan_ultimos,
    plan_ventana,
    recolectar,
    validar_imei,
)
#from fastapi_pagination.ext.motor import paginate
#import mysql.connector

COLECCION_DISPOSITIVOS = "dispositivos"
_indices_lectura = set()
_indice_dispositivos = False


def bd_gene(imei, momento=None):
    fet = momento or datetime.now()
    return coleccion_mes(imei, fet)


async def _asegurar_indice_lectura(data_collection, nombre):
    if nombre in _indices_lectura:
        return
    await data_collection.create_index(
        [("estado", 1), ("fecha_recepcion", -1)],
        name="estado_fecha_recepcion",
    )
    _indices_lectura.add(nombre)


async def _asegurar_indice_dispositivos(dispositivos):
    global _indice_dispositivos
    if _indice_dispositivos:
        return
    await dispositivos.create_index("imei", unique=True, name="imei_unico")
    await dispositivos.create_index([("ultimo_dato", -1)], name="ultimo_dato")
    _indice_dispositivos = True


async def _registrar_dispositivo(imei, momento, lectura):
    dispositivos = collection(COLECCION_DISPOSITIVOS)
    await _asegurar_indice_dispositivos(dispositivos)
    await dispositivos.update_one(
        {"imei": imei},
        {
            "$set": {
                "imei": imei,
                "estado": 1,
                "ultimo_dato": momento,
                "ultimo_estado": lectura,
            },
            "$setOnInsert": {"fecha_alta": momento},
        },
        upsert=True,
    )


async def Guardar_Datos(ztrack_data: dict) -> dict:
    fet = datetime.now()
    ztrack_data["fecha_recepcion"] = fet
    comando = "sin comandos pendientes"
    Hay_dispositivo = ""
    imei = ztrack_data["IMEI"]
    nombre = bd_gene(imei, fet)
    data_collection = collection(nombre)
    await _asegurar_indice_lectura(data_collection, nombre)
    dispositivos_collection = collection(bd_gene("dispositivos", fet))
    notificacion = await data_collection.insert_one(ztrack_data)
    await data_collection.find_one({"_id": notificacion.inserted_id}, {"_id": 0})
    lectura = {clave: valor for clave, valor in ztrack_data.items() if clave != "_id"}
    await _registrar_dispositivo(imei, fet, lectura)
    dispositivo_encontrado = await dispositivos_collection.find_one(
        {"imei": imei, "estado": 1}, {"_id": 0}
    )

    if dispositivo_encontrado is not None:
        try:
            Hay_dispositivo = dispositivo_encontrado["imei"]
            print("Elemento encontrado")
        except ValueError:
            print("NO SE ENCONTRO CONTROL")
    if Hay_dispositivo:
        await dispositivos_collection.update_one(
            {"imei": imei, "estado": 1}, {"$set": {"ultimo_dato": fet}}
        )
    else:
        await dispositivos_collection.insert_one(
            {"imei": imei, "estado": 1, "fecha": fet, "ultimo_dato": fet}
        )

    return comando


async def _leer_coleccion(nombre, filtro, faltan):
    items = []
    cursor = (
        collection(nombre)
        .find(filtro, {"_id": 0})
        .sort("fecha_recepcion", -1)
        .limit(faltan)
    )
    async for item in cursor:
        items.append(item)
    return items


async def listar_dispositivos():
    equipos = []
    cursor = (
        collection(COLECCION_DISPOSITIVOS)
        .find({"estado": 1}, {"_id": 0})
        .sort("ultimo_dato", -1)
    )
    async for equipo in cursor:
        equipos.append(equipo)
    return equipos


async def obtener_ultimo_estado(imei: str):
    imei = validar_imei(imei)
    registro = await collection(COLECCION_DISPOSITIVOS).find_one(
        {"imei": imei, "estado": 1}, {"_id": 0}
    )
    if registro:
        return registro
    lecturas = await _ultimos_desde(imei, 1, datetime.now())
    if not lecturas:
        return None
    momento = lecturas[0].get("fecha_recepcion") or datetime.now()
    await _registrar_dispositivo(imei, momento, lecturas[0])
    return {
        "imei": imei,
        "estado": 1,
        "ultimo_dato": momento,
        "fecha_alta": momento,
        "ultimo_estado": lecturas[0],
    }


async def consultar_recientes(imei: str, ahora=None):
    imei = validar_imei(imei)
    ahora = ahora or datetime.now()
    plan = plan_ventana(imei, ahora)
    lecturas = await recolectar(
        plan["colecciones"], _leer_coleccion, plan["filtro"], LIMITE_VENTANA
    )
    if lecturas:
        return lecturas, "12h"
    lecturas = await _ultimos_desde(imei, FALLBACK_ULTIMOS, ahora)
    return lecturas, "100"


async def consultar_rango(imei: str, inicio: datetime, fin: datetime, limite: int):
    imei = validar_imei(imei)
    plan = plan_rango(imei, inicio, fin)
    return await recolectar(
        plan["colecciones"], _leer_coleccion, plan["filtro"], limite
    )


async def _ultimos_desde(imei: str, cantidad: int, ahora: datetime):
    candidatas = plan_ultimos(imei, ahora, MAX_MESES_ATRAS)
    presentes = set(await database.list_collection_names())
    existentes = [nombre for nombre in candidatas if nombre in presentes]
    return await recolectar(existentes, _leer_coleccion, {"estado": 1}, cantidad)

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


async def retrieve_datos_unico(imei: str):
    registro = await obtener_ultimo_estado(imei)
    if registro and registro.get("ultimo_estado"):
        return [registro["ultimo_estado"]]
    return []


def procesar_texto(texto):
    # Dividir el texto en partes separadas por "_"
    partes = texto.split("_") 
    # Convertir cada parte a mayúsculas para capitalizar las palabras
    partes_capitalizadas = [parte.capitalize() for parte in partes]   
    # Unir las partes con espacios en blanco
    texto_procesado = " ".join(partes_capitalizadas) 
    return texto_procesado

# import all you need from fastapi-pagination

async def config(empresa :int):
    notificacions=[]
    database =collection["config_ztrack"]
    empresa_config= database.get_collection("empresa_config")
    async for mad in empresa_config.find({"user_id":empresa},{"_id":0}):
        notificacions.append(mad)
    #se debe extraer el primir resultado
    return notificacions[0]

async def data_madurador(notificacion_data: dict) -> dict:
    #pedir la ultima conexion 
    #ultima conexion pedir mes y año 
                                                                                                                                                                         
    #construir base de datos 
    #database = client.intranet
    per = notificacion_data['ultima'].split('T')
    #ARRAY 0 represnta la fecha y 1 la hora
    periodo = per[0].split('-')
    #periodo 0 , es el año , 1 es el mes , 2 es el dia 
    #armamos la base de datos 
    bd = notificacion_data['device']+"_"+str(int(periodo[1]))+"_"+periodo[0]
    database = client[bd]
    #print(bd)
    #print("olitas")
    #print(notificacion_data['empresa'])
    #print(notificacion_data['page'])
    #print(notificacion_data['size'])
    madurador = database.get_collection("madurador")
    #notificacion_collection = collection("notificaciones")
    page=notificacion_data['page']
    limit=notificacion_data['size']
    empresa =notificacion_data['empresa']
    #esquema para consultar data 
    dataConfig =await config(empresa)
    #print(dataConfig)
    #print(dataConfig['config_data'])
    #print(dataConfig['config_graph'])
    #result = madurador.find({ "$and": [{"created_at": {"$gte": datetime.fromisoformat("2024-05-07T00:00:00.000Z")}},{"created_at": {"$lte": datetime.fromisoformat("2024-05-09T23:59:59.999Z")}}]},{"_id":0})                                
    #esquema con agregation para mayor versatilidad
    if(notificacion_data['fechaF']=="0" and notificacion_data['fechaI']=="0"):
        fechaF = datetime.fromisoformat(notificacion_data['ultima'])
        one_day = timedelta(hours=12)
        fechaI = fechaF-one_day
        #print(certeza)
        #print(certeza1)
    else : 
        fechaI=datetime.fromisoformat(notificacion_data['fechaI'])
        fechaF=datetime.fromisoformat(notificacion_data['fechaF'])
    print(fechaI)
    print(fechaF)

    pip = [
        {"$match": {
                "$and":[
                    {"created_at": {"$gte": fechaI}},
                    {"created_at": {"$lte": fechaF}}
                ]
            }
        },  
        {"$project":dataConfig['config_data']},
        {"$skip" : (page-1)*limit},
        {"$limit" : limit},  
    ]

    #recorrer array y crear varaibles para insertar
    graph = dataConfig['config_graph']
    #print("baja")
    #print(graph)
    #print("alta")
    listas = {}
    cadena =[]
    for i in range(len(graph)):
        #print(graph[i]['label'])
        nombre_lista = f"{graph[i]['label']}"
        cadena.append(graph[i]['label'])
        lab = procesar_texto(graph[i]['label'])

        listas[nombre_lista] = {
            "data":[],
            "config":[lab,graph[i]['hidden'],graph[i]['color'],graph[i]['tipo']]
        }

    concepto_ots = []
    async for concepto_ot in madurador.aggregate(pip):
        #print(concepto_ot)
        concepto_ots.append(concepto_ot)
        for i in range(len(graph)):
           #dataConfig['config_graph'][i].append(concepto_ot[dataConfig['config_graph'][i]])
           #primerfiltro =depurar_coincidencia(concepto_ot[dato[i]])
           #if(primerfiltro!=None):
               #aqui evaluamos si sera filtro de temperatura , porcentaje , ety-avl, area
                #pu ="oli"
           
           dato =graph
           #print(dato)
           #listas[dato[i]].append(concepto_ot[dato[i]])
           listas[dato[i]['label']]["data"].append(depurar_coincidencia(concepto_ot[dato[i]['label']]))

           #print(concepto_ot[dato[i]])s
           #dato[i].append(concepto_ot[dato[i]])
        #print(concepto_ot['return_air'])
    #print(listas)
    listasT = {"graph":listas,"table":concepto_ots,"cadena":cadena}
    #print(listasT)

    return listasT

             





