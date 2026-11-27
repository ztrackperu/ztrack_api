# Análisis UDP — `test1.py`

> **Actualización:** el servicio operativo es el **UDP Gateway** (`run.py` + `gateway/`), con rutas en SQLite, panel en `:7111`, serial en vivo, cola/workers y reinicio. Ver `README.md`. Este documento describe el legado `test1.py`.

Servidor UDP monolítico que recibe tramas de telemetría de contenedores refrigerados, gensets, maduradores y túneles, las clasifica por prefijo y las reenvía a APIs HTTP.

---

## 1. Resumen ejecutivo

| Aspecto | Detalle |
|---------|---------|
| Archivo | `udp/test1.py` (único archivo del módulo) |
| Protocolo | UDP (`AF_INET` / `SOCK_DGRAM`) |
| Bind | `192.168.1.30:5050` |
| Buffer | 4096 bytes |
| Dependencias | `socket`, `json`, `requests`, `pymongo` (importado, no usado), `datetime`, `os` (importado, no usado), `time` (importado, uso comentado) |
| Modelo | Bucle infinito: recibir → limpiar → clasificar → POST HTTP → responder UDP |

---

## 2. Arquitectura funcional

```
[Dispositivos IoT / Contenedores]
            │  UDP :5050
            ▼
   ┌─────────────────────┐
   │  UDP Server         │
   │  (test1.py)         │
   │  1. recvfrom        │
   │  2. limpieza trama  │
   │  3. routing por ID  │
   │  4. POST APIs       │
   │  5. sendto respuesta│
   └─────────┬───────────┘
             │
    ┌────────┼────────┬──────────────┐
    ▼        ▼        ▼              ▼
 API local  API WAN  Maduradores   Genset/Reefer
 :9101      :9101    :9020         /ztotal/api/
```

---

## 3. Funcionalidades

### 3.1 Servidor UDP

- Abre socket UDP y escucha en IP/puerto fijos.
- Por cada datagrama: decodifica el mensaje (bytes → string), limpia comillas y backslashes, e imprime la trama.
- Responde siempre al cliente con un mensaje UDP (resultado del API, `"ok"`, `"FAIL"`, `"TRAMA NO CLASIFICADA"`, etc.).

### 3.2 Preprocesamiento especial ThermoKing (`1BA2` + `THERMOKING`)

Si la trama contiene `1BA2` y `THERMOKING`:

1. Recorta contenido previo al marcador `1BA2`.
2. Normaliza a **70 campos** CSV (rellena con `-1` si faltan; corrige cola vacía).
3. Reconstruye la cadena para el pipeline posterior.

### 3.3 Reenvío genérico a APIs ServerWindows

Tras recibir cualquier trama (válida o no), siempre intenta:

| Destino | URL |
|---------|-----|
| API local | `http://192.168.1.30:9101/ServerWindows/` |
| API remota | `http://161.132.53.51:9101/ServerWindows/` |

Payload: `{"data": <trama>, "procede": 1}` con timeout de 3 s.

### 3.4 Routing por tipo de trama (prefijo CSV)

| Prefijo | Tipo | Destino principal |
|---------|------|-------------------|
| Contenedores Vitícola (`evaluador[2]` en lista ZGRU721*) | Madurador Vitícola | `:9020/maduradores/viticola/` |
| `1CR` / `1CR1` / `1CR2` / `1CR3` | Madurador Wonderful | `:9020/maduradores/Wonderful/` |
| `TUNEL` | Túnel Hortifruit | `:9020/tunel/Hortifruit` (solo si `HORTIFRUIT:1A`) |
| `1TC2` | Túnel | `:9020/maduradores/Tunel/` |
| `1B50` | Genset (formato antiguo) | `/ztotal/api/genset/genset1.php` |
| `1B01` | Reefer | `/ztotal/api/reefer/` |
| `1B19` | Genset (formato nuevo) | `/ztotal/api/genset/genset1.php` |
| `1B02` | Madurador | `/ztotal/api/madurador/` (+ localhost legacy) |
| `1B92` | Madurador (+ `sp_ethyleno`) | `/ztotal/api/madurador/` |
| `1BA2` / `1BZ2` | Madurador ThermoKing | `/ztotal/api/madurador/` |
| `1BC2` | Madurador (inyección extra) | `/ztotal/api/madurador/` |
| `1B30` | Prueba | `localhost/ztrack1/api/prueba/` |
| `2F` | Comunicación Genset | `localhost/ztrack3/api/c_genset/` |
| `1B` | Partes Genset | `localhost/ztrack3/api/p_genset/` |
| `1C` | ENEL | `localhost/ztrack1/api/enel/index.php` |
| Otros | No clasificada | Solo log + respuesta `"TRAMA NO CLASIFICADA"` |

### 3.5 Construcción de JSON desde CSV

- `generarJson(campos, datos)` → dict Python (números como float).
- `generarJson1(campos, datos)` → string JSON (sin parsear).
- Validan que `len(campos) == len(datos)`.
- Completan campos faltantes con valores fijos (ej. `Generador`, `2,2`, coordenadas `-`, etc.).

### 3.6 Lógica específica Wonderful / comandos

Para tramas `1CR*`:

- Extrae ID de contenedor desde `evaluador[2]` (parte antes de `|`).
- Define variables de comando (`POWEROFF`, `SPTEMP`, `SPHUM`, `SPCO2`, `DEFROST`, etc.) según contenedor.
- **Nota:** esas variables se asignan pero **no se envían** en la respuesta UDP; la respuesta efectiva es el resultado del POST a Wonderful (o `"ok"`).

### 3.7 Sanitización de errores de escape

Si la trama contiene `\`, se reemplaza por la trama fija: `1B100000,15,20`.

---

## 4. Observaciones

### 4.1 Críticas / bugs

1. **`API_URL1` indefinida** — `send_to_api_1()` usa `API_URL1`, que está comentada. Si se reactiva, falla con `NameError`.
2. **`pymongo`, `os`, `time` sin uso real** — imports muertos; `time.sleep` está comentado.
3. **Construcción de JSON por concatenación de strings** — frágil ante comillas, caracteres especiales o NaN; mejor usar `dict` + `json.dumps`.
4. **`except:` desnudos** — ocultan errores reales (socket, API, encoding); dificultan diagnóstico.
5. **IP hardcodeada** — `192.168.1.30` no es portable; falla en otro host o DHCP.
6. **Respuesta UDP con `mensaje` a veces vacío o no inicializado** — rutas como Vitícola no setean `mensaje` antes del `sendto`; puede enviar basura de iteraciones previas o `""`.
7. **Bug tipográfico** — comparación `1CoR1` (línea ~200) probablemente debería ser `1CR1`.
8. **`SystemError` suelto** (línea final) — no se lanza; es un no-op.
9. **Trama ThermoKing con nombre >14 caracteres** — se sustituye por una trama de error hardcodeada completa; puede enmascarar datos válidos.
10. **Doble envío a ServerWindows siempre** — incluso tramas inválidas o no clasificadas generan 2 POSTs; carga y ruido innecesarios.

### 4.2 Diseño / mantenibilidad

1. **Monolito de ~500 líneas** en un solo `while True` con `elif` encadenados — difícil de testear y extender.
2. **Campos CSV duplicados** — esquemas de madurador (`1B02`, `1B92`, `1BA2`, `1BC2`) casi idénticos, copiados/pegados.
3. **URLs y credenciales de negocio embebidas** — sin config file / env vars.
4. **Código comentado abundante** — APIs antiguas, logs a archivo, sleep, variantes de contenedores.
5. **Mezcla de propósitos** — recepción UDP + normalización + routing + comandos de control en el mismo script.
6. **Sin logging estructurado** — solo `print`; no hay rotación, niveles ni correlación por trama.
7. **Sin ack semántico claro** — el cliente recibe el body del API o strings ad hoc; no hay protocolo de respuesta documentado.
8. **Sin control de concurrencia** — un solo hilo; un POST lento (timeout 3s × 2 APIs + endpoints) bloquea la recepción de la siguiente trama.

### 4.3 Seguridad

1. Sin autenticación en el socket UDP ni en los reenvíos HTTP.
2. Acepta cualquier origen en `:5050`.
3. Endpoints internos (`localhost`, IPs privadas/públicas) expuestos vía reenvío automático.
4. No hay rate limiting ni validación estricta de tamaño/formato antes del POST.

### 4.4 Operación

1. Proceso de larga vida sin healthcheck ni watchdog interno.
2. No hay persistencia local de tramas (el write a `registrodatazos.txt` está comentado).
3. Fallos de red se imprimen y se continúa; no hay cola de reintento.
4. Dependencia fuerte de `161.132.206.104` y `:9101` — si caen, el servicio “funciona” pero no entrega datos.

---

## 5. Mapa de endpoints activos (resumen)

| Uso | Base URL |
|-----|----------|
| Mirror ServerWindows local | `http://192.168.1.30:9101/ServerWindows/` |
| Mirror ServerWindows remoto | `http://161.132.53.51:9101/ServerWindows/` |
| Maduradores / Túnel | `http://161.132.206.104:9020/...` |
| Genset / Reefer / Madurador ztotal | `http://161.132.206.104/ztotal/api/...` |
| Legacy localhost | `http://localhost/ztrack1/...`, `http://localhost/ztrack3/...` |

---

## 6. Recomendaciones prioritarias

1. Externalizar IP, puerto y URLs a variables de entorno o un `config.json`.
2. Sustituir el router `elif` por un diccionario `prefijo → handler`.
3. Unificar generación JSON con `dict` + `json.dumps`; eliminar `generarJson1` si no aporta.
4. Inicializar `mensaje = ""` al inicio de cada iteración (ya se hace parcialmente; asegurar en todas las ramas).
5. Acotar `except` a excepciones concretas y usar `logging`.
6. Enviar a ServerWindows solo tramas clasificadas / válidas.
7. Separar recepción UDP de envío HTTP (cola + workers) para no bloquear el socket.
8. Eliminar imports y código muerto; corregir `1CoR1` y `API_URL1`.
9. Documentar el contrato de cada prefijo (campos, longitud esperada, respuesta UDP).

---

## 7. Conclusión

`udp/test1.py` es un **gateway de telemetría UDP→HTTP** orientado a la operación de contenedores refrigerados (reefer), generadores (genset), cámaras de maduración y túneles. Cumple el rol de clasificar tramas CSV por prefijo y distribuirlas a varios backends. Funciona, pero acumula deuda técnica: configuración hardcodeada, routing monolítico, manejo débil de errores y rutas muertas/comentadas que dificultan el mantenimiento y la operación estable.
