import json
import os
import unittest
from datetime import datetime, timedelta

os.environ.setdefault("MONGO_DETAILS", "mongodb://127.0.0.1:27017")
os.environ.setdefault("BD_DETAILS", "ztrack_test")

import server.funciones.datos as datos
from server.app import app
from server.funciones.fechas import FechaInvalida
from server.routes.datos import get_rango, get_reciente


IMEI = "860262050303481"


def _match(doc, filtro):
    for clave, esperado in (filtro or {}).items():
        if clave == "fecha_recepcion" and isinstance(esperado, dict):
            valor = doc.get("fecha_recepcion")
            if not isinstance(valor, datetime):
                return False
            if "$gte" in esperado and valor < esperado["$gte"]:
                return False
            if "$lte" in esperado and valor > esperado["$lte"]:
                return False
        elif doc.get(clave) != esperado:
            return False
    return True


def _project(doc, projection):
    copia = dict(doc)
    if projection and projection.get("_id") == 0:
        copia.pop("_id", None)
    return copia


def _aplicar(doc, update, insertando):
    for clave, valor in update.get("$set", {}).items():
        doc[clave] = valor
    if insertando:
        for clave, valor in update.get("$setOnInsert", {}).items():
            doc[clave] = valor


class _Cursor:
    def __init__(self, docs):
        self.docs = list(docs)

    def sort(self, clave, direccion):
        self.docs.sort(key=lambda doc: doc.get(clave) or datetime.min, reverse=direccion < 0)
        return self

    def limit(self, cantidad):
        self.docs = self.docs[:cantidad]
        return self

    def __aiter__(self):
        self._indice = 0
        return self

    async def __anext__(self):
        if self._indice >= len(self.docs):
            raise StopAsyncIteration
        doc = self.docs[self._indice]
        self._indice += 1
        return doc


class _Resultado:
    def __init__(self, inserted_id):
        self.inserted_id = inserted_id


class _Coleccion:
    def __init__(self, nombre):
        self.nombre = nombre
        self.docs = []
        self.finds = 0
        self.indices = []

    async def create_index(self, keys, name=None, **_kwargs):
        self.indices.append(name or keys)

    async def insert_one(self, doc):
        doc["_id"] = f"{self.nombre}-{len(self.docs)}"
        self.docs.append(dict(doc))
        return _Resultado(doc["_id"])

    async def find_one(self, filtro, projection=None):
        for doc in self.docs:
            if _match(doc, filtro):
                return _project(doc, projection)
        return None

    async def update_one(self, filtro, update, upsert=False):
        for doc in self.docs:
            if _match(doc, filtro):
                _aplicar(doc, update, False)
                return
        if upsert:
            nuevo = {}
            _aplicar(nuevo, update, True)
            self.docs.append(nuevo)

    def find(self, filtro, projection=None):
        self.finds += 1
        coincidencias = [_project(doc, projection) for doc in self.docs if _match(doc, filtro)]
        return _Cursor(coincidencias)


class _Base:
    def __init__(self, almacen):
        self.almacen = almacen
        self.listados = 0

    async def list_collection_names(self):
        self.listados += 1
        return list(self.almacen.keys())


class _Almacen:
    def __init__(self):
        self.colecciones = {}
        self.base = _Base(self.colecciones)

    def collection(self, nombre):
        if nombre not in self.colecciones:
            self.colecciones[nombre] = _Coleccion(nombre)
        return self.colecciones[nombre]


class ConsultasTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.almacen = _Almacen()
        self._collection = datos.collection
        self._database = datos.database
        datos.collection = self.almacen.collection
        datos.database = self.almacen.base
        datos._indices_lectura.clear()
        datos._indice_dispositivos = False

    def tearDown(self):
        datos.collection = self._collection
        datos.database = self._database
        datos._indices_lectura.clear()
        datos._indice_dispositivos = False

    def _sembrar(self, nombre, lecturas):
        coleccion = self.almacen.collection(nombre)
        for lectura in lecturas:
            copia = dict(lectura)
            copia.setdefault("_id", f"{nombre}-{len(coleccion.docs)}")
            coleccion.docs.append(copia)
        return coleccion

    async def test_guardar_registra_ultimo_estado_e_indice(self):
        momento = datetime(2026, 10, 20, 15, 51, 34)
        original_now = datos.datetime

        class _Reloj(datetime):
            @classmethod
            def now(cls, tz=None):
                return momento

        datos.datetime = _Reloj
        try:
            await datos.Guardar_Datos(
                {
                    "id": "10000009",
                    "IMEI": IMEI,
                    "time": "2026/10/20 15:51:34",
                    "humidity": 40.0,
                    "temperature": 22.5,
                    "EC": 1.2,
                    "PH": 6.4,
                    "N": 10.0,
                    "P": 4.0,
                    "K": 8.0,
                    "power": 3.95,
                    "estado": 1,
                }
            )
        finally:
            datos.datetime = original_now

        registro = self.almacen.colecciones["dispositivos"].docs[0]
        self.assertEqual(registro["imei"], IMEI)
        self.assertEqual(registro["ultimo_dato"], momento)
        self.assertEqual(registro["ultimo_estado"]["temperature"], 22.5)
        self.assertNotIn("_id", registro["ultimo_estado"])
        lectura = self.almacen.colecciones[f"D_{IMEI}_10_2026"]
        self.assertIn("estado_fecha_recepcion", lectura.indices)
        self.assertIn("imei_unico", self.almacen.colecciones["dispositivos"].indices)

    async def test_reciente_devuelve_solo_la_ventana_de_12_horas(self):
        ahora = datetime(2026, 10, 20, 18, 0, 0)
        self._sembrar(
            f"D_{IMEI}_10_2026",
            [
                {"estado": 1, "fecha_recepcion": ahora - timedelta(hours=2), "temperature": 21},
                {"estado": 1, "fecha_recepcion": ahora - timedelta(hours=30), "temperature": 10},
                {"estado": 0, "fecha_recepcion": ahora - timedelta(hours=1), "temperature": 99},
            ],
        )
        lecturas, criterio = await datos.consultar_recientes(IMEI, ahora)
        self.assertEqual(criterio, "12h")
        self.assertEqual([item["temperature"] for item in lecturas], [21])
        self.assertEqual(self.almacen.base.listados, 0)

    async def test_sin_ventana_devuelve_ultimos_100_de_meses_existentes(self):
        ahora = datetime(2026, 11, 1, 3, 0, 0)
        recientes = [
            {"estado": 1, "fecha_recepcion": ahora - timedelta(days=2, hours=i), "temperature": i}
            for i in range(3)
        ]
        self._sembrar(f"D_{IMEI}_10_2026", recientes)
        lecturas, criterio = await datos.consultar_recientes(IMEI, ahora)
        self.assertEqual(criterio, "100")
        self.assertEqual(len(lecturas), 3)
        self.assertEqual(lecturas[0]["temperature"], 0)
        self.assertNotIn(f"D_{IMEI}_09_2026", self.almacen.colecciones)

    async def test_rango_no_abre_el_mes_siguiente_si_ya_lleno_el_limite(self):
        noviembre = f"D_{IMEI}_11_2026"
        octubre = f"D_{IMEI}_10_2026"
        self._sembrar(
            noviembre,
            [
                {"estado": 1, "fecha_recepcion": datetime(2026, 11, 2, 10, i), "temperature": i}
                for i in range(5)
            ],
        )
        self._sembrar(
            octubre,
            [{"estado": 1, "fecha_recepcion": datetime(2026, 10, 20, 8, 0), "temperature": 7}],
        )
        lecturas = await datos.consultar_rango(
            IMEI,
            datetime(2026, 10, 1),
            datetime(2026, 11, 30, 23, 59, 59),
            2,
        )
        self.assertEqual(len(lecturas), 2)
        self.assertEqual(self.almacen.colecciones[octubre].finds, 0)
        self.assertGreaterEqual(self.almacen.colecciones[noviembre].finds, 1)

    async def test_estado_y_listado_salen_del_registro(self):
        await self.test_guardar_registra_ultimo_estado_e_indice()
        datos.collection = self.almacen.collection
        datos.database = self.almacen.base
        registro = await datos.obtener_ultimo_estado(IMEI)
        self.assertEqual(registro["ultimo_estado"]["PH"], 6.4)
        equipos = await datos.listar_dispositivos()
        self.assertEqual([item["imei"] for item in equipos], [IMEI])
        with self.assertRaises(FechaInvalida):
            await datos.consultar_rango("malo", datetime(2026, 10, 1), datetime(2026, 10, 2), 10)


class RutasTest(unittest.IsolatedAsyncioTestCase):
    def test_rutas_registradas_antes_del_comodin(self):
        rutas = [getattr(ruta, "path", "") for ruta in app.routes]
        self.assertLess(rutas.index("/Datos/dispositivos"), rutas.index("/Datos/{imei}"))
        self.assertLess(rutas.index("/Datos/estado/{imei}"), rutas.index("/Datos/{imei}"))
        self.assertLess(rutas.index("/Datos/reciente/{imei}"), rutas.index("/Datos/{imei}"))
        self.assertLess(rutas.index("/Datos/rango/{imei}"), rutas.index("/Datos/{imei}"))

    async def test_rechaza_rango_invertido_imei_y_limite(self):
        invertido = await get_rango(IMEI, "2026-10-21", "2026-10-01", None)
        self.assertEqual(invertido.status_code, 400)
        self.assertEqual(json.loads(invertido.body)["code"], 400)

        imei = await get_rango("abc", "2026-10-01", "2026-10-02", None)
        self.assertEqual(imei.status_code, 400)

        limite = await get_rango(IMEI, "2026-10-01", "2026-10-02", 5000)
        self.assertEqual(limite.status_code, 400)

        reciente = await get_reciente("abc")
        self.assertEqual(reciente.status_code, 400)


if __name__ == "__main__":
    unittest.main()
