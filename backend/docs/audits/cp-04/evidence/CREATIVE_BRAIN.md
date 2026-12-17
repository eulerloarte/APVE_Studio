# Creative Brain

## Identificación, revisión y configuración

```json
{
  "planVersion": 1,
  "productionId": "ed01bd85-de65-4deb-a05f-96aae2cfeea8"
}
```

## Production Brief y tipología

```json
{
  "brief": {
    "audience": "Equipo APVE",
    "audioMode": "none",
    "creativeSettings": {
      "audiovisualProvider": "CODEX_SDK",
      "concurrency": 1,
      "narrativeProvider": "CODEX_SDK",
      "schemaVersion": "1.0.0",
      "timeoutSeconds": 120
    },
    "executionPolicy": "REVIEW_REQUIRED",
    "language": "es",
    "mode": "ASSISTED",
    "objective": "Verificar órdenes",
    "schemaVersion": "1.0.0",
    "script": "  La prueba conserva este guion. ",
    "targetDurationSeconds": 2,
    "topic": "Control de entrega"
  },
  "derived": {
    "aspectRatio": "9:16",
    "targetUs": 2000000,
    "unavailable": [
      "named-emphasis",
      "ssml",
      "timed-effects",
      "custom-mix",
      "caption-render-placement"
    ]
  },
  "preferences": {
    "captions": {
      "enabled": true,
      "maxCharacters": 42
    },
    "factualPolicy": "REPORT",
    "format": {
      "aspectRatio": "9:16",
      "fps": 30,
      "height": 1920,
      "width": 1080
    },
    "mix": "off",
    "speed": 1
  },
  "requiredConstraints": {
    "audioMode": "none",
    "constraints": [],
    "durationStrict": true,
    "toleranceUs": 1000000
  },
  "schemaVersion": "1.0.0"
}
```

## Guion, StoryBeats y Claims Ledger

```json
{
  "claims": [],
  "classifications": [],
  "relations": [],
  "script": "  La prueba conserva este guion. ",
  "storyBeats": [
    {
      "concepts": [
        "Control de entrega"
      ],
      "constraints": [],
      "datasetIds": [],
      "entities": [],
      "estimatedDurationSeconds": 2.0,
      "id": "beat-1-1",
      "narrativePurpose": "Verificar órdenes",
      "segmentIds": [
        "script-0-33",
        "objective-0-17"
      ]
    }
  ]
}
```

## Narración y referencias temporales

```json
{
  "speech": {
    "budget": {
      "estimatedUs": 0,
      "spokenWordCount": 0,
      "targetUs": 2000000,
      "toleranceUs": 1000000,
      "wordsPerMinute": 150
    },
    "narrativeRevision": 1,
    "revision": 1,
    "scenes": [],
    "schemaVersion": "1.0.0",
    "script": {
      "editorial": "",
      "pronunciation": [],
      "spoken": "",
      "words": []
    }
  },
  "timeline": {
    "audioMode": "none",
    "diagnostics": [],
    "durationUs": 2000000,
    "schemaVersion": "1.0.0",
    "speechRevision": 1,
    "status": "READY"
  }
}
```

## Dirección cinematográfica

```json
{
  "beats": [
    {
      "beatId": "beat-1-1",
      "claimIds": [],
      "visualEvent": "Verificar órdenes"
    }
  ],
  "constraints": [],
  "entities": [],
  "format": {
    "fps": 30,
    "height": 1920,
    "safeInset": 0.12,
    "width": 1080
  },
  "id": "cp04-direction",
  "rhythm": "Pausa controlada",
  "scenes": [
    {
      "beatIds": [
        "beat-1-1"
      ],
      "constraints": [],
      "continuity": "editorial",
      "directionId": "cp04-direction",
      "requirementIds": [
        "requirement-1"
      ],
      "sceneId": "scene-1",
      "shots": [
        {
          "beatIds": [
            "beat-1-1"
          ],
          "framing": "Encuadre frontal",
          "id": "scene-1-main",
          "slots": [
            {
              "actions": [],
              "capabilities": [
                "title"
              ],
              "id": "title",
              "purpose": "Presentar el tema",
              "textRationale": "El título identifica el tema sobre el fondo de la escena."
            }
          ],
          "weight": 1
        }
      ],
      "typologies": [
        "divulgacion"
      ]
    }
  ],
  "style": "Editorial"
}
```

## Scene Requirements y Visual Intent

```json
[
  {
    "anchorIds": [],
    "concepts": [
      "Control de entrega"
    ],
    "constraints": [],
    "datasetIds": [],
    "id": "requirement-1",
    "narrativePurpose": "Verificar órdenes",
    "schemaVersion": "1.0.0",
    "segmentIds": [
      "script-0-33",
      "objective-0-17"
    ],
    "storyBeatIds": [
      "beat-1-1"
    ],
    "targetDurationSeconds": 2.0
  }
]
```

## Recursos, estrategias y Scene Recipes

```json
[
  {
    "missing": [],
    "sceneId": "scene-1",
    "slots": [
      {
        "contentHash": "08324e7cc4fb133430af35bd0306c6ef9883ef79067c329cc8ff5f4c1860bb0e",
        "dependencyRefs": [],
        "resource": {
          "componentId": "typography.animated-title",
          "version": "1.0.0"
        },
        "shotId": "scene-1-main",
        "slotId": "title"
      }
    ],
    "strategy": "B"
  }
]
```

## Escenas, shots y Scene Graph

```json
{
  "scenes": [
    {
      "datasetIds": [],
      "id": "scene-1",
      "layers": [],
      "narration": "  La prueba conserva este guion. ",
      "narrativePurpose": "Verificar órdenes",
      "narrativeTrace": {
        "delivery": "spoken",
        "requirementIds": [
          "requirement-1"
        ],
        "segmentIds": [
          "script-0-33"
        ],
        "shots": [
          {
            "id": "shot-1"
          }
        ],
        "storyBeatIds": [
          "beat-1-1"
        ]
      },
      "strategy": "composition",
      "targetDurationSeconds": 2.0
    }
  ],
  "shots": [
    {
      "actions": [],
      "beatIds": [
        "beat-1-1"
      ],
      "directionId": "cp04-direction",
      "id": "scene-1-main",
      "layers": [
        {
          "final": {
            "opacity": 1,
            "scale": 1,
            "x": 0.5,
            "y": 0.5
          },
          "initial": {
            "opacity": 1,
            "scale": 1,
            "x": 0.5,
            "y": 0.5
          },
          "props": {
            "text": "Control de entrega"
          },
          "resource": {
            "componentId": "typography.animated-title",
            "version": "1.0.0"
          },
          "slotId": "title"
        }
      ],
      "sceneId": "scene-1"
    }
  ]
}
```

## Personajes, objetos, cámaras e interacciones

```json
{
  "cameras": {},
  "entities": [],
  "interactions": {
    "scene-1-main": []
  }
}
```

## Acciones, animaciones y Semantic Anchors

```json
{
  "scene-1-main": {
    "actions": [],
    "layers": [
      {
        "final": {
          "opacity": 1,
          "scale": 1,
          "x": 0.5,
          "y": 0.5
        },
        "initial": {
          "opacity": 1,
          "scale": 1,
          "x": 0.5,
          "y": 0.5
        },
        "props": {
          "text": "Control de entrega"
        },
        "resource": {
          "componentId": "typography.animated-title",
          "version": "1.0.0"
        },
        "slotId": "title"
      }
    ]
  }
}
```

## Decisiones y justificaciones registradas

```json
[
  {
    "justification": "El título identifica el tema sobre el fondo de la escena.",
    "purpose": "Presentar el tema",
    "shotId": "scene-1-main",
    "slotId": "title"
  }
]
```

## Proveedores, skills y versiones

```json
[
  {
    "batches": [],
    "model": null,
    "provenance": "DETERMINISTIC",
    "provider": "LOCAL",
    "skills": [],
    "stage": "T00"
  },
  {
    "batches": [],
    "model": null,
    "provenance": "DETERMINISTIC",
    "provider": "LOCAL",
    "skills": [],
    "stage": "T01"
  },
  {
    "batches": [],
    "model": null,
    "provenance": "DETERMINISTIC",
    "provider": "LOCAL",
    "skills": [],
    "stage": "T02"
  },
  {
    "batches": [],
    "model": null,
    "provenance": "DETERMINISTIC",
    "provider": "LOCAL",
    "skills": [],
    "stage": "T03"
  },
  {
    "batches": [],
    "model": null,
    "provenance": "DETERMINISTIC",
    "provider": "LOCAL",
    "skills": [],
    "stage": "T04"
  },
  {
    "batches": [],
    "model": null,
    "provenance": "DETERMINISTIC",
    "provider": "LOCAL",
    "skills": [],
    "stage": "T05"
  },
  {
    "batches": [
      {
        "estimatedTokens": 2263,
        "id": "ae908886-2a8a-512d-a73f-2b9d9681a32d:batch-1",
        "reason": "production-scope",
        "shotIds": [],
        "skillIds": [
          "creative-director",
          "data-storytelling",
          "procedural-3d",
          "video-dsl"
        ]
      },
      {
        "estimatedTokens": 2398,
        "id": "ae908886-2a8a-512d-a73f-2b9d9681a32d:batch-2",
        "reason": "compatible-shots",
        "shotIds": [
          "scene-1-main"
        ],
        "skillIds": [
          "scene-planner",
          "creative-director",
          "procedural-3d",
          "video-dsl"
        ]
      }
    ],
    "model": "cp-04-simulated",
    "provenance": "SIMULATED",
    "provider": "CODEX_SDK",
    "skills": [
      {
        "contentHash": "efa6e348b58e299946ec4a65db5e89abfd743a6a53c1732d5446a27f614a5074",
        "id": "creative-director",
        "version": "1.0.0"
      },
      {
        "contentHash": "a8bad394c76127ab0f0ae61fa30f825a31154500c7e0cbd6fc87e1d829ff6e98",
        "id": "data-storytelling",
        "version": "1.0.0"
      },
      {
        "contentHash": "f5d52a123d49d917330e090e4929e9c33575408c0db7b0758353e34af41702b2",
        "id": "procedural-3d",
        "version": "1.0.0"
      },
      {
        "contentHash": "d41a6de11f6ac94bdd16ed5d7e66ff7804e4d10c9567774b27fb8361b63cd0d2",
        "id": "video-dsl",
        "version": "1.0.0"
      },
      {
        "contentHash": "b7fcabbcec3e3077f79542fb8d16b6b1e3e1d3876accb8277fec3c2801e4f5ee",
        "id": "scene-planner",
        "version": "1.0.0"
      }
    ],
    "stage": "T06"
  },
  {
    "batches": [],
    "model": null,
    "provenance": "DETERMINISTIC",
    "provider": "LOCAL",
    "skills": [],
    "stage": "T07"
  },
  {
    "batches": [],
    "model": null,
    "provenance": "DETERMINISTIC",
    "provider": "LOCAL",
    "skills": [],
    "stage": "T08"
  }
]
```

## Capacidades faltantes y restricciones

```json
{
  "constraints": [],
  "missing": {
    "scene-1": []
  },
  "reuse": "Las versiones y licencias deben verificarse en Registry para cada producción."
}
```

## Validación y Quality Gates

```json
{
  "coverage": {
    "covered": 1,
    "required": 1,
    "requirements": [
      {
        "requirementId": "requirement-1",
        "sceneId": "scene-1",
        "shotIds": [
          "scene-1-main"
        ],
        "status": "COVERED"
      }
    ]
  },
  "execution": {
    "COMPILING": {
      "artifact": {
        "byteSize": 1212,
        "id": "1c5f7efa-11de-4fb7-997e-5bbc46770265",
        "mediaType": "application/json",
        "sha256": "f60565d32c5ae3ae60f2de7881cee075ebe4fe4c7653505ec6fa023bf92274ca",
        "uri": "jobs/b3108b8a-e272-4468-95e5-bdb6e1fa2bc6/1/compiled.json"
      },
      "compiler": {
        "audioCodec": "aac",
        "codec": "h264",
        "compilerVersion": "1.0.0",
        "createdAt": "1970-01-01T00:00:00Z",
        "id": "render-d052d63922441cf01e2e79fc7313879e85a2516c52cff7f097a890ecfbd1eccd",
        "registrySnapshotId": "registry-fd553186145eb021a333942744f9102e6d14e3338084f7772b28988246c58506",
        "rendererVersion": "4.0.547",
        "schemaVersion": "1.0.0",
        "sourceHash": "d052d63922441cf01e2e79fc7313879e85a2516c52cff7f097a890ecfbd1eccd"
      }
    },
    "FINAL_VALIDATING": {
      "artifact": {
        "byteSize": 341,
        "id": "3849fa96-0cd8-48f7-b52f-9476b22182d7",
        "mediaType": "application/json",
        "sha256": "a3aa5196805fe5badb6831b47571b30369024fed2082469726b13a5c6f961835",
        "uri": "jobs/f359a2c1-9588-4a19-895a-f2f5537edafb/1/quality.json"
      },
      "report": {
        "artifactId": "2e0f25d4-a402-4949-9f40-3c6f167d402e",
        "durationInFrames": 60,
        "findings": [],
        "id": "21c0c708-3a10-4ef5-a3d4-ef8eec7684fb",
        "measurements": {
          "codec": "h264",
          "decodedAudioAndVideo": true,
          "durationSeconds": 2.005,
          "fps": 30.0,
          "height": 1920,
          "sampledFrames": 1,
          "width": 1080
        },
        "schemaVersion": "1.0.0",
        "status": "passed"
      }
    },
    "PREVIEW_RENDERING": {
      "artifact": {
        "byteSize": 130836,
        "id": "d327d4f7-0968-4070-ba30-0eebba13d5e4",
        "mediaType": "video/mp4",
        "sha256": "fb61b6b2965895e469a613bd7af9a2a66f41bd22cda4a181dadb8a33b4d810ce",
        "uri": "jobs/cd589dd4-d037-454c-bfd1-dedd407eebf0/1/preview.mp4"
      }
    },
    "QUALITY_CHECKING": {
      "artifact": {
        "byteSize": 339,
        "id": "29e2f7eb-2e97-499e-9052-638f1f4bf6fa",
        "mediaType": "application/json",
        "sha256": "07bf8b004c385fa926aa6c6cc6f78dde624cf4e375fad75e7fee5b15e6b386ec",
        "uri": "jobs/0f8e4ca6-9ffe-4005-a02a-d2270bda45f0/1/quality.json"
      },
      "report": {
        "artifactId": "d327d4f7-0968-4070-ba30-0eebba13d5e4",
        "durationInFrames": 60,
        "findings": [],
        "id": "bc57fa05-4917-41aa-9b1e-ebc9b1aaa060",
        "measurements": {
          "codec": "h264",
          "decodedAudioAndVideo": true,
          "durationSeconds": 2.005,
          "fps": 30.0,
          "height": 960,
          "sampledFrames": 1,
          "width": 540
        },
        "schemaVersion": "1.0.0",
        "status": "passed"
      }
    },
    "RENDERING": {
      "artifact": {
        "byteSize": 187152,
        "id": "2e0f25d4-a402-4949-9f40-3c6f167d402e",
        "mediaType": "video/mp4",
        "sha256": "61a262fe0f7dc10b4c05b044a7d633d95d725df553ee99bebff0faca9006973a",
        "uri": "jobs/734481c3-f6b0-4c6b-993d-c9e1c3023c75/1/final.mp4"
      }
    }
  },
  "structural": {
    "checks": [
      "checkpoint-lineage",
      "literal-fidelity",
      "factual-verification",
      "audio-and-duration",
      "requirements",
      "continuity",
      "registry",
      "semantic-anchors",
      "synchronization",
      "visual-coverage",
      "compiler-contract"
    ],
    "diagnostics": [],
    "perceptual": "REVIEW_REQUIRED",
    "semantic": "REVIEW_REQUIRED",
    "status": "VALIDATED"
  }
}
```

## Historial y referencias a artefactos estructurados

```json
{
  "checkpoints": [
    {
      "outputs": [
        {
          "contentHash": "573d34900f343c32279908e06ec3ba266db65dd3fc71fe4e2c84ff4768448444",
          "contract": "normalized-production-brief",
          "contractVersion": "1.0.0",
          "id": "0a83d11d-354b-5c36-beea-4ea56fcb83e0",
          "revision": 1
        }
      ],
      "revision": 1,
      "stage": "T00",
      "state": "VALIDATED",
      "workUnitId": "9859c64d-a53d-5566-b3d9-3630a9a05423"
    },
    {
      "outputs": [
        {
          "contentHash": "ce5f3ad6c9c4817bc39b3515bbf58266d90c046c76a8077edb1906408adca0ad",
          "contract": "narrative-plan",
          "contractVersion": "1.0.0",
          "id": "4e1e146a-aedd-5c3d-9097-4815e6ce72d0",
          "revision": 1
        }
      ],
      "revision": 1,
      "stage": "T01",
      "state": "VALIDATED",
      "workUnitId": "c0d19142-44ff-5f95-8b51-d8ce1758b0f3"
    },
    {
      "outputs": [
        {
          "contentHash": "0ada1dd4bbce3dbcb1fbf16edbc5b0938f685c83f3a46d6011f12002632d720d",
          "contract": "narration-preparation",
          "contractVersion": "1.0.0",
          "id": "21733b62-79a3-5757-b6aa-fc60fba33a19",
          "revision": 1
        }
      ],
      "revision": 1,
      "stage": "T02",
      "state": "VALIDATED",
      "workUnitId": "cb326323-7c53-5e0e-90b2-28b1b6a6028b"
    },
    {
      "outputs": [
        {
          "contentHash": "dde0faecdc4fad5d80396e233f5fc5a99d48533493947ad9becdc9909ce0d6de",
          "contract": "narration-timeline",
          "contractVersion": "1.0.0",
          "id": "84f09f3e-509a-5f62-b996-0b1e4e655d46",
          "revision": 1
        }
      ],
      "revision": 1,
      "stage": "T03",
      "state": "VALIDATED",
      "workUnitId": "da7efafa-c103-526c-8ebe-02eda7144e84"
    },
    {
      "outputs": [
        {
          "contentHash": "55bd590181ee0c90f06fc5183da0514cf3596bf7b415abd121f38b5d5204e9a3",
          "contract": "direction-reference",
          "contractVersion": "1.0.0",
          "id": "f1cb5be4-34fd-5a64-9483-59782492d0d2",
          "revision": 1
        }
      ],
      "revision": 1,
      "stage": "T04",
      "state": "VALIDATED",
      "workUnitId": "3c90ab69-ccbd-58af-bc3d-8a9d34ba4b32"
    },
    {
      "outputs": [
        {
          "contentHash": "01e37b2ee90c25d33cb6233f4b33bd5a22526c8c012c1d8dac5d7f3ef04333d7",
          "contract": "resource-manifests",
          "contractVersion": "1.0.0",
          "id": "c9ce1404-af7b-599a-9d2d-a8e4947cf284",
          "revision": 1
        }
      ],
      "revision": 1,
      "stage": "T05",
      "state": "VALIDATED",
      "workUnitId": "56fd7281-abb9-50c7-8789-f98bf45e6b50"
    },
    {
      "outputs": [
        {
          "contentHash": "bc8d90844a6d64227d9504e60842c8a85f08eb3d6a6bdd628dc19fc3712cadd3",
          "contract": "cinematic-plan",
          "contractVersion": "1.0.0",
          "id": "0bcfd9e8-2d46-5f7a-bbd4-437571640edf",
          "revision": 1
        }
      ],
      "revision": 1,
      "stage": "T06",
      "state": "VALIDATED",
      "workUnitId": "ae908886-2a8a-512d-a73f-2b9d9681a32d"
    },
    {
      "outputs": [
        {
          "contentHash": "a7ee15f890d2495d74d77cd31e1c1bd2feeea6d08fd94ddd322bef14a1c2048e",
          "contract": "compiled-video-dsl",
          "contractVersion": "1.0.0",
          "id": "f6024606-7b01-5a0e-b8db-0092e0e2bfd3",
          "revision": 2
        }
      ],
      "revision": 2,
      "stage": "T07",
      "state": "VALIDATED",
      "workUnitId": "6ed465f5-681d-51d1-a823-23503a81d4aa"
    },
    {
      "outputs": [
        {
          "contentHash": "aa860987dc126773bed872a430cce8ada3d46941a62f6ed7af2cebb3e58fc887",
          "contract": "creative-assembly",
          "contractVersion": "1.0.0",
          "id": "f2625fe6-d2c3-537d-bf71-4e2e833f7c6f",
          "revision": 2
        }
      ],
      "revision": 2,
      "stage": "T08",
      "state": "VALIDATED",
      "workUnitId": "05d38d90-fb93-528c-8b83-321e8dc3e637"
    }
  ],
  "contentHash": "aec0b195a65cf7ec100b2565c860c27cbd3f27e71e1de6bea47bd93c9ce45196",
  "history": [
    {
      "checkpoint": "T00",
      "revision": 1,
      "sha256": "37727e50b74d3782010b8dc9412e1d1ca9319b6d8228f327832de745696da267"
    },
    {
      "checkpoint": "T01",
      "revision": 2,
      "sha256": "3711baec43d2b0039ad0c97ab04d1ceb8c431142db9dbd1fbb2e0b8ed616928b"
    },
    {
      "checkpoint": "T02",
      "revision": 3,
      "sha256": "2127e72aebc11ddbba6d38c8a81f21aeb39a7adef0407e4857568327ae19acfd"
    },
    {
      "checkpoint": "T03",
      "revision": 4,
      "sha256": "4cd1b3988498db5d8e0b77cd2678e7f1957bb9ccad8aaac5f1672149a1c2f98a"
    },
    {
      "checkpoint": "T04",
      "revision": 5,
      "sha256": "c9106f368fcae56214ee2d79106b85305403d9a8962cca8b4ab506555888d218"
    },
    {
      "checkpoint": "T05",
      "revision": 6,
      "sha256": "d9a65e654e506086045ef8b747a9b80bc45b769e3e19b3c124faeebc4a4928f1"
    },
    {
      "checkpoint": "T06",
      "revision": 7,
      "sha256": "f8b257b63d1080486585db78ddb11adca1617fd0789efa504b24171d33c7f18b"
    },
    {
      "checkpoint": "T07",
      "revision": 8,
      "sha256": "72eaf8d2b3357edb574cca364301b0c3308b4596c7a78ff64f2700013e7516ad"
    },
    {
      "checkpoint": "T08",
      "revision": 9,
      "sha256": "e3c4d032cf5ae164f9e7d87dfb02604d8ab7aeec42ad48ad1c3423592f09fad8"
    },
    {
      "checkpoint": "T07_BLOCKED",
      "revision": 10,
      "sha256": "5ee6586195aa95c264431467b9e58aac6125aa96c1a99e9865b7d8a340ea1be4"
    },
    {
      "checkpoint": "T07",
      "revision": 11,
      "sha256": "686a985e975a6aa6486390c6604f82c1c82ba5ec497dd4422f3775203da9f610"
    },
    {
      "checkpoint": "T08",
      "revision": 12,
      "sha256": "8e0f37bc283b20cfab4f42d4e28ffca58a62f9213d3e53c122725758bb041ec0"
    },
    {
      "checkpoint": "COMPILING",
      "revision": 13,
      "sha256": "15f4b624ca13eb7bc171aae498bd120170f5a85b3c5f4dc36f21c25aafc743ef"
    },
    {
      "checkpoint": "PREVIEW_RENDERING",
      "revision": 14,
      "sha256": "181caf1c6994ec3aa912761f83d56024c2355c4ccdc71f6095fff5a4787fb9b5"
    },
    {
      "checkpoint": "QUALITY_CHECKING",
      "revision": 15,
      "sha256": "791ce3e068b12cc03a9d808f6b9d1afda0a36cdcd5b9fa454c8d330e6ca05956"
    },
    {
      "checkpoint": "RENDERING",
      "revision": 16,
      "sha256": "9c81e3c4d063df972ee9ce7964e62b984c4e8027e42058924ac2c23bb7750645"
    }
  ]
}
```
