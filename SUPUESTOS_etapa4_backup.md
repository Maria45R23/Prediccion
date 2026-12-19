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

## Reglas fijas
- Los datos sintéticos nunca se presentan como resultados del IAJU.
- Nombre y teléfono no se usan ni se almacenan.
- El modelo no se considera validado hasta probarse con datos históricos reales.
- El entrenamiento se rechaza si el origen de los datos es DESCONOCIDO: debe declararse REAL o SINTÉTICO.
- Las métricas obtenidas con datos sintéticos nunca se presentan como resultados validados del IAJU.
- Si el modelo de aprendizaje automático no supera a la predicción base (mediana por área), se usa la base.
