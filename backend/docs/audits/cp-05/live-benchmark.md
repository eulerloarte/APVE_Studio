# CP-05 · Habilitación del benchmark real

## Capacidad verificada

| Acceso | Estado para CP-05 |
| --- | --- |
| `CODEX_SDK` 0.172.0 con inicio de sesión en ChatGPT | El adaptador recibe el uso al completar un turno. `TurnOptions` admite cancelación y esquema de salida. La interfaz instalada carece de un tope previo de salida que incluya razonamiento. La ventana de contexto y el umbral de compactación regulan el contexto. [Adaptador de APVE](../../../workers/creative/src/provider.ts#L234) · [Referencia de configuración de Codex](https://learn.chatgpt.com/docs/config-file/config-reference) |
| ChatGPT Plan Usage mediante OAuth | La vista previa oficial marca `max_output_tokens` como incompatible incluso al acceder a Responses por la API pública o mediante Codex app-server. La ruta existente en APVE es narrativa. [Límites del plan](https://developers.openai.com/siwc/token-sharing-open-source/preview-limitations) · [Adaptador de APVE](../../../workers/creative/src/chatgpt.ts#L87) |
| API de OpenAI con credencial de proyecto | La API pública cuenta la entrada antes de generar y permite fijar `max_output_tokens`, incluido el razonamiento. Devuelve el uso en el recibo de Responses. Su facturación es independiente de ChatGPT. La opción requiere elección y autorización explícitas como proveedor principal y un adaptador del benchmark. [Conteo de tokens](https://developers.openai.com/api/docs/guides/token-counting) · [Tope y recibo de Responses](https://developers.openai.com/api/reference/resources/responses/methods/create) · [Facturación de la API](https://developers.openai.com/api/docs/quickstart) |

El `--live` actual valida el manifiesto y se detiene por falta de límites. El contrato acepta `CODEX_SDK` y `CHATGPT`. El identificador propuesto `OPENAI_RESPONSES` aún requiere incorporarse al contrato y al runner. [Contrato actual](../../../workers/creative/benchmark/authorization.py#L13) · [Entrada actual del benchmark](../../../workers/creative/benchmark/cp05.py#L414)

## Controles propuestos para el adaptador

1. Fijar el identificador, la huella del manifiesto y la configuración real de la corrida. Ambas arquitecturas usan el mismo acceso, modelo, esfuerzo, tope de salida por tipo de turno y configuración del protocolo. Ejecutar primero el piloto B02 con BC03 y BC06 y concurrencia uno. Conservar separada la evidencia simulada.
2. Antes de cada intento, verificar vigencia, proveedor, límites restantes y una única ejecución activa por identificador. Contar la entrada por la API con el mismo modelo, instrucciones, datos y esquema que se usarán en la generación. Reservar la entrada contada más el tope de salida antes de enviar la generación. Registrar de forma persistente el presupuesto y la reserva en el entorno aislado, incluidos los reinicios.
3. Enviar la generación con `max_output_tokens`, sin herramientas ni reintentos automáticos de transporte. Registrar el preconteo y cada intento de generación como peticiones al proveedor y reportar las inferencias por separado. Las reparaciones pasan por el mismo control. Desglosar preconteo, generación y planificación total en la evidencia de latencia.
4. Conciliar la reserva con `usage.total_tokens` y sus componentes de entrada y salida. Los tokens de razonamiento forman parte de la salida y los cacheados forman parte de la entrada. Una salida incompleta con recibo se contabiliza y queda registrada como tal. Una respuesta sin recibo, un total incoherente o una interrupción con consumo incierto deja la reserva comprometida y detiene la corrida. [Conteo y composición del uso](https://developers.openai.com/api/docs/guides/token-counting) · [Razonamiento y salidas incompletas](https://developers.openai.com/api/docs/guides/reasoning)

Antes del piloto, las pruebas con dobles deben cubrir el límite de peticiones y tokens, expiración entre preconteo y generación, persistencia tras reinicio, corte sin recibo, salida incompleta y bloqueo de un segundo proceso con el mismo identificador. El ledger Python actual contabiliza reservas en memoria. [Ledger actual](../../../workers/creative/benchmark/authorization.py#L52)

## Datos que debe suministrar el operador

| Dato | Uso |
| --- | --- |
| Proveedor principal | Confirmar si se autoriza evaluar la API de OpenAI con un proyecto dedicado. La autorización final identifica ese proveedor en `allowedProviders`. |
| Alcance | Confirmar el piloto B02 de cuatro producciones o definir otra etapa del protocolo. El piloto simulado hizo diez inferencias. Con el preconteo propuesto, ese recorrido implicaría veinte peticiones al proveedor. La cifra sirve para dimensionar el piloto y puede variar con los resultados reales. [Piloto simulado](evidence/pilot.json) |
| Límites | Indicar `maxProviderCalls` y `maxTotalTokens`. La propuesta cuenta preconteos e intentos de generación en el primero, incluidas reparaciones y peticiones fallidas. El segundo cubre entrada y salida total, incluido razonamiento. Para la API de proyecto, indicar también el gasto máximo en USD para fijarlo en la configuración de la corrida. |
| Configuración de comparación | Indicar modelo y esfuerzo de razonamiento preferidos, o delegar su propuesta. Con el modelo elegido se puede proponer un tope de salida ajustado a los contratos y calcular el peor caso de coste antes del envío. |
| Identidad y vigencia | El manifiesto final lleva `authorized: true`, un `benchmarkRunId` único, `expiresAt` con zona horaria y `allowPaidFallback: false`. |

El proyecto dedicado puede identificarse por un alias local. La credencial se configura localmente y permanece fuera del manifiesto y de la evidencia. Esta revisión consultó documentación pública y código local. El adaptador real, las pruebas de consumo y la aceptación de la migración siguen pendientes.
