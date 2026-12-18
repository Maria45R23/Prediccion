# Manual de usuario

Sistema de análisis y predicción de tiempos de espera · IAJU
Áreas: Nutrición, Fisioterapia y Psicología · Turnos: Matutino y Vespertino

> Este sistema es un **prototipo** de estadías profesionales. No es un sistema oficial. Sus estimaciones son orientativas y deben revisarse con el personal del IAJU antes de usarse en decisiones.

## 1. Modos de uso

| | Modo institucional (`Iniciar.bat`) | Modo demostración (`Iniciar_Demostracion.bat`) |
|---|---|---|
| Para qué | Trabajo con registros reales del IAJU | Capacitación y pruebas |
| Datos al abrir | Ninguno; usted carga su archivo | Datos ficticios incluidos |
| Predicción | Solo con un modelo entrenado con datos **reales** que cumpla los criterios de calidad | Con el modelo ficticio |
| Aviso en pantalla | Banda azul «MODO INSTITUCIONAL» | Banda naranja «MODO DEMOSTRACIÓN» |

Los resultados del modo demostración **no** representan al IAJU.

## 2. Preparar el archivo

1. En «Carga y validación de datos», pulse **«Descargar plantilla de Excel»**.
2. Capture una solicitud por fila en la hoja «Solicitudes»:

| Columna | Qué escribir |
|---|---|
| ID de solicitud | Un folio único. No use CURP, nombre ni teléfono. |
| Área | Nutrición, Fisioterapia o Psicología (lista). |
| Turno | Matutino o Vespertino (lista). |
| Asistencia | Asistió o No asistió. Vacía si la solicitud aún no se atiende. |
| Responsable de atención | Puede quedar vacía si aún no se asigna. |
| Fecha de solicitud | Fecha de Excel o DD/MM/AAAA, con año de 4 dígitos. |
| Fecha de primera atención | Vacía si la solicitud sigue pendiente. |

También se aceptan archivos propios en Excel (.xlsx) o CSV con encabezados parecidos (por ejemplo «Folio», «Área solicitada», «¿Asistió?»).

**Lo que el sistema corrige solo** (y se lo informa): espacios de más, mayúsculas y minúsculas, acentos faltantes, sinónimos claros («Tarde» → Vespertino, «Sí» → Asistió), filas totalmente vacías, títulos encima del encabezado, CSV separados por coma, punto y coma o tabulador, y formatos de fecha como 15-03-2026, 2026/03/15 o 15/03/2026 10:30.

**Lo que NO adivina** (y le pide corregir): valores que no se parecen a ninguno permitido, años de 2 dígitos (15/03/26), fechas con el mes primero (3/15/2026), encabezados ambiguos como «Fecha de atención» y folios repetidos.

## 3. Cargar y validar

1. Vaya a **«Carga y validación de datos»**.
2. Elija el archivo e indique **de dónde provienen los datos**:
   - **Real**: registros reales del IAJU.
   - **Desconocido**: puede analizarlos, pero no entrenar el modelo.
3. Pulse **«Cargar y validar»**.
4. Revise el resultado:
   - **Errores** (rojo): debe corregirlos en su archivo y volver a cargarlo.
   - **Advertencias** (amarillo): revise si son correctas.
   - **«Correcciones automáticas»**: la lista de lo que el sistema ajustó. Su archivo original no se modifica.

Por privacidad:
- El sistema no guarda su archivo y no muestra los registros.
- Las columnas de nombre, teléfono, CURP, correo y domicilio se descartan al leer.
- Si un mensaje de error podría mostrar un dato personal, el valor aparece oculto; solo se indica la fila.
- **Al recargar o cerrar la página, los datos se borran** y hay que cargarlos de nuevo.

## 4. Análisis descriptivo

Hay cuatro pestañas:

- **Asistencia:** cuántas solicitudes asistieron y cuántas no, con sus porcentajes.
- **Responsables:** solicitudes por responsable, con nombres anónimos («Responsable 1», «Responsable 2», etc.).
- **Turnos:** matutino contra vespertino, en general y por área.
- **Tiempos de espera:** promedio, mediana, mínimo y máximo de días, por área y turno.

Use **«Filtros»** para ver un área o un turno. Al final de la página, **«Preparar archivos de Excel y PDF»** genera los resultados para descargar. Son solo tablas agregadas y anónimas: no incluyen registros ni el nombre del archivo.

Notas para leer los resultados:
- Cada fila es una solicitud, no una persona.
- Las esperas solo incluyen solicitudes ya atendidas, por lo que pueden **subestimar** la espera real.
- La **mediana** es el valor de en medio: la mitad esperó menos y la otra mitad más. Es menos sensible a casos extremos que el promedio.

## 5. Predicción de tiempos de espera

1. Elija el **área** y el **turno** y pulse **«Generar predicción»**.
2. El resultado muestra:
   - **Días estimados de espera.**
   - **Rango orientativo:** entre qué valores quedó la espera de la mayoría de solicitudes parecidas (percentiles 10 a 90). No es una garantía.
   - La fecha de los datos más recientes que usó el modelo.

En modo institucional, si aparece **«La predicción institucional está desactivada»**, todavía no hay un modelo real que cumpla los criterios de calidad (sección 6).

## 6. Entrenar el modelo institucional (personal responsable)

1. Cargue un histórico **real**, con fechas de solicitud y de primera atención, declarando el origen **Real**.
2. En **«Entrenamiento y evaluación»**, pulse **«Entrenar y evaluar»**. El sistema compara tres métodos con las solicitudes más recientes y elige el de menor error:
   - Mediana por área.
   - Mediana por área y turno.
   - Gradient Boosting.
3. Revise la calidad del resultado:
   - **Error medio:** cuántos días se equivocó en promedio.
   - **Cobertura del rango:** de cada 100 solicitudes recientes, cuántas quedaron dentro del rango.
   - **Solicitudes pendientes:** si son muchas, la espera puede estar subestimada.
4. Si el modelo cumple los criterios, marque la confirmación y pulse **«Guardar como modelo institucional»**. El modelo anterior se respalda automáticamente; se conservan los últimos 10 respaldos.

Criterios actuales (provisionales, a confirmar con el IAJU):
- Datos reales.
- Al menos 100 solicitudes con espera.
- Al menos 30 solicitudes en el periodo de prueba.
- Cobertura del rango de al menos 60 %.
- Datos de los últimos 12 meses.

Con **«Opciones avanzadas»** (barra lateral) puede ver la comparación detallada de los métodos y entrenar solo con los últimos 24, 12 o 6 meses. Esto ayuda si la espera cambió con el tiempo.

**Se recomienda reentrenar** cuando haya nuevos registros, por ejemplo cada mes. Un modelo cuyos datos tengan más de un año deja de usarse automáticamente.

## 7. Agregar nuevas áreas de atención (personal autorizado)

Nutrición, Fisioterapia y Psicología son las áreas iniciales y no se pueden quitar. Para agregar otra:

1. Vaya a **«Configuración de áreas»** en la barra lateral.
2. Escriba el nombre, por ejemplo «Odontología». Use solo letras, espacios, puntos o guiones, de 3 a 40 caracteres.
3. Marque **«Confirmo que estoy autorizado por el IAJU para agregar áreas»** y pulse **«Agregar área»**.

Qué pasa después:
- El área se guarda en este equipo (carpeta `configuracion`) y se conserva al cerrar el sistema.
- Las áreas de cada modo son independientes: las del modo demostración no aparecen en el institucional, y al revés.
- Desde ese momento, el área se acepta al validar archivos y aparece en los filtros, los análisis, las gráficas, los reportes de Excel y PDF y la plantilla. Descargue la plantilla otra vez para tenerla en la lista desplegable.
- **Predicción:** un área nueva no tiene predicción hasta que el modelo se vuelve a entrenar con un histórico que incluya al menos 10 solicitudes atendidas de esa área en el periodo de entrenamiento. Mientras tanto, aparece en la lista «Sin predicción por falta de datos históricos». Después de entrenar, guarde el modelo institucional como se indica en la sección 6.

Restricciones:
- No se aceptan nombres vacíos, repetidos (se comparan sin acentos ni mayúsculas), con números o símbolos.
- Se pueden agregar hasta 20 áreas.
- Las áreas no se pueden eliminar desde la aplicación. Si se agregó una por error, soporte técnico puede editar el archivo `configuracion/areas_institucional.json` con el sistema cerrado.
- Los turnos (Matutino y Vespertino) no se modifican.
- La aplicación no tiene usuarios ni contraseñas: la autorización la controla el IAJU.

## 8. Preguntas frecuentes

- **¿Se envían mis datos a internet?** No. Todo se procesa en el equipo.
- **¿Por qué no veo los nombres de los responsables?** Por privacidad; se usan etiquetas anónimas.
- **¿Por qué la estimación es igual para todas las personas del mismo grupo?** El modelo solo usa área y turno; no considera otros factores.
- **Cerré la página y perdí los datos.** Es intencional, por privacidad. Vuelva a cargar el archivo.
