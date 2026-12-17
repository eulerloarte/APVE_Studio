# ADR 004 — Inteligencia creativa y audio local

Estado aceptado para la arquitectura. La selección de proveedores de audio queda sujeta a mediciones.

La ejecución creativa usa Codex SDK con la autenticación autorizada del operador. Una política determinista decide cuándo reutilizar plantillas, componer assets aprobados, reservar una consulta creativa o tramitar una solicitud de recurso. Los resultados estructurados pasan por validación y pueden repararse localmente dentro de un presupuesto. Los modos manual y de plantilla permanecen disponibles cuando la sesión creativa está ausente.

El audio se procesa localmente. El workflow intenta alinear una narración con su guion conocido. WhisperX realiza ASR cuando se necesita transcribir una grabación. Kokoro, Piper, el alineador de WhisperX y Montreal Forced Aligner se evalúan según calidad de voz, licencias, recursos, cobertura y precisión temporal en español. El informe del benchmark identifica el entorno y cualquier modelo que quede pendiente de ejecución.
