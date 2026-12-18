# Supuestos provisionales

Estos supuestos se confirmaron para el prototipo y deben revisarse con el IAJU.

| # | Supuesto | Consecuencia |
|---|----------|--------------|
| S1 | Área y turno se conocen al registrar la solicitud | Son variables predictoras |
| S2 | El responsable puede asignarse después de la solicitud | Excluido del predictor; solo análisis |
| S3 | La asistencia se conoce después de la cita | Excluida del predictor; solo análisis |
| S4 | Los valores de turno (Matutino/Vespertino) y asistencia (Asistió/No asistió) son una suposición | Ajustar en `config.py` cuando se conozcan los reales |
| S5 | Las listas reales no traen fechas | Sin fecha de solicitud y de primera atención no se puede entrenar con datos reales |
| S6 | Solo se entrena con solicitudes ya atendidas | Limitación: puede subestimar la espera |
| S7 | "Atendida" significa que tiene fecha de primera atención registrada; la asistencia no se usa para filtrar ni para predecir | El objetivo es la espera hasta la primera atención registrada |
| S8 | Evaluación temporal: el 20 % más reciente (por fecha de solicitud) es la prueba; del entrenamiento se excluyen las solicitudes cuya primera atención ocurre en o después del corte | Evita fuga de información; se reporta cuántas se excluyen |
| S9 | El rango orientativo es el percentil 10-90 de las esperas históricas del grupo (área, o área y turno) | No es un intervalo de confianza garantizado; se reporta su cobertura en la prueba |
| S10 | Solo se usan área y turno como predictores (no mes ni día de la semana) | Modelo simple; se podría ampliar si el IAJU lo confirma |
| S11 | Cada fila es una solicitud; el archivo no identifica personas únicas | En los análisis, "personas" son solicitudes: quien solicita varias veces cuenta varias veces |
| S12 | Los porcentajes de asistencia, turnos y responsables se calculan solo sobre las solicitudes que tienen ese campo | Los datos faltantes (por ejemplo, solicitudes pendientes sin asistencia) se cuentan y se muestran aparte; nunca se rellenan |
| S13 | Los responsables se muestran como "Responsable 1", "Responsable 2", ... ordenados por cantidad de solicitudes | Los nombres no aparecen en ninguna salida; las etiquetas cambian entre archivos y no identifican a nadie |
| S14 | El análisis de espera solo incluye solicitudes con fechas válidas y primera atención registrada | No representa a las personas que siguen esperando y puede subestimar la espera real; los grupos con menos de 10 casos se marcan |
| S15 | La espera se mide en días naturales (calendario), no hábiles | Si el IAJU la mide en días hábiles, cambia el cálculo y los resultados |
| S16 | Para quien NO asistió, la "fecha de primera atención" es la fecha de la cita asignada | Confirmar; si no se registra, esas solicitudes deben quedar sin esa fecha |
| S17 | El responsable puede quedar vacío en solicitudes pendientes (sin primera atención) | En solicitudes atendidas sigue siendo obligatorio |
| S18 | Criterios para usar un modelo en modo institucional: datos REALES, al menos 100 solicitudes con espera, 30 en el periodo de prueba, cobertura del rango de al menos 60 % y datos de los últimos 365 días | Valores provisionales en `config.CRITERIOS_MODELO_INSTITUCIONAL`; el IAJU debe confirmarlos |
| S19 | Las fechas DD/MM/AAAA se leen con el día primero (formato de México); no se aceptan años de 2 dígitos ni MM/DD/AAAA | Evita adivinar fechas ambiguas |
| S20 | Se corrigen automáticamente solo diferencias no ambiguas: espacios, mayúsculas, acentos y sinónimos listados en `config.SINONIMOS_VALORES` (por ejemplo, "Tarde" → "Vespertino", "Sí" → "Asistió") | Confirmar con el IAJU que esos sinónimos son correctos; cada corrección se informa |
| S21 | El sistema se usa en un solo equipo a la vez (127.0.0.1) | El acceso desde otros equipos de la red no está habilitado por privacidad |
| S22 | Las áreas agregadas desde la aplicación se guardan por modo en `configuracion/areas_<modo>.json`; las tres iniciales son obligatorias en el entrenamiento y las agregadas solo entran al modelo con al menos 10 solicitudes atendidas en el periodo de entrenamiento | Un área sin datos suficientes no tiene predicción; no se pueden eliminar áreas desde la aplicación |

## Reglas fijas
- Los datos sintéticos nunca se presentan como resultados del IAJU.
- Nombre y teléfono no se usan ni se almacenan.
- El modelo no se considera validado hasta probarse con datos históricos reales.
- El entrenamiento se rechaza si el origen de los datos es DESCONOCIDO: debe declararse REAL o SINTÉTICO.
- Las métricas obtenidas con datos sintéticos nunca se presentan como resultados validados del IAJU.
- Si el modelo de aprendizaje automático no supera a la predicción base (mediana por área), se usa la base.
- Los análisis descriptivos indican el origen de los datos (real, sintético o desconocido) y nunca asumen que un archivo sea real.
- Los resultados de espera describen solo solicitudes ya atendidas; no representan a quienes siguen esperando.

## Reglas de la interfaz (Etapa 6)
- Un archivo cargado desde la interfaz tiene origen DESCONOCIDO salvo que la persona usuaria declare otro; nunca se asume que sea real.
- Los archivos cargados se procesan en memoria y no se guardan; la interfaz no muestra registros individuales.
- El entrenamiento desde la interfaz es una acción explícita y produce un modelo de sesión (solo en memoria) que no sobrescribe el modelo distribuido.
- El modelo distribuido solo se regenera con el archivo sintético incluido y por acción explícita.
- Cuando el modelo usado y los datos analizados tienen orígenes distintos, la interfaz lo indica: el modelo sintético nunca se presenta como entrenado con el archivo cargado.
- Los filtros por área y turno se aplican sobre una copia; los porcentajes se calculan dentro del subconjunto filtrado, con los mismos denominadores de S12.

## Reglas del modelo y de los modos (versión de entrega)
- Se comparan tres métodos en validación temporal: mediana por área, mediana por área y turno, y Gradient Boosting. Se elige el de menor error medio (MAE); en empate, el más simple.
- Se puede entrenar con todos los datos o solo con los últimos 24, 12 o 6 meses.
- El modo INSTITUCIONAL (predeterminado) nunca carga datos ni modelos sintéticos. Solo predice con un modelo entrenado con datos REALES que cumpla S18; si no existe, la predicción se desactiva.
- Un modelo institucional se guarda solo por acción explícita, con confirmación, en `models/institucional/`. El anterior se respalda en `models/institucional/respaldos/` (se conservan los últimos 10).
- El modo DEMOSTRACIÓN usa datos y modelo sintéticos y lo indica en todas las pantallas.
- Los datos sintéticos incluyen 60 solicitudes pendientes, además de las 1,000 atendidas (las atendidas no cambiaron).

## Pendiente de confirmar con el IAJU
1. Nombres reales de las columnas y valores reales de área, turno y asistencia (S4).
2. Días naturales o hábiles (S15).
3. Significado de la fecha de primera atención cuando la persona no asistió (S16).
4. Si el responsable puede faltar en pendientes (S17).
5. Criterios mínimos para el modelo institucional (S18).
6. Sinónimos aceptados (S20).
7. Quién autoriza el uso de datos reales y quién puede entrenar y guardar el modelo institucional.
8. Si los equipos tienen internet y permiso para instalar Python.
