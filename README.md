# IAJU · Análisis y predicción de tiempos de espera

Módulo del proyecto **«Brigadas administrativas»**, desarrollado durante las estadías profesionales en el Instituto Aguascalentense de la Juventud (IAJU). Analiza las solicitudes de atención de Nutrición, Fisioterapia y Psicología, y estima los días de espera hasta la primera atención según el área y el turno.

> **Prototipo.** No es un sistema oficial ni cuenta con aprobación institucional. Los datos incluidos son **sintéticos** (ficticios). El modelo incluido es de **demostración** y **no está validado** para el IAJU.

- **Instalar y usar en Windows:** [MANUAL_INSTALACION.md](MANUAL_INSTALACION.md)
- **Usar el sistema:** [MANUAL_USUARIO.md](MANUAL_USUARIO.md)
- **Supuestos pendientes de confirmar con el IAJU:** [SUPUESTOS.md](SUPUESTOS.md)
- **Resultados de pruebas:** [REPORTE_PRUEBAS.md](REPORTE_PRUEBAS.md)

## Inicio rápido (Windows)

1. Instale Python 3.13 de 64 bits marcando «Add python.exe to PATH».
2. Doble clic en `Instalar.bat` (una sola vez).
3. Doble clic en `Iniciar.bat` (modo institucional) o `Iniciar_Demostracion.bat` (datos ficticios).
4. Para cerrar, `Cerrar.bat`.

## Funcionalidades

- **Carga y validación** de Excel (.xlsx) y CSV:
  - Reconoce encabezados en español natural.
  - Corrige de forma no ambigua espacios, mayúsculas, acentos, sinónimos, filas vacías, títulos encima del encabezado, separadores y codificación, e informa cada corrección.
  - Descarta las columnas personales al leer.
- **Plantilla de Excel** descargable desde la aplicación (también en `plantillas/`).
- **Áreas configurables:** el personal autorizado agrega áreas desde «Configuración de áreas» (ver el manual de usuario, sección 7).
- **Análisis descriptivo:** asistencia, responsables anonimizados, turnos y tiempos de espera, con filtros.
- **Exportación** de resultados agregados y anonimizados a Excel y PDF.
- **Predicción:**
  - Se comparan, con validación temporal, tres métodos: la mediana por área, la mediana por área y turno, y Gradient Boosting. Se elige el de menor error (MAE).
  - Se puede entrenar solo con los meses recientes.
  - Se advierte cuando hay solicitudes pendientes que pueden sesgar la estimación.
- **Modos:**
  - **Institucional** (predeterminado): nunca carga datos ni modelos sintéticos. Solo predice con un modelo real que cumpla los criterios; el modelo se guarda con respaldo y metadatos.
  - **Demostración:** datos y modelo ficticios.
- **Privacidad:**
  - Funciona solo en `127.0.0.1`, sin telemetría ni conexiones externas.
  - Los archivos se procesan en memoria.
  - Los mensajes de error ocultan posibles datos personales.
  - No se cargan modelos externos.

## Estructura

```text
iaju_predictivo/
├── Instalar.bat / Iniciar.bat / Iniciar_Demostracion.bat / Cerrar.bat
├── Preparar_paquetes_sin_internet.bat
├── app.py                     # Interfaz Streamlit (solo presentación)
├── config.py                  # Esquema, valores permitidos, alias, modos y criterios
├── requirements.txt           # Producción (versiones exactas)
├── requirements-dev.txt       # Desarrollo (agrega pytest)
├── requirements-lock.txt      # Producción con dependencias indirectas fijadas
├── .streamlit/config.toml     # 127.0.0.1, sin telemetría, sin pregunta de correo
├── data/synthetic/            # 1,000 solicitudes atendidas + 60 pendientes (FICTICIAS)
├── models/                    # Modelo de demostración (sintético)
│   └── institucional/         # Se crea al guardar un modelo real (no se distribuye)
├── plantillas/                # Plantilla de Excel
├── docs/capturas/             # Capturas de la aplicación (datos ficticios)
├── src/
│   ├── loader.py, validation.py     # Lectura, normalización y validación
│   ├── analytics.py                 # Análisis descriptivo
│   ├── model.py                     # Métodos, validación temporal y criterios
│   ├── servicios.py                 # Coordinación para la interfaz, modos y modelo institucional
│   ├── exportar.py, graficas.py     # Excel/PDF y gráficas
│   ├── plantilla.py                 # Plantilla de Excel
│   ├── areas.py                     # Áreas agregadas por el IAJU
│   ├── synthetic.py                 # Datos ficticios
│   └── verificar_instalacion.py     # Comprobación usada por Instalar.bat
└── tests/                     # 261 pruebas automatizadas
```

## Desarrollo y pruebas

```cmd
python -m venv venv
venv\Scripts\activate.bat
python -m pip install -r requirements-dev.txt
python -m pytest -q
set IAJU_MODO=demostracion
python -m streamlit run app.py
```

Comandos útiles:

```cmd
python -m src.synthetic                       # regenera los datos ficticios (semilla 42)
python -m src.model entrenar --origen sintetico   # regenera el modelo de demostración
python -m src.plantilla                       # regenera la plantilla de Excel
python -m src.verificar_instalacion
```

## Métricas

- **MAE (error medio absoluto):** cuántos días se equivoca en promedio cada método en el 20 % más reciente de las solicitudes. Las solicitudes cuyo resultado aún no se conocería en la fecha de corte se excluyen del entrenamiento, para evitar fuga de información.
- **Cobertura del rango:** porcentaje de solicitudes de prueba cuya espera real quedó en el rango orientativo (percentiles 10 a 90). No es un intervalo de confianza.

**Resultados con los datos de demostración** (ficticios, no son del IAJU):

| Método | MAE |
|---|---:|
| Mediana por área | 4.53 días |
| Mediana por área y turno | 4.21 días (elegido) |
| Gradient Boosting | 4.22 días |

La cobertura del rango fue de 82 %. Ejemplo: Nutrición, turno Matutino → 7 días (rango orientativo de 5 a 13).

## Limitaciones

- Sin datos reales, el modelo no está validado para el IAJU. El modo institucional no predice hasta que se entrene y guarde un modelo real que cumpla los criterios.
- Solo se usan área y turno. La estimación puede subestimar la espera, porque el modelo aprende únicamente de solicitudes ya atendidas.
- Hay supuestos pendientes de confirmar (ver `SUPUESTOS.md`).
- Los archivos .bat no se probaron en Windows durante el desarrollo (ver `REPORTE_PRUEBAS.md`).
