"""Limpieza de tramas UDP y construcción de payloads HTTP por perfil."""

from __future__ import annotations

import json
from typing import Any


def is_numeric(s: str) -> bool:
    try:
        float(s)
        return True
    except (TypeError, ValueError):
        return False


def clean_udp_message(raw_bytes: bytes) -> str:
    """Replica la limpieza de test1.py sobre el datagrama recibido."""
    try:
        text = raw_bytes.decode("utf-8", errors="replace")
    except Exception:
        text = str(raw_bytes)

    # Compat con el formato legacy Message from Client:b'...'
    mensaje = text
    if mensaje.startswith("b'") or mensaje.startswith('b"'):
        mensaje = mensaje[2:-1] if len(mensaje) > 2 else mensaje

    mensaje = mensaje.replace("\\", "")
    mensaje = mensaje.replace("'", "")

    if "\\" in mensaje or mensaje.find("\\") != -1:
        # Sanitización legacy
        pass

    # ThermoKing 1BA2 normalización a 70 campos
    if "1BA2" in mensaje and "THERMOKING" in mensaje:
        mensaje = _normalize_thermoking(mensaje)

    if "\\" in mensaje:
        mensaje = "1B100000,15,20"

    return mensaje.strip()


def _normalize_thermoking(texto: str) -> str:
    cadena_esperada = "1BA2"
    partes = texto.split(cadena_esperada)
    if partes[0] != "":
        texto = "1BA2" + (partes[1] if len(partes) > 1 else "")
    total = texto.split(",")
    n = len(total)
    if n == 70 and total[69] == "":
        total[69] = "-1"
    if n != 70:
        if total and total[-1] == "":
            total[-1] = "-1"
        while len(total) < 70:
            total.append("-1")
    return ",".join(str(x) for x in total)


def split_fields(cleaned: str) -> list[str]:
    parts = cleaned.split(",") if cleaned else []
    while len(parts) < 5:
        parts.append("")
    return parts


def extract_prefix(fields: list[str]) -> str:
    return (fields[0] or "").strip()


def build_json(campos: list[str], datos: list[str]) -> dict | str:
    if len(datos) != len(campos):
        return "error con los arreglos ,no son de la misma longitud"
    out: dict[str, Any] = {}
    for i, campo in enumerate(campos):
        val = datos[i]
        if is_numeric(val):
            out[campo] = float(val)
        else:
            out[campo] = val
    return out


# ---- esquemas (legacy test1) ----

CAMPOS_GENSET_1B50 = (
    "1B,nombre_contenedor,horometro,engine_state,speed,eco_power,unit_mode,"
    "voltage_measure,battery_voltage,water_temp,running_frequency,fuel_level,"
    "latitud,longitud,fecha_genset,tipo,rotor_current,fiel_current,rpm,"
    "alarma_id,evento_id,modelo,set_point,temp_supply_1,return_air,reefer_conected"
).split(",")

CAMPOS_GENSET_1B19 = (
    "1B,nombre_contenedor,unit_mode,eco_power,speed,horometro,water_temp,"
    "battery_voltage,running_frequency,voltage_measure,fuel_level,evento_id,"
    "alarma_id,latitud,longitud,tipo,rotor_current,fiel_current,modelo,"
    "set_point,temp_supply_1,return_air,rpm,engine_state,fecha_genset,reefer_conected"
).split(",")

CAMPOS_REEFER = (
    "1B,tipo,nombre_contenedor,set_point,temp_supply_1,return_air,evaporation_coil,"
    "ambient_air,cargo_1_temp,cargo_2_temp,cargo_3_temp,cargo_4_temp,"
    "relative_humidity,alarm_present,alarm_number,controlling_mode,power_state,"
    "defrost_term_temp,defrost_interval,latitud,longitud"
).split(",")

CAMPOS_MAD_1B02 = (
    "B1,tipo,nombre_contenedor,set_point,temp_supply_1,temp_supply_2,return_air,"
    "evaporation_coil,condensation_coil,compress_coil_1,compress_coil_2,ambient_air,"
    "cargo_1_temp,cargo_2_temp,cargo_3_temp,cargo_4_temp,relative_humidity,avl,"
    "suction_pressure,discharge_pressure,line_voltage,line_frequency,consumption_ph_1,"
    "consumption_ph_2,consumption_ph_3,co2_reading,o2_reading,evaporator_speed,"
    "condenser_speed,power_kwh,power_trip_reading,suction_temp,discharge_temp,"
    "supply_air_temp,return_air_temp,dl_battery_temp,dl_battery_charge,power_consumption,"
    "power_consumption_avg,alarm_present,capacity_load,power_state,controlling_mode,"
    "humidity_control,humidity_set_point,fresh_air_ex_mode,fresh_air_ex_rate,"
    "fresh_air_ex_delay,set_point_o2,set_point_co2,defrost_term_temp,defrost_interval,"
    "water_cooled_conde,usda_trip,evaporator_exp_valve,suction_mod_valve,hot_gas_valve,"
    "economizer_valve,ethylene,stateProcess,stateInyection,timerOfProcess,"
    "battery_voltage,power_trip_duration,modelo,latitud,longitud,"
    "defrost_prueba,ripener_prueba"
).split(",")

CAMPOS_MAD_1B92 = (
    "B1,tipo,nombre_contenedor,set_point,temp_supply_1,temp_supply_2,return_air,"
    "evaporation_coil,condensation_coil,compress_coil_1,compress_coil_2,ambient_air,"
    "cargo_1_temp,cargo_2_temp,cargo_3_temp,cargo_4_temp,relative_humidity,avl,"
    "suction_pressure,discharge_pressure,line_voltage,line_frequency,consumption_ph_1,"
    "consumption_ph_2,consumption_ph_3,co2_reading,o2_reading,evaporator_speed,"
    "condenser_speed,power_kwh,power_trip_reading,suction_temp,discharge_temp,"
    "supply_air_temp,return_air_temp,dl_battery_temp,dl_battery_charge,power_consumption,"
    "power_consumption_avg,alarm_present,capacity_load,power_state,controlling_mode,"
    "humidity_control,humidity_set_point,fresh_air_ex_mode,fresh_air_ex_rate,"
    "fresh_air_ex_delay,set_point_o2,set_point_co2,defrost_term_temp,defrost_interval,"
    "water_cooled_conde,usda_trip,evaporator_exp_valve,suction_mod_valve,hot_gas_valve,"
    "economizer_valve,ethylene,stateProcess,stateInyection,timerOfProcess,"
    "battery_voltage,power_trip_duration,modelo,latitud,longitud,sp_ethyleno,"
    "defrost_prueba,ripener_prueba"
).split(",")

CAMPOS_MAD_1BA2 = (
    "B1,tipo,nombre_contenedor,set_point,temp_supply_1,temp_supply_2,return_air,"
    "evaporation_coil,condensation_coil,compress_coil_1,compress_coil_2,ambient_air,"
    "cargo_1_temp,cargo_2_temp,cargo_3_temp,cargo_4_temp,relative_humidity,avl,"
    "suction_pressure,discharge_pressure,line_voltage,line_frequency,consumption_ph_1,"
    "consumption_ph_2,consumption_ph_3,co2_reading,o2_reading,evaporator_speed,"
    "condenser_speed,power_kwh,power_trip_reading,suction_temp,discharge_temp,"
    "supply_air_temp,return_air_temp,dl_battery_temp,dl_battery_charge,power_consumption,"
    "power_consumption_avg,alarm_present,capacity_load,power_state,controlling_mode,"
    "humidity_control,humidity_set_point,fresh_air_ex_mode,fresh_air_ex_rate,"
    "fresh_air_ex_delay,set_point_o2,set_point_co2,defrost_term_temp,defrost_interval,"
    "water_cooled_conde,usda_trip,evaporator_exp_valve,suction_mod_valve,hot_gas_valve,"
    "economizer_valve,ethylene,stateProcess,stateInyection,timerOfProcess,"
    "battery_voltage,power_trip_duration,modelo,latitud,longitud,sp_ethyleno,"
    "horas_inyeccion,pwm_inyeccion,defrost_prueba,ripener_prueba"
).split(",")


ERROR_1BA2 = (
    "1BA2,Madurador,error,-30.00,-13.50,-3277.00,-3.10,-3.40,34.80,65.40,-3276.90,"
    "23.20,20.20,-38.50,-38.50,-38.50,91.00,0.00,3276.60,3276.60,442.00,60.00,11.00,"
    "10.80,10.20,25.40,3276.60,30.00,100.00,98676.70,8563.00,3276.60,3276.60,6540.10,"
    "6550.50,0.16,0.00,6.54,3.92,0,100.00,1,1,0,254,0,32766.00,3276.60,3276.60,"
    "3276.60,18.00,6.00,0,0,255.00,255.00,255.00,255.00,320.00,3,0,10,0.00,0.00,"
    "THERMOKING,0.00,0.00,100,-1,-1"
)


def prepare_payload(profile: str, cleaned: str, fields: list[str]) -> Any:
    """Devuelve el body JSON (dict) según el perfil de la ruta."""
    msg = cleaned

    if profile == "mirror_procede":
        return {"data": msg, "procede": 1}

    if profile == "raw_data":
        return {"data": msg}

    if profile == "viticola":
        return {"dispositivo": fields[2], "data": msg}

    if profile == "genset_1b50":
        msg = msg + "Generador,0,0,0,0,0,SG+,0,0,0,-"
        return build_json(CAMPOS_GENSET_1B50, msg.split(","))

    if profile == "genset_1b19":
        msg = msg + ",Generador,0,0,SG+,0,0,0,0,0,0,-"
        return build_json(CAMPOS_GENSET_1B19, msg.split(","))

    if profile == "reefer_1b01":
        return build_json(CAMPOS_REEFER, msg.split(","))

    if profile == "madurador_1b02":
        msg = msg + ",2,2"
        return build_json(CAMPOS_MAD_1B02, msg.split(","))

    if profile == "madurador_1b92":
        msg = msg + ",2,2"
        return build_json(CAMPOS_MAD_1B92, msg.split(","))

    if profile == "madurador_1ba2":
        if len(msg) <= 15:
            raise ValueError("error terrible en 1BA2")
        if len(fields[2]) > 14:
            msg = ERROR_1BA2
        msg = msg + ",2,2"
        return build_json(CAMPOS_MAD_1BA2, msg.split(","))

    if profile == "madurador_1bc2":
        msg = msg + ",0,0,2,2"
        return build_json(CAMPOS_MAD_1BA2, msg.split(","))

    if profile == "prueba_1b30":
        return build_json(["ID"], msg.split(","))

    if profile == "genset_parts":
        return build_json(
            ["ID", "IMEI", "partes", "crc", "fin"], msg.split(",")
        )

    if profile == "genset_parts_1b":
        return build_json(
            ["ID", "IMEI", "parte", "informacion", "crc", "fin"], msg.split(",")
        )

    if profile == "enel_1c":
        return build_json(["1B", "dato1", "dato2", "dato3"], msg.split(","))

    # fallback
    return {"data": msg}


def route_matches(route, prefix: str, fields: list[str]) -> bool:
    """Evalúa si una ruta (sqlite Row o dict) aplica a la trama."""
    r_prefix = route["prefix"]
    extra = (route["match_extra"] or "").strip()
    profile = route["profile"]

    # Mirrors globales
    if route["is_mirror"]:
        return True

    # Vitícola: lista de IDs en match_extra, cualquier prefijo
    if profile == "viticola":
        devices = [x.strip() for x in extra.split(",") if x.strip()]
        return fields[2] in devices

    # Wonderful / familias con varios prefijos en match_extra
    if r_prefix == "1CR":
        allowed = [x.strip() for x in extra.split(",") if x.strip()] or [
            "1CR",
            "1CR1",
            "1CR2",
            "1CR3",
        ]
        return prefix in allowed

    # Túnel con match en campo[2]
    if r_prefix == "TUNEL":
        if prefix != "TUNEL":
            return False
        if extra:
            return fields[2] == extra
        return True

    # Prefijo exacto
    if r_prefix == "*":
        return False  # mirrors ya cubiertos; * no-mirror no aplica genérico

    return prefix == r_prefix


def payload_ok(payload: Any) -> bool:
    if isinstance(payload, str):
        return False
    if isinstance(payload, dict) and any(
        isinstance(v, str) and v.startswith("error") for v in payload.values()
    ):
        return True  # dict válido aun con campos raros
    return isinstance(payload, (dict, list))


def to_jsonable(payload: Any) -> Any:
    if isinstance(payload, str):
        try:
            return json.loads(payload)
        except Exception:
            return {"data": payload}
    return payload
