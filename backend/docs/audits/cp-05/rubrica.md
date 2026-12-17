# Rúbrica cinematográfica

## Escala congelada

| Nota | Significado |
| ---: | --- |
| 0 | Ausente, incorrecta o inutilizable |
| 1 | Errores graves y recurrentes |
| 2 | Cumplimiento parcial con defectos importantes |
| 3 | Funcional y aceptable |
| 4 | Cumplimiento sólido con defectos menores |
| 5 | Cumplimiento excelente respecto a los criterios y referencias |

| Dimensión | Peso | Evidencia que debe registrar la revisión |
| --- | ---: | --- |
| Fidelidad narrativa y factual | 20 % | Línea de guion, dato, fuente y fotograma o intervalo que los representa |
| Escenificación audiovisual | 20 % | Intención de escena y recurso visible con su intervalo |
| Sincronización y duración | 15 % | Inicio y fin observados, y diferencia frente al reloj aprobado |
| Composición cinematográfica | 15 % | Encuadre, continuidad, identidad de personaje y cortes observados |
| Naturalidad de voz | 10 % | Escucha anotada de pronunciación, pausas y prosodia en cada muestra con voz |
| Ritmo y potencial de enganche | 10 % | Revisión editorial del hook, cambios de foco y cierre |
| Consistencia estilística | 5 % | Ejemplos de cámara, tipografía, color y continuidad |
| Legibilidad y calidad técnica | 5 % | Fotogramas, contraste, subtítulos cuando se habiliten y métricas del medio |

La nota total se obtiene con la suma de `peso × nota / 5`. Con una dimensión sin evaluar, la nota ponderada queda pendiente. Los límites técnicos de integridad conservan su condición de barrera independiente. La revisión editorial de enganche se registra por vídeo y carece de evidencia de retención de audiencia.

## Paquete ciego

Las muestras del piloto usan identificadores opacos. Cada contacto conserva tres fotogramas identificados en el JSON de evaluación, con la duración de contenedor y el resultado del Quality Gate actual. El paquete y su clave se guardan por separado. La clave se consulta después de anotar las observaciones. Los casos del piloto usan `audioMode=none` y dejan naturalidad pendiente. [Paquete ciego](evidence/blind/evaluation.json)

## Observaciones del piloto

Revisión parcial de fotogramas a 4, 12 y 20 s con los identificadores ciegos. Las notas describen las dos dimensiones que se pudieron calificar con las hojas de contacto. Complementan la ficha técnica JSON, cuyas notas de revisión manual se entregan como plantilla.

| Muestra | Observación en los fotogramas | Consistencia estilística | Legibilidad y calidad técnica |
| --- | --- | ---: | ---: |
| P-037FFEDE | A los 4 s se distingue un taller isométrico. A los 12 s queda un personaje pixelado centrado. A los 20 s las dos columnas se distinguen y la leyenda ocupa poco espacio. | 3 | 3 |
| P-8D6B6EDB | A los 4 s se distingue el taller, a los 12 s el personaje y a los 20 s dos columnas con una leyenda pequeña. Se mantienen el marco, la tipografía y el indicador de avance. | 3 | 3 |
| P-A81E9653 | Se lee la entrada declarativa a los 4 s y la salida Video DSL a los 20 s. A los 12 s, el fotograma conserva el marco y el indicador de avance, con el área principal vacía. | 4 | 3 |
| P-C1EAF32E | A los 4 y 20 s aparecen paneles de terminal con la misma jerarquía y color. A los 12 s, el fotograma muestra solo el marco y el indicador. | 4 | 3 |

El examen estático registró una leyenda de datos pequeña y un intervalo que merece revisión editorial alrededor de 12 s en las muestras con terminal. Las cuatro vistas previas decodificaron a 30 FPS y duraron 24 s. Quedan pendientes las demás notas, la revisión temporal del ritmo y la sincronización, la escucha de voz y la nota ponderada. [P-037FFEDE](evidence/blind/P-037FFEDE.png) · [P-8D6B6EDB](evidence/blind/P-8D6B6EDB.png) · [P-A81E9653](evidence/blind/P-A81E9653.png) · [P-C1EAF32E](evidence/blind/P-C1EAF32E.png) · [Clave del piloto](evidence/blind-key.json)
