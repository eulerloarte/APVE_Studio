# APVE Generator · Especificación funcional

Esta copia carecía de una especificación maestra previa. El documento registra los contratos y el estado verificable de Generator hasta CP-06. [Plan de fases](PLANS.md) · [Mapa de contextos](backend/docs/architecture/context-map.md)

## Producción audiovisual

Un proyecto agrupa producciones. El Production Brief especifica propósito, duración, modalidad y restricciones. Production administra el flujo de trabajos y revisiones. Registry selecciona versiones y fija snapshots. El Creative Plan describe el resultado creativo, Scene Compiler emite Video DSL y el renderer convierte el DSL en un medio con huella. Quality verifica el resultado. Manual y Plantilla conservan sus rutas deterministas sin proveedor creativo.

Un brief asistido puede declarar varias tipologías visuales en `narrativeProfile.typologies`. Las cuatro tipologías activas son `tecnico-consola`, `historia-tecnologica`, `comparativa-negocios` y `analisis-y-guia`. La selección orienta narrativa y composición. Las equivalencias históricas se aplican al recuperar contexto y preservan los documentos versionados. [Taxonomía de CP-01](backend/docs/audits/cp-01/README.md#tipologías-de-nicho)

La planificación secuencial controlada reúne narrativa, Claims Ledger, reloj editorial, dirección global, asignaciones, shots, sincronización y ensamblaje T08. Su Creative Brain documenta las decisiones y los Quality Gates con referencias a los artefactos que determinan el resultado. El benchmark real y la decisión de retirar `creative.plan` quedan pendientes. [Ensamblaje y Creative Brain](backend/docs/audits/cp-04/README.md) · [Estado de CP-05](backend/docs/audits/cp-05/README.md)

## Conocimiento creativo

Después de verificar el Quality Gate final de una producción controlada completada, el operador puede extraer candidatos desde la revisión estructurada. Registry guarda versión, huella, procedencia, licencia, alcance de proyecto y dependencias. La recuperación requiere estado `APPROVED`, revisión humana explícita y compatibilidad vigente. Una revocación impide recuperaciones nuevas. El acceso creativo normal retiene sus permisos, proveedor y presupuesto.

La selección usa tipología, etapa, propósito de StoryBeat, escena, estilo, capacidades y recursos vigentes según los datos disponibles. Context Builder agrega fragmentos pertinentes como datos no confiables. Una receta de título completamente compatible se materializa con parámetros del brief vigente y evita el turno local de composición. Los recibos registran el patrón y la decisión para el Creative Brain. El alcance habilitado es el recorrido controlado y la prueba de reutilización entre producciones del mismo proyecto. [Arquitectura y operación de CP-06](backend/docs/audits/cp-06/README.md)
