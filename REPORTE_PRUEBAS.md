# Reporte de pruebas · versión definitiva

## Actualización: áreas configurables (15 de diciembre de 2026)

**261 aprobadas, 0 fallidas**: las 238 anteriores, sin cambios, más 23 nuevas en `tests/test_areas.py`. Se agregó `tests/conftest.py`, que aísla la configuración de áreas en cada prueba (usa una carpeta temporal y restaura las áreas iniciales). Así, las pruebas no leen ni modifican la carpeta `configuracion/` del equipo.

Las pruebas nuevas cubren:
- Áreas iniciales conservadas.
- Alta y persistencia.
- Nombres vacíos, duplicados (sin acentos ni mayúsculas), con números o símbolos, y reservados.
- Separación entre modos.
- Archivo dañado.
- Falta de permiso de escritura.
- Turnos sin cambios.
- Integración con la validación (incluida la normalización), los filtros, los análisis, las exportaciones a Excel y PDF y la plantilla.
- Entrenamiento: el área se incluye con datos suficientes y se excluye sin ellos.
- No se predice para áreas sin datos, tampoco con el modelo de demostración.
- Interfaz: el alta exige confirmación y la predicción solo ofrece áreas con datos.

Todo se ejecutó en Linux. La sección «Configuración de áreas» no se ha comprobado en Windows.

---

## Versión de entrega (anterior)

Fecha: 15 de diciembre de 2026. Todos los datos de prueba son **sintéticos**. Los «datos personales» de las pruebas son marcadores ficticios que sirven para detectar fugas.

> Todo se ejecutó en **Linux**, con Python 3.13.18 y las versiones de `requirements.txt`. Los archivos **.bat no pudieron ejecutarse** (requieren Windows). Ver la sección 5.

## 1. Resultados

**238 aprobadas, 0 fallidas, 0 advertencias** (unos 73 segundos). Cobertura de código: **93 %**.

| Archivo | Pruebas | Origen |
|---|---:|---|
| tests/test_validation.py | 51 | Original, sin cambios |
| tests/test_model.py | 36 | Original, sin cambios |
| tests/test_analytics.py | 38 | Original, sin cambios |
| tests/test_synthetic.py | 8 | Original, sin cambios |
| tests/test_integracion.py | 43 | Etapa 7; 6 pruebas ajustadas (ver 2) |
| tests/test_app.py | 21 | Etapa 7; se agregó una configuración de modo (ver 2) |
| tests/test_mejoras.py | 34 | **Nueva** |
| tests/test_modos.py | 7 | **Nueva**: interfaz en modo institucional |
| **Total** | **238** | 197 originales + 41 nuevas |

Las 197 pruebas originales se ejecutaron y aprobaron.

## 2. Pruebas originales modificadas (justificación)

| Prueba | Cambio | Motivo |
|---|---|---|
| test_integracion: `..._todo_disponible`, `test_filtro_con_todas_...`, `test_filtros_...` | 1000 → 1060 filas; la asistencia se cuenta sin las pendientes | El CSV sintético ahora incluye 60 solicitudes pendientes, como se solicitó. Las 1,000 atendidas no cambiaron. |
| test_integracion: `test_espera_resultados_generales...` | Las esperas se cuentan sin vacíos | Las pendientes no tienen espera. |
| test_integracion: `test_modelo_distribuido...` | Método esperado: mediana por área y turno | Se agregó ese método candidato y gana en la validación temporal (4.205 contra 4.219 de Gradient Boosting). |
| test_integracion: `test_tabla_metricas...` | Tres filas en lugar de dos | Ahora se comparan tres métodos. |
| test_app (todas) | Configuración que activa el modo demostración | Esas pruebas validan el flujo con datos sintéticos; el modo predeterminado ahora es el institucional. |

No se eliminó ni se debilitó ninguna comprobación.

## 3. Qué cubren las pruebas nuevas

**Compatibilidad de archivos**
- Encabezados en español en .xlsx y .csv.
- Un encabezado ambiguo («Fecha de atención») no se adivina.
- Corrección de espacios, mayúsculas, acentos y sinónimos, con informe de cada cambio.
- Un valor ambiguo («Nutri») no se corrige.
- Fila de título y filas vacías en Excel; los mensajes indican la fila real del archivo.
- CSV con tabuladores y en Windows-1252.
- 8 formatos de fecha: 5 se aceptan; 15/03/25, 3/15/2025 y «marzo 15» se rechazan.
- Pendientes sin responsable se aceptan; una atendida sin responsable es error.
- Plantilla de Excel: vacía da error; con datos es válida.

**Privacidad**
- Se ocultan nombres y CURP en los mensajes de error.
- Se descartan las columnas CURP, correo y domicilio.
- Los errores de lectura no incluyen el contenido del archivo.
- Las exportaciones a Excel y PDF no contienen datos personales ni el nombre del archivo.
- La configuración no tiene telemetría ni pregunta de correo y escucha solo en 127.0.0.1.

**Modelo**
- Selección entre tres métodos, con desempate por el más simple.
- La mediana por área y turno coincide con la del grupo.
- Entrenamiento con periodo reciente y resumen de pendientes.
- Criterios institucionales: origen, antigüedad de los datos y cobertura.
- Los datos sintéticos con pendientes conservan las atendidas.

**Modos y modelo institucional**
- El modo predeterminado es el institucional.
- Sin modelo real, la predicción se desactiva.
- Un modelo sintético no puede ser institucional.
- El modelo se guarda con respaldo y metadatos.
- Los errores de permiso se informan con un mensaje claro.

**Interfaz en modo institucional (AppTest)**
- No carga nada sintético.
- Recargar la página no vuelve a los datos sintéticos.
- Entrenar, guardar y predecir con un modelo real.
- Un modelo sintético no se puede guardar.
- Opciones avanzadas: periodo de entrenamiento y comparación de tres métodos.
- Exportación sin datos personales.
- Las correcciones automáticas se muestran al cargar.

## 4. Otras comprobaciones ejecutadas

| Comprobación | Resultado |
|---|---|
| Primer arranque con un perfil de usuario nuevo y terminal | Inició sin la pregunta de correo de Streamlit (antes se detenía ahí). |
| Navegador con todo el acceso externo bloqueado | Las dos interfaces funcionaron; 0 peticiones externas. |
| Instalación sin internet: `pip install --no-index --find-links` en un entorno nuevo | Correcta; `verificar_instalacion` dio 3 [OK]. Se probó con paquetes de Linux. |
| Paquetes para Windows | Las 47 dependencias de `requirements-lock.txt` tienen versión para Windows 64 bits con Python 3.13 (unos 140 MB). |
| Datos sintéticos regenerados | Las 1,000 atendidas son idénticas a la versión anterior; se agregaron 60 pendientes. |
| Modelo de demostración regenerado | MAE: 4.53 (mediana por área), 4.21 (mediana por área y turno, elegida) y 4.22 (Gradient Boosting); cobertura 82 %. Nutrición/Matutino: 7 días, rango 5 a 13. |
| Análisis estático (ruff) | Sin errores; queda una advertencia de estilo en una prueba original. |
| Capturas de pantalla | `docs/capturas/` (01 a 07), con datos ficticios. |

## 5. Pendiente de verificar en Windows

Siga la lista de comprobación de `MANUAL_INSTALACION.md` (sección 6):
1. `Instalar.bat`: detección de Python, entorno virtual, instalación con y sin internet, verificación.
2. `Iniciar.bat`: espera hasta que el sistema responde (con `curl`), abre el navegador y evita instancias duplicadas (con `netstat`).
3. `Cerrar.bat`: cierra solo el proceso de Python que escucha en 127.0.0.1:8501.
4. `Iniciar_Demostracion.bat` y `Preparar_paquetes_sin_internet.bat`.
5. `python -m pytest -q` en Windows: deben aprobarse 238 pruebas.
6. El aviso de SmartScreen («Windows protegió su PC») al ejecutar los .bat, y su manejo según la política del IAJU.

## 6. Limitaciones conocidas

- No hay datos reales. El modelo de demostración no está validado y el modo institucional no predice hasta tener un modelo real que cumpla los criterios.
- Los criterios institucionales, los sinónimos y los valores permitidos son provisionales (`SUPUESTOS.md`).
- El modelo solo usa área y turno y puede subestimar la espera.
- Los datos se pierden al recargar la página, por diseño de privacidad.
- Un solo equipo a la vez (127.0.0.1); sin usuarios ni contraseñas.
- La detección de instancias duplicadas depende del formato de `netstat`. Se buscó la forma que funciona tanto con Windows en español como en inglés, pero no se ha comprobado.
