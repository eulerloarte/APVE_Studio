# CP-02 · Narrativa, integridad factual y audio

APVE valida la narrativa y sus afirmaciones antes de preparar la voz. Los pasos deterministas reutilizan `NarrativeLayout`, `AudioPipeline`, `AudioManifest`, `WordAlignment` y `CaptionTrack`. En nuevas producciones Asistido 1.3.0 Production guarda T00–T03 en `production.creative_work_units` y exige su validación antes de emitir `creative.compose`. La ruta de prueba de CP-01 conserva su requisito de revisión y `audioMode=none`.

| Etapa | Contrato y resultado |
| --- | --- |
| T00 | [`normalized-production-brief`](../../../contracts/schemas/normalized-production-brief.schema.json) conserva el `ProductionBrief` original y su [`narrative-profile`](../../../contracts/schemas/narrative-profile.schema.json). Separa restricciones obligatorias, preferencias y parámetros derivados. El formato por defecto reutiliza el del compilador, 1080 × 1920 a 30 FPS. |
| T01 | [`narrative-plan`](../../../contracts/schemas/narrative-plan.schema.json) enlaza el plan global con segmentos, StoryBeats, relaciones, tipologías por unidad, requisitos visuales y afirmaciones. El resolver de CP-01 usa las tipologías declaradas y especializa las unidades en el mismo turno. `creative.narrative` conserva la selección explícita de proveedor y el acceso controlado. |
| T02 | [`narration-preparation`](../../../contracts/schemas/narration-preparation.schema.json) conserva texto editorial, texto hablado, pronunciaciones y offsets por punto de código. Incluye las escenas acústicas, su pausa planificada y el presupuesto estimado. |
| T03 | [`narration-timeline`](../../../contracts/schemas/narration-timeline.schema.json) contiene la referencia temporal explícita o el `AudioManifest` medido y `WordAlignment`. El plan de subtítulos aparece cuando se habilita. Sus referencias y tiempos se derivan de palabras medidas. |

[Flujo editorial en Mermaid](editorial-flow.mmd) · [Reloj de audio en Mermaid](audio-timeline.mmd) · [Verificación y muestras](verification.md)

Studio puede fijar uno o varios [nichos visuales de CP-01](../cp-01/README.md#tipologías-de-nicho). El brief normalizado conserva esas selecciones y el perfil de audio, duración y evidencia. Con selección automática, el turno T01 puede inferir una tipología para cada unidad.

En el recorrido ordinario 1.3.0 y en el controlado se aplica la política factual del perfil. Si se omite `factualPolicy`, las altas 1.3.0 usan `VERIFY_GENERATED`. Las versiones anteriores conservan su política correspondiente.

## Integridad y revisión

- El guion literal se reconstruye con sus espacios y saltos de línea. El registro mantiene la procedencia separada del estado factual. Su ID se deriva de la producción y la clave editorial, que puede mantenerse al corregir una afirmación. Las referencias apuntan a los segmentos y StoryBeats donde aparece el enunciado.
- Las evidencias proceden del registro autorizado en T00. El verificador compara celdas, valores, unidades, fechas, períodos enlazados, diferencias y porcentajes. Un extracto externo autorizado solo respalda una coincidencia textual explícita. APVE conserva la referencia del extracto.
- La política por defecto de un perfil CP-02 es `VERIFY_GENERATED`. Una afirmación generada sin respaldo requerido, un enunciado generado sin clasificación o una contradicción bloquea el trabajo para revisión. `VERIFY_ALL` requiere además clasificar y respaldar las afirmaciones de un guion literal. `REPORT` registra lo no verificado y también bloquea contradicciones. Las producciones históricas sin perfil conservan `REPORT`. Una contradicción en el flujo controlado genera `NEEDS_REPAIR` y guarda el motivo `BLOCKED_REVIEW` con el registro factual.
- Los segmentos sin cambios conservan su ID cuando se proporciona la revisión anterior. Los IDs de palabra se reutilizan por escena al comparar el texto editorial y su pronunciación. Las dependencias del DAG invalidan T02, T03 y la planificación afectada cuando cambia T01.

## Audio y duración

- Piper 1.8.0 expone `length_scale` y `volume`. El perfil de esta fase emplea volumen 0,85 y conserva la misma voz al concatenar PCM. La puntuación queda a cargo de Piper. La pausa de 120 ms entre escenas habladas la inserta el ensamblado PCM. El brief conserva las preferencias de posición y estilo para el plan de subtítulos. SSML, énfasis por palabra, efectos temporizados, mezclas personalizadas y colocación en el render quedan pendientes. La opción de mezcla existente combina hasta cuatro pistas verificadas.
- FFmpeg prepara y mide la pista antes de WhisperX. Las ventanas PCM fijan los desplazamientos globales de cada escena y WhisperX aporta los intervalos dentro de ellas. El ASR local permite detectar discrepancias léxicas. Una palabra pendiente mantiene sus dos tiempos en `null`. Con subtítulos deshabilitados se omite también su archivo. Sin narración se emite la duración declarada.
- La tolerancia estricta inicial es ±1 s. Una narración editable puede hacer un solo intento de velocidad local si el brief habilita el ajuste y el cambio relativo estimado cabe en ±8 % dentro de los límites de Piper. Se vuelve a medir y se conserva el resultado más cercano al objetivo. Los guiones literales y las pistas importadas mantienen su contenido y bloquean una duración fuera de tolerancia. La estimación T02 usa 150 palabras habladas/min a velocidad 1 y suma las pausas.
- El adaptador local de alineación usa español. El motor de audio existente admite hasta 120 s de voz procesada. La revisión perceptual de naturalidad y pronunciación permanece pendiente.

## Orden operativo

1. T01 resuelve el guion y comprueba las afirmaciones contra las fuentes autorizadas del brief. Un registro contradictorio o un hecho generado sin respaldo cuando la política lo exige bloquea la ejecución en `NEEDS_REPAIR`.
2. En T02 se fija la preparación acústica. Para voz generada o importada, el trabajo de Audio ejecuta la medición local de T03, conserva el manifiesto y la alineación, y registra duración y diagnósticos. Sin voz, T03 conserva la duración declarada.
3. `creative.compose` recibe la narrativa, las afirmaciones verificadas y los intervalos de voz de T03 antes de reservar el turno. Estos datos fijan el contexto de planificación audiovisual de escenas en el flujo ordinario. Para aprobar o renderizar el mismo plan se reutiliza el audio medido. Si cambia la voz o la pista, genera un plan nuevo para medirla de nuevo antes de componer.

La política se aplica a nuevas producciones Asistido 1.3.0. Las producciones anteriores conservan su workflow, y los planes manuales, de plantilla o reutilizados conservan su ruta de render. La activación del plan cinematográfico por lotes, su sincronización y su Creative Brain de CP-03/04 siguen teniendo su alcance controlado. SSML, énfasis por palabra y mezclas personalizadas siguen diferidos.
