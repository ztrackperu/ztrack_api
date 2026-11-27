import unittest
from datetime import datetime, timedelta

from server.funciones.fechas import (
    DEFAULT_LIMITE_RANGO,
    FALLBACK_ULTIMOS,
    FechaInvalida,
    VENTANA_HORAS,
    colecciones_entre,
    parse_fecha,
    plan_rango,
    plan_ultimos,
    plan_ventana,
    recolectar,
    validar_imei,
    validar_rango,
)


IMEI = "860262050303481"


class FechasTest(unittest.TestCase):
    def test_formatos_aceptados(self):
        self.assertEqual(
            parse_fecha("2024/05/21 15:51:34"),
            datetime(2024, 5, 21, 15, 51, 34),
        )
        self.assertEqual(
            parse_fecha("2024-05-21T15:51:34Z"),
            datetime(2024, 5, 21, 15, 51, 34),
        )
        self.assertEqual(
            parse_fecha("2024-05-21T15:51:34-05:00"),
            datetime(2024, 5, 21, 15, 51, 34),
        )
        self.assertEqual(parse_fecha("2024-05-21"), datetime(2024, 5, 21, 0, 0, 0))
        self.assertEqual(
            parse_fecha("2024/05/21", fin_de_dia=True),
            datetime(2024, 5, 21, 23, 59, 59),
        )

    def test_fechas_rechazadas(self):
        for valor in ("", "ayer", "2024-13-01", "21-05-2024", "2024/05/21 25:00:00"):
            with self.assertRaises(FechaInvalida):
                parse_fecha(valor)

    def test_rango_mismo_dia_y_orden(self):
        inicio, fin, tope = validar_rango("2026-10-20", "2026-10-20", None)
        self.assertEqual(inicio, datetime(2026, 10, 20, 0, 0, 0))
        self.assertEqual(fin, datetime(2026, 10, 20, 23, 59, 59))
        self.assertEqual(tope, DEFAULT_LIMITE_RANGO)
        with self.assertRaises(FechaInvalida):
            validar_rango("2026-10-21 00:00:00", "2026-10-20 23:00:00")

    def test_rango_maximo(self):
        inicio, fin, _tope = validar_rango("2024-01-01", "2025-01-01")
        self.assertEqual((fin.date() - inicio.date()).days, 366)
        with self.assertRaises(FechaInvalida):
            validar_rango("2024-01-01", "2025-01-02")
        with self.assertRaises(FechaInvalida):
            validar_rango("2026-10-01", "2026-10-02", 0)
        with self.assertRaises(FechaInvalida):
            validar_rango("2026-10-01", "2026-10-02", 2001)

    def test_imei(self):
        self.assertEqual(validar_imei(" 860262050303481 "), IMEI)
        for valor in ("", "123", "../etc", "8602-6205", "x" * 21):
            with self.assertRaises(FechaInvalida):
                validar_imei(valor)

    def test_ventana_cruza_mes_y_consulta_el_mas_nuevo_primero(self):
        ahora = datetime(2026, 11, 1, 3, 0, 0)
        plan = plan_ventana(IMEI, ahora)
        self.assertEqual(plan["inicio"], ahora - timedelta(hours=VENTANA_HORAS))
        self.assertEqual(
            plan["colecciones"],
            [f"D_{IMEI}_11_2026", f"D_{IMEI}_10_2026"],
        )
        self.assertEqual(plan["filtro"]["estado"], 1)
        self.assertEqual(plan["filtro"]["fecha_recepcion"]["$gte"], plan["inicio"])
        self.assertEqual(plan["filtro"]["fecha_recepcion"]["$lte"], ahora)

    def test_rango_cruza_ano_sin_meses_de_mas(self):
        inicio = datetime(2025, 12, 15, 8, 0, 0)
        fin = datetime(2026, 1, 2, 18, 0, 0)
        self.assertEqual(
            colecciones_entre("ABC12345", inicio, fin),
            ["D_ABC12345_12_2025", "D_ABC12345_01_2026"],
        )
        self.assertEqual(
            plan_rango("ABC12345", inicio, fin)["colecciones"],
            ["D_ABC12345_01_2026", "D_ABC12345_12_2025"],
        )
        self.assertEqual(
            colecciones_entre(IMEI, datetime(2026, 5, 2), datetime(2026, 5, 20)),
            [f"D_{IMEI}_05_2026"],
        )

    def test_ultimos_empiezan_por_el_mes_actual(self):
        nombres = plan_ultimos(IMEI, datetime(2026, 3, 4, 12, 0, 0), meses=3)
        self.assertEqual(
            nombres,
            [f"D_{IMEI}_03_2026", f"D_{IMEI}_02_2026", f"D_{IMEI}_01_2026"],
        )
        self.assertEqual(FALLBACK_ULTIMOS, 100)


class RecolectarTest(unittest.IsolatedAsyncioTestCase):
    async def test_se_detiene_al_llenar_el_limite(self):
        llamadas = []

        async def leer(nombre, filtro, faltan):
            llamadas.append((nombre, faltan, filtro))
            return [{"coleccion": nombre}] * min(faltan, 3)

        datos = await recolectar(["mes_nuevo", "mes_medio", "mes_viejo"], leer, {"estado": 1}, 4)
        self.assertEqual(len(datos), 4)
        self.assertEqual([item[0] for item in llamadas], ["mes_nuevo", "mes_medio"])

    async def test_no_pide_mas_documentos_que_el_limite(self):
        async def leer(nombre, _filtro, faltan):
            return [{"n": i} for i in range(faltan + 5)]

        datos = await recolectar(["solo"], leer, {}, 2)
        self.assertEqual(len(datos), 2)


if __name__ == "__main__":
    unittest.main()
