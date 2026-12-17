# APVE · Despliegue de workers D00–D04

## D00 · Diagnóstico

Compose administraba Studio, API y RabbitMQ. El repositorio ya implementaba cuatro procesos independientes. Narrativa y composición son rutas del Creative Worker. El preflight del 14 de diciembre de 2026 (Lima) encontró un consumidor de resultados en la API, cero consumidores de trabajos y cero mensajes listos o sin confirmar, incluidas las colas de errores. Una transacción de solo lectura en `apve` encontró cero trabajos `PENDING` o `LEASED` y cero entradas de outbox sin publicar. La búsqueda de procesos en Windows y WSL no encontró workers nativos que hubiera que drenar.

Docker Desktop ejecuta contenedores Linux sobre WSL2. Se observaron 12 CPU lógicas y 15,56 GiB de RAM visibles para Docker, 32 GiB en Windows y una GTX 1650 de 4 GiB con driver 576.28. Los adaptadores actuales de audio usan CPU e int8 y el renderer usa ANGLE por software. El despliegue asigna CPU y memoria a cada proceso sin reservar la GPU. [Docker Desktop GPU](https://docs.docker.com/desktop/features/gpu/)

PostgreSQL central sigue siendo `postgres_central` (PostgreSQL 16.14 verificado), base `apve`, rol de ejecución `apve_app`, puerto interno `5432`, puerto publicado `5433` y red Docker externa `red-central-infra`. La API usa el DNS y el puerto internos. El preflight solo leyó las tablas de producción de APVE.

## Topología

```mermaid
flowchart LR
    B[Navegador local] -->|127.0.0.1:3001| S[Studio]
    B -->|127.0.0.1:8000| A[API y Production Orchestrator]
    S -. Interfaz .-> A
    subgraph Default[Red privada de Compose]
        C[Creative Worker]
    end
    subgraph Media[Red interna sin salida exterior]
        P[Audio Worker]
        R[Rendering Worker]
        Q[Quality Worker]
    end
    A <-->|Comandos y resultados| M[RabbitMQ]
    M <-->|plan · narrative · compose| C
    M <-->|generate · align| P
    M <-->|compile · preview · final| R
    M <-->|validate| Q
    C & P & R & Q -->|HTTP interno · leases · disponibilidad| A
    A -->|red-central-infra · 5432| PG[(postgres_central / apve)]
    C -->|Sesión autorizada| O[Codex SDK]
    C -->|Token bajo lease| A
    C -->|Narrativa autorizada| G[ChatGPT]
    A -. OAuth .-> G
    A --> V[(Credenciales ChatGPT)]
    C --> H[(CODEX_HOME dedicado)]
    A & C & P & R & Q --- F[(var/media)]
    P & A --- L[(var/models · solo lectura)]
```

| Servicio | Entrypoint | Dependencias y credenciales | Datos | Límite inicial |
| --- | --- | --- | --- | --- |
| `creative` | `backend/workers/creative/src/worker.ts` | Node 24, Codex CLI/SDK 0.172.0, Skill Resolver, RabbitMQ y API. Sesión de Codex y credencial interna de la API. | `var/media` y directorio privado de sesión dedicado | 1,5 CPU, 1 GiB y una inferencia concurrente |
| `audio` | `backend/workers/audio/main.py` | Python 3.12, Piper 1.8.0, WhisperX 3.8.6, PyTorch CPU 2.8.0, FFmpeg/FFprobe. RabbitMQ y API. | `var/media` y caché preinstalada de Piper, CTC, ASR y NLTK | 3 CPU, 4 GiB y un trabajo concurrente |
| `rendering` | `backend/workers/rendering/src/worker.ts` | Node 24, Remotion 4.0.547, Chromium, React, Three.js y fuentes del bundle. RabbitMQ y API. | `var/media`, incluido el directorio `cache/video` | 4 CPU, 5 GiB, 512 MiB de memoria compartida y concurrencia de render de 2 |
| `quality` | `backend/workers/quality/run.py` | Python 3.12 y FFmpeg/FFprobe. RabbitMQ y API. | `var/media`, incluidos reportes `quality.json` | 1 CPU, 1 GiB |

Los cuatro servicios esperan salud inicial de la API y RabbitMQ. El Orchestrator mantiene el orden de trabajos. Un healthcheck verde del contenedor acredita un reporte reciente aceptado por la API. El pulso vive en un `tmpfs` que se vacía al reiniciar, para que el status anterior no pueda satisfacer el arranque siguiente. La disponibilidad funcional continúa dependiendo de la topología y los consumidores de RabbitMQ y de los checks de almacenamiento, herramientas, voz y proveedores de la aplicación.

El montaje común apunta a la misma ruta Linux en cada servicio. Las referencias de artefactos siguen siendo URI relativas verificadas por el almacenamiento existente. La consulta de solo lectura encontró 65 artefactos registrados y cero rutas absolutas. Planes y revisiones conservan sus registros en PostgreSQL y sus artefactos en el directorio compartido. El corte conserva los bind mounts, el volumen de RabbitMQ y el volumen privado de ChatGPT. Las imágenes excluyen credenciales, modelos y producciones del contexto accesible del build. Los workers usan UID 10001, sin capacidades Linux adicionales ni puertos publicados.

Audio conserva Piper y WhisperX en el bind de solo lectura. NLTK 3.10.4 rechazó las tablas Punkt de ese bind por los permisos Linux que presenta Windows. En cada arranque se copian las cuatro tablas españolas del caché autorizado al directorio privado de ejecución, con permisos `0700` para directorios y `0600` para tablas. NLTK conserva su control de permisos y los pesos permanecen en el caché del host.

Rendering usa Chromium Headless Shell, compatible con el modo headless que selecciona Remotion 4.0.547. El primer fixture 3D falló porque ANGLE no pudo crear un contexto WebGL en la VM sin GPU asignada. La imagen fija `APVE_RENDER_GL=swangle` para usar SwiftShader sobre ANGLE en CPU. El modo nativo conserva ANGLE, y el backend gráfico forma parte de la clave de caché. La versión fijada de Remotion lanza Chromium con sus flags estándar, incluidos `--no-sandbox` y `--disable-setuid-sandbox`. El aislamiento del proceso de render en este despliegue depende del contenedor sin privilegios y de su red interna. [Chromium Headless](https://chromium.googlesource.com/chromium/src/%2Bshow/HEAD/headless/README.md) · [Opciones gráficas de Remotion](https://www.remotion.dev/docs/chromium-flags#--gl)

## Autenticación

- Codex. La CLI nativa reconoció la sesión de ChatGPT basada en archivo. Para aislar los entornos se provisionó un directorio dedicado fuera del proyecto con permisos heredados únicamente del operador y SYSTEM en NTFS. Se reutilizó el archivo de autenticación existente. El TOML de Windows y los demás datos de la CLI quedaron en su ubicación original. El montaje permite la renovación oficial y persiste al reemplazar el contenedor. El adaptador propaga la ruta como `CODEX_HOME` al SDK y a la CLI. [Autenticación Codex](https://learn.chatgpt.com/docs/auth) · [Configuración de Codex](https://learn.chatgpt.com/docs/config-file/config-advanced)
- ChatGPT narrativo. La API informó `authorized` y `CHATGPT_READY`. La sesión OAuth y su renovación continúan en la API y su volumen persistente. Creative solicita un token temporal usando su lease. El callback de Studio conserva su origen de loopback. La verificación de estado no acredita un turno real ni un permiso de inferencia.
- Operación. Usa una sola instancia de Creative para cada sesión. Mantén desactivado su proceso nativo durante la operación en Docker. La verificación de estado durante la operación se hace a través de la API y evita abrir otra CLI contra la misma sesión.

## Arranque y recuperación

`COMPOSE_FILE` en `.env` combina `compose.yaml` y `compose.backend.yaml`. `var/media`, la caché de modelos y el directorio privado de Codex deben existir antes de iniciar los servicios que los montan. Usa `APVE_CODEX_CONTAINER_HOME` para seleccionar el directorio en el host.

```powershell
docker compose config --quiet
docker compose config --services
docker compose up -d --wait
docker compose ps
docker compose logs --tail 80 creative audio rendering quality
docker compose exec rabbitmq rabbitmqctl list_queues -p apve name consumers messages_ready messages_unacknowledged
docker compose stop rendering
docker compose up -d --no-deps --wait rendering
```

Para repetir el preflight del host auditado, consulta las colas con el comando anterior y toma una lectura de trabajos y outbox en la base de APVE.

```powershell
docker exec postgres_central psql -X -At -U apve_app -d apve -c "BEGIN READ ONLY; SELECT (SELECT count(*) FROM production.jobs WHERE status IN ('PENDING','LEASED')), (SELECT count(*) FROM production.outbox_events WHERE published_at IS NULL); ROLLBACK;"
```

El resultado del corte debe ser `0|0`, con cero entregas listas o sin confirmar y cero consumidores previos de las rutas que van a cambiar. Registra y drena los trabajos activos si los hubiera. Para revertir un worker a su ejecución nativa, detén primero su servicio Compose, confirma que su consumidor desapareció y verifica el mismo preflight antes de iniciar el proceso nativo con sus scripts vigentes.

Antes de mover o reiniciar un consumidor durante la operación, revisa las entregas sin confirmar y los leases activos. Un cierre detiene el consumidor y deja que el broker y el Orchestrator recuperen entregas o leases según sus reglas vigentes. Para reconstruir solo un worker, usa `docker compose build <servicio>` seguido de `docker compose up -d --no-deps --wait <servicio>`. Para apagar el conjunto, usa `docker compose stop`. Los scripts nativos quedan disponibles para diagnóstico después de detener sus equivalentes.

En este Docker Desktop, la exportación completa de la imagen Audio con el compresor de Compose tardó 9 min 20 s. La exportación alternativa con zstd genera la misma imagen de ejecución desde el mismo Dockerfile y solo cambia la compresión de las capas.

```powershell
docker buildx build -f backend/infrastructure/docker/media-workers.Dockerfile --target audio -t apve-audio:local --output 'type=image,store=true,compression=zstd,compression-level=1' .
```

Si la sesión de Codex vence, detén `creative` y ejecuta la autenticación oficial con código de dispositivo dentro del contenedor. Completa la autorización en tu navegador. La variante de estado consulta la sesión sin abrir un turno.

```powershell
docker compose stop creative
docker compose run --rm --no-deps -e CODEX_HOME=/var/lib/apve/codex creative ./node_modules/.bin/codex -c 'cli_auth_credentials_store="file"' -c 'forced_login_method="chatgpt"' login --device-auth
docker compose run --rm --no-deps creative node --import tsx src/login.ts status
docker compose up -d --no-deps --wait creative
```

Para recuperar ChatGPT narrativo, usa **Configuración → Conectar ChatGPT** en Studio. La API conserva la sesión en su volumen existente.

## Pruebas reproducibles

```powershell
pnpm bootstrap
pnpm --filter @apve/contracts run check
pnpm openapi:check
$env:VITEST_MAX_WORKERS = '1'
$env:TURBO_ENV_MODE = 'loose'
pnpm check
pwsh -NoProfile -File backend/docs/audits/worker-deployment/verify-messaging.ps1
pwsh -NoProfile -File backend/docs/audits/worker-deployment/verify-media.ps1 audio
pwsh -NoProfile -File backend/docs/audits/worker-deployment/verify-media.ps1 rendering
pwsh -NoProfile -File backend/docs/audits/worker-deployment/verify-media.ps1 quality
```

La prueba de RabbitMQ usa únicamente el broker desechable de `compose.test.yaml` y publica un comando y un resultado simulados. Los fixtures multimedia usan contenedores sin red y guardan la evidencia en `var/evidence/deployment/`. El stack operativo solo se usó para inspección y comprobaciones de consumidores y salud.

| Fase | Evidencia observada |
| --- | --- |
| D01 · Creative | Imagen compilada, directorio de skills incluido y sesión utilizable en UID 10001. La CLI validó la cuenta y consultó sus límites vía app-server. Después de recrear API y Creative, ChatGPT narrativo seguía autorizado y Codex reportó nueve modelos y cero diagnósticos para composición. |
| D02 · Audio | Imagen compilada. `torch 2.8.0+cpu`, CUDA sin asignar, cuatro perfiles de voz y reporte de transcripción disponible. El fixture offline produjo 8 459 875 μs, manifiesto, subtítulos y 13 de 14 entradas con marcas de tiempo. El caso importado de duración incompatible dio `BLOCKED_DURATION`. [Evidencia de Audio](../../../../var/evidence/deployment/eec4f2b638ab432198ff7f1f4e5b6900/) |
| D03 · Rendering | Chromium Headless Shell 156.0.8078.149. El DSL contiene las pistas de tipografía y ciudad procedural. El render offline produjo H.264 de 16 fotogramas a 432 × 768. Un contenedor nuevo recuperó el clip del caché con el mismo SHA-256. [DSL compilado](../../../../var/evidence/deployment/066bc38c4f264546b3453f24a6978d57/compiled.json) · [Fotograma](../../../../var/evidence/deployment/066bc38c4f264546b3453f24a6978d57/sample.png) |
| D04 · Quality | Imagen compilada. El Quality Gate vigente aprobó el MP4 con narración y rechazó la variante con pista codificada pero silenciosa mediante `AUDIO_SILENCE`. [Aprobación](../../../../var/evidence/deployment/9a0a4c44209945a1a8adf67a8649081a/passed.json) · [Rechazo](../../../../var/evidence/deployment/9a0a4c44209945a1a8adf67a8649081a/failed.json) |

El arranque unificado dejó siete servicios saludables y Studio respondió HTTP 200 en el puerto 3001. RabbitMQ reportó un consumidor por cada una de las nueve rutas de trabajo y uno de resultados en la API. Todas las colas estaban vacías y sin entregas sin confirmar. Se reinició Quality de forma independiente y se confirmó un nuevo pulso y un consumidor activo. API y Rendering conservaron sus procesos. La base `apve` conservaba 65 artefactos, con cero trabajos activos o pendientes y cero entradas de outbox sin publicar. Se verificó que cada worker corre sin privilegios adicionales, que el montaje de Codex pertenece a Creative y que el volumen de ChatGPT pertenece a la API. La red de los tres workers multimedia figura como interna.

Pasaron `pnpm bootstrap`, JSON Schema, OpenAPI y `pnpm check` completo, incluido el build de Studio y la rueda Python. Pasaron 134 pruebas TypeScript y 169 pruebas Python. En el primer intento, el puente Node/Python de los fixtures cinematográficos agotó su tiempo de espera en Windows. El segundo intento usó un proceso de Vitest y completó los casos cinematográficos, incluidos MANUAL y TEMPLATE con cero llamadas creativas. RabbitMQ aislado confirmó binding, consumidor, envío y recepción. Pasaron cinco pruebas Playwright de Studio con servicios simulados.

Quedó pendiente la suite de integración del Orchestrator que requiere PostgreSQL aislado. La única instancia habilitada para este trabajo fue el PostgreSQL central de APVE, inspeccionado en solo lectura. El flujo creativo simulado se verificó por etapas, incluido el handoff CP-04 de audio medido al compilador. Quedaron fuera de la verificación los turnos reales de Codex y ChatGPT. La prueba de aislamiento con Bubblewrap encontró que el seccomp de Docker Desktop bloquea la creación de un namespace de usuario. Creative conserva la política vigente que deshabilita las herramientas de shell y su prueba de sesión remota pasó con ese mismo perfil.

## Seguimiento del 15 de diciembre · sandbox de Creative

Docker Engine 29.2.0 rechazó las llamadas que Bubblewrap necesita para preparar los namespaces y montar la raíz del sandbox. Creative usa ahora [un perfil seccomp propio](../../../infrastructure/docker/creative-seccomp.json) derivado del perfil de esa versión del motor. Se conservaron las reglas del perfil original y se agregaron solo las operaciones observadas para crear los namespaces anidados y montar su raíz. Las llamadas con argumentos visibles se acotaron, incluido el remount de solo lectura con `MS_NOATIME` que requiere el bind de Windows. El servicio sigue usando UID 10001, `cap_drop: ALL`, `no-new-privileges` y el perfil de Codex `apve-read` con herramientas de shell desactivadas. Los demás servicios conservan sus perfiles. [Perfil base de Moby](https://github.com/moby/moby/blob/docker-v29.2.0/vendor/github.com/moby/profiles/seccomp/default.json) · [Licencia](../../../infrastructure/docker/creative-seccomp.LICENSE) · [Permisos de Codex](https://learn.chatgpt.com/docs/permissions)

En contenedores sin red y con datos sintéticos, el proceso dentro de Bubblewrap leyó el archivo permitido, rechazó lecturas fuera del montaje, rechazó escrituras y careció de acceso al listener exterior al namespace. El SDK inició un turno local con el mismo tipo de bind de Windows que usa el servicio. La prueba terminó por tiempo de espera dentro del contenedor aislado, sin un turno real del proveedor. Una configuración con el perfil base dejó una reproducción negativa del error de creación de namespace.

El log de Windows confirmó suspensión del host entre 21:28:07 y 21:29:09 del 14 de diciembre (Lima). La última renovación del lease había sido a las 21:28:06. Al reanudar, la API devolvió 409 porque el lease de 60 segundos había vencido. Durante la recuperación se solicitó mantener Windows activo frente a suspensión por inactividad desde el proceso de monitoreo. La solicitud es temporal y el lease conserva su vencimiento. [API de energía de Windows](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-setthreadexecutionstate)

El ajuste del presupuesto de «IA» se aplicó exclusivamente a su registro existente y quedó registrado como `production.budget_adjusted`. Conservó las tres reservas previas, el modelo, el nivel de razonamiento y la narrativa validada. El límite pasó de 3 a 5 reservas, de 24 000 a 50 000 tokens de referencia y de 360 a 900 segundos acumulados. El máximo por turno pasó de 120 a 300 segundos. Se verificó un respaldo adicional de `apve` antes de escribir la modificación.

Codex SDK completó la composición real en Docker en 85,7 segundos y se guardó el plan asistido v1 de «IA». Audio generó la voz y la alineación. La compilación reveló una incompatibilidad con el nombre de cámara `static`. El compilador ahora lo materializa como `camera.fixed`, preserva el objetivo de la cámara y conserva el bloqueo para presets desconocidos. El plan registrado conserva su contenido y su versión. Se verificó la compilación de ese plan con su manifiesto y se agregó una prueba de regresión. [Compilador](../../../packages/scene-compiler/src/index.ts) · [Prueba](../../../packages/scene-compiler/tests/compiler.test.ts)

La ejecución 7 reutilizó el plan v1 y completó «IA» en el proyecto Euler el 15 de diciembre a las 07:41:29 (Lima). Durante la vista previa, Windows registró otra suspensión entre las 00:31:24 y las 07:06:44. La vista previa se recuperó en el segundo intento del mismo trabajo y el render final completó en el primero. El proyecto conservó siete producciones y «IA» conservó cinco reservas creativas. El control de calidad aprobó el MP4 final sin hallazgos, con vídeo H.264 de 1080 × 1920 a 30 fps y audio AAC. `ffprobe` confirmó una duración de 75,435 s y el SHA-256 del archivo local coincidió con el artefacto registrado. [MP4 final](../../../../var/media/jobs/f354694c-274e-4022-9235-17128bdaeaff/1/final.mp4) · [Control de calidad](../../../../var/media/jobs/e2966f2a-7106-446d-9a0b-15bf4eac2bcd/1/quality.json)

## Archivos de la fase

| Archivos | Motivo |
| --- | --- |
| [compose.backend.yaml](../../../../compose.backend.yaml), [.env.example](../../../../.env.example) | Servicios independientes, URL internas, redes, recursos, montajes, salud y arranque unificado. La copia local de `.env` configura los dos manifiestos de Compose. |
| [workers.Dockerfile](../../../infrastructure/docker/workers.Dockerfile), [exclusiones de build](../../../infrastructure/docker/workers.Dockerfile.dockerignore) | Runtime Node compartido, etapas Creative y Rendering y contextos acotados de construcción. |
| [media-workers.Dockerfile](../../../infrastructure/docker/media-workers.Dockerfile), [exclusiones de build](../../../infrastructure/docker/media-workers.Dockerfile.dockerignore), [audio-entrypoint.sh](../../../infrastructure/docker/audio-entrypoint.sh) | Runtime Python/FFmpeg compartido y preparación privada del tokenizador de Audio. |
| [api.py](../../../src/apve/bootstrap/api.py) | Acepta el nombre `api` de Compose para las llamadas internas de los workers. |
| [mensajería Node](../../../packages/messaging/src/index.ts), [mensajería Python](../../../src/apve/infrastructure/messaging/worker.py), [Audio](../../../workers/audio/main.py), [Quality](../../../workers/quality/run.py) | Pulso tras un reporte aceptado y gestión de SIGTERM en los entrypoints Python. |
| [render.ts](../../../workers/rendering/src/render.ts), [Rendering](../../../workers/rendering/src/worker.ts) | Selección y comprobación del backend gráfico de Chromium y su incorporación a la caché existente. |
| [verify-messaging.ps1](verify-messaging.ps1), [verify-media.ps1](verify-media.ps1), [README.md](../../../../README.md), [PLANS.md](../../../../PLANS.md) | Evidencia reproducible y procedimiento operativo del despliegue. |
