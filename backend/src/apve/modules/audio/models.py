from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class ModelFile:
    filename: str
    sha256: str


@dataclass(frozen=True, slots=True)
class ModelFiles:
    id: str
    revision: str
    category: str
    directory: str
    origin: str
    files: tuple[ModelFile, ...]

    def location(self, cache: Path) -> Path:
        return cache / self.directory / self.revision


@dataclass(frozen=True, slots=True)
class PiperVoiceFiles(ModelFiles):
    label: str
    language: str
    license_ref: str


PIPER_MODEL = PiperVoiceFiles(
    id="es_MX-ald-medium",
    revision="7d1912925c997866f80a3948d2122926c87a6058",
    category="piper",
    label="Ald · Español de México",
    language="es-MX",
    license_ref="piper-voices:MIT;ald-dataset:Unlicense",
    directory="piper/es_MX-ald-medium",
    origin="https://huggingface.co/rhasspy/piper-voices/resolve/7d1912925c997866f80a3948d2122926c87a6058/es/es_MX/ald/medium",
    files=(
        ModelFile(
            "es_MX-ald-medium.onnx",
            "6ca4b9bc22b3fa19792c212822186fa0f34cb73c1bdced6be83e4038aa946e10",
        ),
        ModelFile(
            "es_MX-ald-medium.onnx.json",
            "94bd0137c7736b2b13ec5c04943e4a0a121b2793ad4bf20c64d625365839edc9",
        ),
        ModelFile("MODEL_CARD", "89135c9d70f0b127f1c58e8a227c76b944ca7f3e49cb71f7efcf09b6fdb09d71"),
    ),
)

PIPER_VOICES = (
    PIPER_MODEL,
    PiperVoiceFiles(
        id="es_MX-claude-high",
        revision="7d1912925c997866f80a3948d2122926c87a6058",
        category="piper",
        directory="piper/es_MX-claude-high",
        origin="https://huggingface.co/rhasspy/piper-voices/resolve/7d1912925c997866f80a3948d2122926c87a6058/es/es_MX/claude/high",
        label="Claude · Español de México",
        language="es-MX",
        license_ref="piper-voices:MIT;claude-dataset:Apache-2.0",
        files=(
            ModelFile(
                "es_MX-claude-high.onnx",
                "3ef40a71ea63852cd8ab7e6fa7d2ecdcfa67a0b47c9c48e3f10e02ee02083ea0",
            ),
            ModelFile(
                "es_MX-claude-high.onnx.json",
                "1afc81f703c0e4cb3b4d7c0dca096b8b54a98806807f0170cf5eb5557723c12d",
            ),
            ModelFile(
                "MODEL_CARD", "f03da57c1e945f6d709b01e7699d26018e145570139de52ac7569aaa8962a174"
            ),
        ),
    ),
    PiperVoiceFiles(
        id="es_AR-daniela-high",
        revision="7d1912925c997866f80a3948d2122926c87a6058",
        category="piper",
        directory="piper/es_AR-daniela-high",
        origin="https://huggingface.co/rhasspy/piper-voices/resolve/7d1912925c997866f80a3948d2122926c87a6058/es/es_AR/daniela/high",
        label="Daniela · Español de Argentina",
        language="es-AR",
        license_ref="piper-voices:MIT;daniela-dataset:CC-BY-SA-4.0",
        files=(
            ModelFile(
                "es_AR-daniela-high.onnx",
                "7ceb1fc0dab349418c5b54a639ae9ee595212d7c9ea422220d8419163d5cc985",
            ),
            ModelFile(
                "es_AR-daniela-high.onnx.json",
                "aedbf69647e1d754c62ecf8e0366ca5f16af3e768e3c6b5329af6eb6bde3852b",
            ),
            ModelFile(
                "MODEL_CARD", "39fda44bb85009b0bd7aabb455b113e50abf1f2a2013f3264c482691105e4e3b"
            ),
        ),
    ),
    PiperVoiceFiles(
        id="es_ES-davefx-medium",
        revision="7d1912925c997866f80a3948d2122926c87a6058",
        category="piper",
        directory="piper/es_ES-davefx-medium",
        origin="https://huggingface.co/rhasspy/piper-voices/resolve/7d1912925c997866f80a3948d2122926c87a6058/es/es_ES/davefx/medium",
        label="Davefx · Español de España",
        language="es-ES",
        license_ref="piper-voices:MIT;davefx-dataset:CC0-1.0",
        files=(
            ModelFile(
                "es_ES-davefx-medium.onnx",
                "d2c9224e122321aac3c33343957fff4d0f465226cb74c66b0f520ca3f8c0dd07",
            ),
            ModelFile(
                "es_ES-davefx-medium.onnx.json",
                "7d82d069eccca0f87963bd23c33166fe1ef6d24a6b231543931bfe692397f256",
            ),
            ModelFile(
                "MODEL_CARD", "2d55d0d84100cde9d9ed88866c2625c89d333a45507d88aa8bae40f6de94c134"
            ),
        ),
    ),
)

CTC_MODEL = ModelFiles(
    id="wav2vec2-large-xlsr-53-spanish",
    revision="96d7e9b4e4a78af515a3c6d3cee7c0826045d276",
    category="alignment",
    directory="whisperx/ctc-es",
    origin="https://huggingface.co/jonatasgrosman/wav2vec2-large-xlsr-53-spanish/resolve/96d7e9b4e4a78af515a3c6d3cee7c0826045d276",
    files=(
        ModelFile(
            "pytorch_model.bin", "41c110e55d2eac8c79486ad87dbe8f9527ed034fe087a6adf03c891eeba914c1"
        ),
        ModelFile(
            "config.json", "39ffe954848d5161270eef4378a17a538bffeefc310482f409ec099f7fceaa5b"
        ),
        ModelFile(
            "preprocessor_config.json",
            "ca5999a45e98bb76ea87a461ba28a23ad32a5bb9f733b8e0f6546ff38b6c612d",
        ),
        ModelFile("vocab.json", "7aea8bcd8ba1c176f12cc96c1e8f45247548f4de3218106f7352e3d833cfafdc"),
    ),
)

ASR_MODEL = ModelFiles(
    id="whisper-small-ct2",
    revision="536b0662742c02347bc0e980a01041f333bce120",
    category="asr",
    directory="whisperx/small",
    origin="https://huggingface.co/Systran/faster-whisper-small/resolve/536b0662742c02347bc0e980a01041f333bce120",
    files=(
        ModelFile("model.bin", "3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671"),
        ModelFile(
            "config.json", "b55496ac7940a7ae47d2c01eab40edfd8701feec1229d9cce3b40014383fb828"
        ),
        ModelFile(
            "tokenizer.json", "fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab"
        ),
        ModelFile(
            "vocabulary.txt", "34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913"
        ),
    ),
)

KOKORO_CANDIDATE = ModelFiles(
    id="kokoro-82m-ef-dora",
    revision="f3ff3571791e39611d31c381e3a41a3af07b4987",
    category="kokoro",
    directory="kokoro",
    origin="https://huggingface.co/hexgrad/Kokoro-82M/resolve/f3ff3571791e39611d31c381e3a41a3af07b4987",
    files=(
        ModelFile(
            "kokoro-v1_0.pth", "496dba118d1a58f5f3db2efc88dbdc216e0483fc89fe6e47ee1f2c53f18ad1e4"
        ),
        ModelFile(
            "config.json", "5abb01e2403b072bf03d04fde160443e209d7a0dad49a423be15196b9b43c17f"
        ),
        ModelFile(
            "voices/ef_dora.pt", "d9d69b0f8a2b87a345f269d89639f89dfbd1a6c9da0c498ae36dd34afcf35530"
        ),
    ),
)

PUNKT_URL = "https://raw.githubusercontent.com/nltk/nltk_data/4f15a3d89eefe9748ec1c05be495d91289197155/packages/tokenizers/punkt_tab.zip"
PUNKT_ARCHIVE = ModelFile(
    "punkt_tab.zip", "e57f64187974277726a3417ca6f181ec5403676c717672eef6a748a7b20e0106"
)
